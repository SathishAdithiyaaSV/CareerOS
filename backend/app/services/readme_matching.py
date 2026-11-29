"""Rank README passages and confirmed facts against a job using local embeddings."""
import hashlib
import re

import numpy as np
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from datetime import UTC, datetime

from app.db.models import Project, ProjectEvidence, Repository, ProjectEmbedding, JobEmbedding
from app.integrations.local_embeddings import MODEL_KEY


def passages(readme):
    result = []
    fenced = False
    # README prose often wraps mid-sentence. Keep paragraphs and list entries
    # together before ranking so individual bullets remain intelligible.
    markdown = re.sub(r"(?<=[^\n])\n(?=[A-Za-z(])", " ", readme or "")
    for line in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", markdown):
        line = line.strip()
        if line.startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced or line.startswith(("#", "|", "<", "![", "[!", "http", "$", "![")):
            continue
        line = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", line).strip("-* >")
        line = line.replace("**", "").replace("`", "")
        if not 35 <= len(line) <= 480 or len(line.split()) < 6:
            continue
        if re.search(r"https?://|\b(?:pip install|npm install|git clone|localhost|cd /)\b", line, re.I):
            continue
        if line not in result:
            result.append(line)
        if len(result) == 12:
            break
    return result


def rank_projects(db, user_id, job, query, encode):
    rows = db.execute(select(Project, Repository).outerjoin(Repository,
        (Repository.id == Project.repository_id) & (Repository.user_id == user_id))
        .where(Project.user_id == user_id).order_by(Project.id)).all()
    candidates = []
    for project, repo in rows:
        facts = db.scalars(select(ProjectEvidence.text).where(ProjectEvidence.project_id == project.id,
            ProjectEvidence.source == "user_confirmed").limit(10)).all()
        lines = list(dict.fromkeys([*facts, *passages(repo.readme_text if repo else "")]))
        if not lines and repo and repo.description:
            lines = [repo.description[:480]]
        if lines:
            candidates.append((project, repo, lines))
    if not candidates:
        return []
    query_vector = encode([query[:12000]])[0]
    now = datetime.now(UTC)
    def store(model, key, value, source, vector):
        stmt = insert(model).values(**{key: value}, content_hash=hashlib.sha256(source.encode()).hexdigest(),
                                    embedding_model=MODEL_KEY, embedding=vector, updated_at=now)
        db.execute(stmt.on_conflict_do_update(index_elements=[key], set_={
            k: getattr(stmt.excluded, k) for k in ("embedding", "content_hash", "embedding_model", "updated_at")}))
    store(JobEmbedding, "job_id", job.id, query, query_vector)
    texts = [project.title + "\n" + line for project, _, lines in candidates for line in lines]
    vectors = iter(encode(texts))
    evidence = {}
    for project, repo, lines in candidates:
        scored = []
        for line in lines:
            vector = next(vectors)
            scored.append((float(np.dot(vector, query_vector)), line, vector))
        scored.sort(key=lambda item: item[0], reverse=True)
        store(ProjectEmbedding, "project_id", project.id, scored[0][1], scored[0][2])
        evidence[project.id] = {"passages": [line for _, line, _ in scored[:2]],
            "repository": repo.full_name if repo else None, "readme_sha": repo.readme_sha if repo else None}
    ranking = db.execute(select(Project.id, Project.title,
        ProjectEmbedding.embedding.cosine_distance(query_vector).label("distance"))
        .join(ProjectEmbedding, ProjectEmbedding.project_id == Project.id)
        .where(Project.user_id == user_id, Project.id.in_(evidence), ProjectEmbedding.embedding_model == MODEL_KEY)
        .order_by("distance", Project.id).limit(10))
    return [{"project_id": str(row.id), "title": row.title, "similarity": round(1-float(row.distance), 4),
             **evidence[row.id]} for row in ranking]
