from app.resume.claim_validator import validate_claims
from app.resume.content import ResumeContent

_ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
    "#": r"\#", "%": r"\%", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}


def escape_latex(value: str) -> str:
    return "".join(_ESCAPES.get(char, char) for char in value)


def render_resume(content: ResumeContent, approved_evidence: dict[str, str]) -> str:
    errors = validate_claims(content, approved_evidence)
    if errors:
        raise ValueError("; ".join(errors))
    lines = [r"\documentclass{article}", r"\usepackage[margin=0.7in]{geometry}",
             r"\begin{document}", r"\section*{" + escape_latex(content.name) + "}",
             r"\section*{Projects}"]
    for project in content.projects:
        lines.extend([r"\subsection*{" + escape_latex(project.title) + "}", r"\begin{itemize}"])
        lines.extend(r"\item " + escape_latex(bullet.text) for bullet in project.bullets)
        lines.append(r"\end{itemize}")
    lines.append(r"\end{document}")
    return "\n".join(lines) + "\n"
