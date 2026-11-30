import pytest

from app.resume.content import ResumeBullet, ResumeContent, ResumeProject
from app.resume.latex_renderer import render_resume


def content(text):
    return ResumeContent(name="A & B", projects=[ResumeProject(title="Demo_1", bullets=[ResumeBullet(text=text, evidence_refs=["fact-1"])])])


def test_escapes_untrusted_latex_and_uses_approved_text():
    text = r"Built 10% of \input{secrets}"
    result = render_resume(content(text), {"fact-1": text})
    assert r"A \& B" in result
    assert r"\textbackslash{}input\{secrets\}" in result
    assert r"10\%" in result


def test_reference_does_not_authorize_invented_claim():
    with pytest.raises(ValueError, match="Unsupported"):
        render_resume(content("Improved speed by 90%"), {"fact-1": "Built a service"})
