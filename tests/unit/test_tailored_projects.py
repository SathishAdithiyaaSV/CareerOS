from app.resume.tailored import project_text


def test_readme_decorations_and_tex_characters_compile_as_text():
    assert project_text("🏠 Fast & low_cost → 20%") == r"Fast \& low\_cost to 20\%"


def test_draft_preserves_evidence_and_rejects_invented_metrics():
    import pytest
    from app.integrations.gemini.resume_bullets import attach_bullets, Bullet, Draft, ProjectDraft
    projects = [{"project_id": "abc", "passages": ["The search service indexes documents using embeddings."]}]
    bullet = Bullet(text="Indexed documents for semantic retrieval using embeddings.", passage_ids=[0])
    bullets = [bullet, Bullet(text="Indexed searchable documents.", passage_ids=[0]),
               Bullet(text="Used embeddings for search.", passage_ids=[0])]
    draft = Draft(projects=[ProjectDraft(project_id="abc", bullets=bullets)])
    assert attach_bullets(projects, draft)[0]["bullets"] == [b.model_dump() for b in bullets]
    bullet.text += " Improved recall by 90%."
    with pytest.raises(ValueError, match="unsupported number"):
        attach_bullets(projects, draft)
    bullet.passage_ids = [-1]
    with pytest.raises(ValueError, match="missing passage"):
        attach_bullets(projects, draft)

def test_project_bullet_limits():
    import pytest
    from app.integrations.gemini.resume_bullets import Bullet, ProjectDraft
    for text in ["search " * 19, "x" * 121, "Split a bullet\nacross lines"]:
        with pytest.raises(ValueError):
            Bullet(text=text, passage_ids=[0])
    bullet = Bullet(text="Indexed searchable documents.", passage_ids=[0])
    for count in [1, 2, 4]:
        with pytest.raises(ValueError):
            ProjectDraft(project_id="abc", bullets=[bullet] * count)
