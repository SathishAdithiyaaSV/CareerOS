"""Strictly accept only exact user-approved facts; references alone prove nothing."""

from app.resume.content import ResumeContent


def validate_claims(content: ResumeContent, approved_evidence: dict[str, str]) -> list[str]:
    errors = []
    for project in content.projects:
        for bullet in project.bullets:
            if not any(approved_evidence.get(ref) == bullet.text for ref in bullet.evidence_refs):
                errors.append(f"Unsupported bullet in project: {project.title}")
    return errors
