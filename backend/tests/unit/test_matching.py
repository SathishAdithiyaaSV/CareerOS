from app.services.matching import Requirements, evaluate


def test_missing_year_is_unknown():
    result = evaluate(Requirements(graduation_year_min=2025), [], None)
    assert result.eligibility == "UNKNOWN"


def test_explicit_year_conflict_is_ineligible():
    result = evaluate(Requirements(graduation_year_min=2025), [], 2023)
    assert result.eligibility == "INELIGIBLE"


def test_skill_overlap_is_not_a_probability_or_eligibility_decision():
    result = evaluate(Requirements(required_skills=["Python", "SQL"]), ["python"], 2026)
    assert result.eligibility == "UNKNOWN"
    assert result.skill_overlap == 0.5
    assert result.unverified_skills == ["SQL"]


def test_no_requirements_has_no_fabricated_score():
    result = evaluate(Requirements(), [], None)
    assert result.skill_overlap is None
    assert result.eligibility == "UNKNOWN"
