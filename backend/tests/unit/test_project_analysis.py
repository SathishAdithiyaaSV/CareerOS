import pytest
from app.integrations.gemini.project_profile import ProjectSuggestions, validate_project_evidence


def test_rejects_invented_support():
    result = ProjectSuggestions.model_validate({"facts": [{"text": "Improved speed by 90%", "evidence": "Improved speed by 90%"}]})
    with pytest.raises(ValueError, match="unsupported"):
        validate_project_evidence(result, "Built a Python service")


def test_matching_quote_requires_human_review_but_is_retained():
    result = ProjectSuggestions.model_validate({"facts": [{"text": "Uses Python", "evidence": "Built with Python"}]})
    assert validate_project_evidence(result, "Built with Python").facts[0].text == "Uses Python"
