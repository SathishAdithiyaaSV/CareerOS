from uuid import uuid4

from app.services.email_matching import Candidate, EmailSignals, match_email


def test_existing_thread_matches():
    candidate = Candidate(uuid4(), "Acme", "Engineer", linked_thread_ids=("thread-1",))
    decision = match_email(EmailSignals(thread_id="thread-1"), [candidate])
    assert decision.outcome == "AUTO_MATCH"
    assert decision.application_id == candidate.application_id


def test_conflicting_requisition_blocks_thread_match():
    candidate = Candidate(uuid4(), "Acme", "Engineer", requisition_id="123", linked_thread_ids=("thread-1",))
    decision = match_email(EmailSignals(thread_id="thread-1", requisition_id="456"), [candidate])
    assert decision.outcome == "REVIEW"
    assert decision.application_id is None


def test_similar_roles_at_same_company_are_not_guessed():
    candidates = [Candidate(uuid4(), "Acme", "Backend Engineer"), Candidate(uuid4(), "Acme", "Backend Engineer II")]
    decision = match_email(EmailSignals(company="Acme", role="Backend Engineer"), candidates)
    assert decision.outcome == "REVIEW"


def test_sender_domain_alone_never_proves_match():
    candidate = Candidate(uuid4(), "Acme", "Engineer", verified_sender_domains=("acme.example",))
    decision = match_email(EmailSignals(sender_domain="acme.example"), [candidate])
    assert decision.outcome == "REVIEW"


def test_no_match_is_unmatched():
    candidate = Candidate(uuid4(), "Acme", "Engineer")
    assert match_email(EmailSignals(company="Elsewhere"), [candidate]).outcome == "UNMATCHED"


def test_requisition_and_company_match():
    candidate = Candidate(uuid4(), "Acme", "Engineer", requisition_id="REQ-1")
    decision = match_email(EmailSignals(company="acme", requisition_id="REQ-1"), [candidate])
    assert decision.outcome == "AUTO_MATCH"
