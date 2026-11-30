from app.services.email_classifier import interpret_local_output


def test_no_calibrated_threshold_never_discards_email():
    assert interpret_local_output("not_job", 0.999).category == "UNCERTAIN"


def test_recognized_labels_with_threshold():
    assert interpret_local_output("interview", 0.95, threshold=0.9).category == "JOB_RELATED"
    assert interpret_local_output("not_job", 0.95, threshold=0.9).category == "NOT_JOB_RELATED"
    assert interpret_local_output("offer", 0.5, threshold=0.9).category == "UNCERTAIN"


def test_invalid_outputs_are_uncertain():
    for label, score in [("other", 1.0), ("not_job", float("nan")), (None, 1), ("not_job", True)]:
        assert interpret_local_output(label, score, threshold=0.9).category == "UNCERTAIN"
