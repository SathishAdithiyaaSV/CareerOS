from pathlib import Path
import unicodedata
from app.resume.latex_renderer import escape_latex

TEMPLATE = Path(__file__).with_name("tailored.tex")
PERSONAL = TEMPLATE.parents[3] / "data" / "resume-templates"


def project_text(value):
    # PDFLaTeX's text fonts have no emoji glyphs. Keep the words and map
    # common README typography to printable equivalents before TeX escaping.
    value = value.translate(str.maketrans({"→": " to ", "×": "x", "–": "-", "—": " - ",
                                         "≥": ">=", "≤": "<=", "’": "'", "“": '"', "”": '"'}))
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return escape_latex(" ".join(value.split()))


def render_tailored(user, projects):
    path = PERSONAL / f"{user.id}.tex"
    template = (path if path.is_file() else TEMPLATE).read_text(encoding="utf8")
    sections = []
    for project in projects:
        title = project_text(project["title"].replace("-", " ").replace("_", " "))
        heading = r"\textbf{" + title + "}"
        if project["repository"]:
            heading += r" $|$ \href{https://github.com/" + escape_latex(project["repository"]) + r"}{GitHub}"
        sections.extend([r"\resumeProjectHeading{" + heading + "}{}", r"\resumeItemListStart"])
        sections.extend(r"\resumeItem{" + project_text(bullet["text"]) + "}" for bullet in project["bullets"])
        sections.append(r"\resumeItemListEnd")
    if not sections:
        sections.append(r"\item[]")
    return template.replace("%%NAME%%", escape_latex(user.name or user.email.split("@")[0])).replace(
        "%%EMAIL%%", escape_latex(user.email)).replace("%%MATCHED_PROJECTS%%", "\n".join(sections))
