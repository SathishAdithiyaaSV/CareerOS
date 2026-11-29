from app.services.readme_matching import passages
from app.resume.tailored import project_text


def test_wrapped_readme_statement_stays_together():
    lines = passages("# Demo\n\nThe service indexes large documents\nand retrieves them using local embeddings.\n\n- Another feature extracts structured fields from resumes.")
    assert lines == ["The service indexes large documents and retrieves them using local embeddings.",
                     "Another feature extracts structured fields from resumes."]


def test_readme_decorations_and_tex_characters_compile_as_text():
    assert project_text("🏠 Fast & low_cost → 20%") == r"Fast \& low\_cost to 20\%"
