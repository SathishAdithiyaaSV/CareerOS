"""Conservative matching of extracted email identifiers to applications.

This service makes no database changes and does not treat model output as
authority. Thread links and sender domains must already have been verified by
the application, never supplied as a trust assertion by an email itself.
"""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Literal
from uuid import UUID


def normalize(value: str | None) -> str:
    return " ".join(re.findall(r"[\w]+", (value or "").casefold()))


@dataclass(frozen=True)
class Candidate:
    application_id: UUID
    company: str
    role: str
    requisition_id: str | None = None
    linked_thread_ids: tuple[str, ...] = ()
    verified_sender_domains: tuple[str, ...] = ()


@dataclass(frozen=True)
class EmailSignals:
    thread_id: str | None = None
    requisition_id: str | None = None
    company: str | None = None
    role: str | None = None
    sender_domain: str | None = None


@dataclass(frozen=True)
class MatchDecision:
    outcome: Literal["AUTO_MATCH", "REVIEW", "UNMATCHED"]
    application_id: UUID | None
    reason: str


def match_email(signals: EmailSignals, candidates: list[Candidate]) -> MatchDecision:
    if not candidates:
        return MatchDecision("UNMATCHED", None, "No candidate applications")
    ranked: list[tuple[int, Candidate, bool]] = []
    for candidate in candidates:
        thread = bool(signals.thread_id and signals.thread_id in candidate.linked_thread_ids)
        req_match = bool(signals.requisition_id and candidate.requisition_id and
                         normalize(signals.requisition_id) == normalize(candidate.requisition_id))
        conflict = bool(signals.requisition_id and candidate.requisition_id and not req_match)
        company = bool(signals.company and normalize(signals.company) == normalize(candidate.company))
        role = bool(signals.role and normalize(candidate.role) and
                    SequenceMatcher(None, normalize(signals.role), normalize(candidate.role)).ratio() >= 0.85)
        domain = bool(signals.sender_domain and signals.sender_domain.casefold().rstrip(".") in
                      {d.casefold().rstrip(".") for d in candidate.verified_sender_domains})
        score = 100 * thread + 80 * req_match + 20 * company + 10 * role + 10 * domain
        ranked.append((score, candidate, conflict))
    ranked.sort(key=lambda item: item[0], reverse=True)
    score, winner, conflict = ranked[0]
    if score == 0:
        return MatchDecision("UNMATCHED", None, "No matching identifiers")
    if conflict:
        return MatchDecision("REVIEW", None, "Conflicting requisition identifier")
    if len(ranked) > 1 and score - ranked[1][0] < 20:
        return MatchDecision("REVIEW", None, "Multiple applications have similar evidence")
    # Thread linkage is an established internal association. A requisition ID
    # alone can collide across employers, so it also needs a company match.
    has_thread = bool(signals.thread_id and signals.thread_id in winner.linked_thread_ids)
    has_req_and_company = bool(signals.requisition_id and winner.requisition_id and
                               normalize(signals.requisition_id) == normalize(winner.requisition_id) and
                               signals.company and normalize(signals.company) == normalize(winner.company))
    if has_thread or has_req_and_company:
        return MatchDecision("AUTO_MATCH", winner.application_id, "Strong non-conflicting identifier")
    return MatchDecision("REVIEW", None, "Insufficient evidence for automatic association")
