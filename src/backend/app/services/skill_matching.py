"""Cache skill extraction by source and rank by coverage of individual JD skills."""
import hashlib
import json
from collections import defaultdict

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from app.services.live_monitor import emit
from app.core.config import get_settings
from app.db.models import IndexedSkill, Project, ProjectEvidence, Repository, SkillIndex, UserProfile
from app.integrations.gemini.skills import extract_skills
from app.integrations.local_embeddings import MODEL_KEY

DRAFT_FORMAT = "skill_vectors_nearest_projects_v3"
MIN_SKILL_COSINE = 0.65


def index_skills(db, kind, source_id, source, encode):
    model = get_settings().gemini_model
    fingerprint = hashlib.sha256(json.dumps(["skills-v1", kind, model, MODEL_KEY, source]).encode()).hexdigest()
    column = SkillIndex.project_id if kind == "project" else SkillIndex.job_id
    stmt = insert(SkillIndex).values(**{column.key: source_id}, fingerprint=fingerprint,
                                     extractor=model, embedding_model=MODEL_KEY)
    new_id = db.scalar(stmt.on_conflict_do_nothing(index_elements=[column]).returning(SkillIndex.id))
    index = db.scalar(select(SkillIndex).where(column == source_id).with_for_update())
    if new_id is None and index.fingerprint == fingerprint:
        emit("Decision", "Reuse skill index", "Source and model fingerprint match the stored index.")
        return index.id
    skills = extract_skills(kind, source) if source.strip() else []
    vectors = encode([name for name, _ in skills]) if skills else []
    db.execute(delete(IndexedSkill).where(IndexedSkill.index_id == index.id))
    db.add_all(IndexedSkill(index_id=index.id, name=name, evidence=quote, embedding=vector)
               for (name, quote), vector in zip(skills, vectors, strict=True))
    index.fingerprint, index.extractor, index.embedding_model = fingerprint, model, MODEL_KEY
    db.flush()
    return index.id


def project_source(db, project, repo):
    facts = db.scalars(select(ProjectEvidence.text).where(ProjectEvidence.project_id == project.id,
        ProjectEvidence.source == "user_confirmed").order_by(ProjectEvidence.id)).all()
    portfolio_facts = []
    if repo:
        profile = db.get(UserProfile, project.user_id)
        url = f"https://github.com/{repo.full_name}".casefold()
        for entry in (profile.resume_details if profile else {}).get("projects", []):
            if entry.get("url", "").rstrip("/").casefold() == url:
                portfolio_facts.extend(entry.get("bullets", []))
    return "\n".join(filter(None, [*portfolio_facts, *(facts[:100]), project.description,
            repo.description if repo else None, repo.readme_text if repo else None]))[:60000]


def rank_projects(db, user_id, job, jd, encode, check=lambda: None, cache_session=None, *, include_nearest=False):
    def persist(kind, source_id, source):
        if cache_session is None:
            return index_skills(db, kind, source_id, source, encode)
        # The index is reusable independently of whether the subsequent PDF succeeds.
        with cache_session() as cache:
            index_id = index_skills(cache, kind, source_id, source, encode)
            cache.commit()
            return index_id

    job_index = persist("job", job.id, jd)
    total = db.scalar(select(func.count()).select_from(IndexedSkill).where(IndexedSkill.index_id == job_index))
    if not total:
        return []
    projects = {}
    for project, repo in db.execute(select(Project, Repository).outerjoin(Repository,
            (Repository.id == Project.repository_id) & (Repository.user_id == user_id))
            .where(Project.user_id == user_id).order_by(Project.id)).all():
        check()
        index_id = persist("project", project.id, project_source(db, project, repo))
        projects[index_id] = (project, repo)
    if not projects:
        return []
    required, demonstrated = aliased(IndexedSkill), aliased(IndexedSkill)
    distance = demonstrated.embedding.cosine_distance(required.embedding)
    # One best project skill per JD skill and project. Multiple aliases for one
    # technology must not outweigh coverage across distinct requirements.
    pairs = select(demonstrated.index_id.label("project_index"), required.name.label("required"),
        demonstrated.name.label("demonstrated"), demonstrated.evidence, distance.label("distance"),
        func.row_number().over(partition_by=(demonstrated.index_id, required.name),
            order_by=(distance, demonstrated.name)).label("position")).select_from(demonstrated).join(
                required, required.index_id == job_index).where(demonstrated.index_id.in_(projects)).subquery()
    best_pairs = select(pairs).where(pairs.c.position == 1)
    if not include_nearest:
        best_pairs = best_pairs.where(pairs.c.distance <= 1 - MIN_SKILL_COSINE)
    candidates = defaultdict(list)
    emit("Tool", "PostgreSQL · pgvector", "Compare each required skill with the closest demonstrated project skills.")
    for row in db.execute(best_pairs.order_by(pairs.c.distance, pairs.c.required)):
        candidates[row.project_index].append({"required": row.required, "demonstrated": row.demonstrated,
            "similarity": round(1-row.distance, 4), "evidence": row.evidence})
    ranked = []
    for index_id, nearest in candidates.items():
        project, repo = projects[index_id]
        skill_matches = [m for m in nearest if m["similarity"] >= MIN_SKILL_COSINE]
        score = sum(m["similarity"] for m in skill_matches) / total
        proximity = sum(m["similarity"] for m in nearest) / total
        ranked.append({"project_id": str(project.id), "title": project.title, "similarity": round(score, 4),
            "proximity": round(proximity, 4), "matched_skills": skill_matches, "total_job_skills": total,
            "passages": list(dict.fromkeys(m["evidence"] for m in nearest))[:8],
            "repository": repo.full_name if repo else None, "readme_sha": repo.readme_sha if repo else None})
    return sorted(ranked, key=lambda p: (-p["similarity"], -p["proximity"], p["project_id"]))[:10]
