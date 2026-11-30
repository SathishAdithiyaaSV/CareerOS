from pathlib import Path
import unicodedata
import hashlib
import json
from urllib.parse import urlsplit
from sqlalchemy import select
from app.db.models import UserProfile, UserSkill
from app.schemas.profile import ResumeDetails
from app.resume.latex_renderer import escape_latex

TEMPLATE = Path(__file__).with_name("tailored.tex")



def project_text(value):
    # PDFLaTeX's text fonts have no emoji glyphs. Keep the words and map
    # common README typography to printable equivalents before TeX escaping.
    value = value.translate(str.maketrans({"→": " to ", "×": "x", "–": "-", "—": " - ",
                                         "≥": ">=", "≤": "<=", "’": "'", "“": '"', "”": '"'}))
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return escape_latex(" ".join(value.split()))


def profile_snapshot(db, user):
    profile = db.get(UserProfile, user.id)
    details = ResumeDetails.model_validate(profile.resume_details if profile else {}).model_dump()
    if details["contact_email"] is None:
        details["contact_email"] = user.email
    education = (profile.education or {}).get("entries", []) if profile else []
    skills = db.scalars(select(UserSkill).where(UserSkill.user_id == user.id).order_by(UserSkill.skill_name))
    groups = {}
    for skill in skills:
        group = (skill.evidence or {}).get("resume_group") or "Skills"
        groups.setdefault(group, []).append(skill.skill_name)
    return {**details, "name": user.name or "", "education": education,
            "experience": profile.experience if profile else [], "skill_groups": groups}


def profile_hash(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def link(url, label):
    if not url:
        return ""
    if urlsplit(url).scheme == "https":
        return r"\href{" + escape_latex(url) + "}{" + escape_latex(label) + "}"
    return escape_latex(url)


def render_tailored(profile, projects):
    esc = escape_latex
    header = [r"\begin{center}", r"{\Huge\scshape " + esc(profile["name"]) + "}"]
    if profile["headline"]:
        header.append(r"\\ \small " + esc(profile["headline"]))
    contacts = [esc(profile["phone"]), esc(profile["contact_email"] or ""),
                link(profile["github_url"], "GitHub"), link(profile["linkedin_url"], "LinkedIn")]
    if any(contacts):
        header.append(r"\\ \small " + r" \quad ".join(filter(None, contacts)))
    sections = [*header, r"\end{center}"]

    def entries(label, rows):
        if not rows:
            return
        sections.extend([r"\section{" + label + "}", r"\resumeSubHeadingListStart"])
        is_project = label == "Projects"
        for row in rows:
            title = esc(row.get("title", ""))
            if row.get("url"):
                title += " $|$ " + link(row["url"], "Project")
            fields = [title, esc(row.get("dates", "")), esc(row.get("subtitle", "")), esc(row.get("detail", ""))]
            if is_project:
                sections.append(r"\item \textbf{" + title + r"}\hfill " + fields[1])
                if fields[2] or fields[3]:
                    sections.append(r"\par{\small\itshape " + r"\hfill ".join(filter(None, fields[2:])) + "}")
            else:
                sections.append(r"\resumeSubheading" + "".join("{"+v+"}" for v in fields))
            bullets = row.get("bullets", [])
            if bullets:
                if is_project:
                    sections.append(r"\begin{itemize}[leftmargin=1.35em, topsep=2pt, itemsep=1pt, parsep=0pt]\small")
                    sections.extend(r"\item " + project_text(b) for b in bullets)
                    sections.append(r"\end{itemize}")
                    continue
                sections.append(r"\resumeItemListStart")
                sections.extend(r"\resumeItem{" + project_text(b) + "}" for b in bullets)
                sections.append(r"\resumeItemListEnd")
        sections.append(r"\resumeSubHeadingListEnd")

    entries("Education", profile["education"])
    entries("Experience", profile["experience"])
    portfolio = {entry["url"].rstrip("/").casefold(): entry for entry in profile["projects"] if entry["url"]}
    selected = []
    for project in projects:
        url = "https://github.com/" + project["repository"] if project.get("repository") else ""
        row = portfolio.get(url.casefold(), {})
        selected.append({**row, "url": url, "title": row.get("title") or project["title"],
                         "bullets": [b["text"] for b in project["bullets"]]})
    entries("Projects", selected)
    if profile["skill_groups"] or profile["coursework"]:
        sections.append(r"\section{Technical Skills}")
        for group, skills in profile["skill_groups"].items():
            sections.append(r"{\small\textbf{" + esc(group) + ":} " + esc(", ".join(skills)) + r"}\par")
        if profile["coursework"]:
            sections.append(r"{\small\textbf{Relevant Coursework:} " + esc(profile["coursework"]) + r"}\par")
    entries("Achievements", profile["achievements"])
    entries("Leadership and Extracurricular", profile["leadership"])
    return TEMPLATE.read_text(encoding="utf8").replace("%%PROFILE_BODY%%", "\n".join(sections))
