import base64
from datetime import datetime, UTC

from app.api.calendar import build_calendar
from app.integrations.gemini.email_event import EmailEvent, Schedule, validate_event
from app.integrations.gmail.client import extract_body


def update(id, **kwargs):
    return dict({"id": id, "received": datetime(2026, 11, 30, tzinfo=UTC), "company": "Acme", "title": "Engineer",
        "thread": "t1", "app": "a1", "kind": "interview", "action": "scheduled", "day": "2026-12-03",
        "when": "December 3 at 10 AM IST", "url": None, "round_name": None}, **kwargs)


def test_schedule_followup_and_separate_rounds():
    one = update("one", round_name="Coding")
    two = update("two", round_name="Design", day="2026-12-05")
    later = update("link", action="link", thread="separate", day=None, round_name="Coding", url="https://meet.example/coding")
    ambiguous = update("ambiguous", action="link", day=None, url="https://meet.example/other")
    first, second = build_calendar([one, two, later, ambiguous])
    assert first["url"] == later["url"] and second["url"] is None
    moved = update("move", action="rescheduled", round_name="Coding", day="2026-12-09", when="December 9")
    assert build_calendar([one, later, moved])[0]["day"] == "2026-12-09"
    assert build_calendar([later, one])[0]["url"] == later["url"]


def test_link_validation_and_html_button():
    html = '<p>Take your OA by December 3. <a href="https://test.example/s?a=1&amp;b=2">Start OA</a></p>'
    body = extract_body({"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(html.encode()).decode()}})
    item = Schedule(kind="assessment", action="scheduled", day="2026-12-03", when="by December 3",
                    url="https://test.example/s?a=1&b=2")
    event = EmailEvent(event="assessment", application_id=None, schedules=[item], evidence="Take your OA")
    assert validate_event(event, body, [])["schedules"][0]["url"] == item.url
    item.url = "https://test.example/s"
    assert validate_event(event, body, [])["schedules"][0]["url"] is None
    item.when = "next Friday"
    assert "schedules" not in validate_event(event, body, [])
