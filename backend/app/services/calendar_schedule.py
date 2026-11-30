"""Recover a single assigned interview/OA slot from labelled recruiter details."""
import re
from datetime import datetime
from urllib.parse import urlsplit

FIELD = re.compile(r"^\s*[-*•]?\s*(?:(?:interview|assessment|oa)\s+)?(date|time|round|deadline)\s*:\s*(.+)$", re.I)
UNSET = re.compile(r"\b(tentative|proposed|cancelled|canceled|choose a slot|select a slot|suggested dates?)\b", re.I)


def labelled_schedule(kind, lines):
    if kind not in {"interview", "assessment"} or UNSET.search(" ".join(lines)):
        return None
    fields = {}
    for line in lines:
        match = FIELD.fullmatch(line)
        if match:
            key, value = match.group(1).lower(), match.group(2).strip()
            if key in fields and fields[key] != value:
                return None
            fields[key] = value
    dates = [fields[k] for k in ("date", "deadline") if k in fields]
    if len(dates) != 1 or (kind == "interview" and "time" not in fields):
        return None
    # Accept whole, unambiguous dates. Do not guess the order of numeric dates.
    date_text = re.sub(r"\s*\((?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\)\s*$", "", dates[0], flags=re.I)
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            day = datetime.strptime(date_text, fmt).date()
            break
        except ValueError:
            continue
    else:
        return None
    return {"kind": kind, "action": "scheduled", "day": day.isoformat(),
            "when": " · ".join(filter(None, [dates[0], fields.get("time")])),
            "round_name": fields.get("round"), "url": None}


LINK_LABELS = {
    "interview": re.compile(r"\b(?:join\s+(?:the\s+|your\s+)?(?:interview|meeting|call)|(?:interview|meeting|video call)\s+(?:link|url))\b", re.I),
    "assessment": re.compile(r"\b(?:(?:start|launch|open|take)\s+(?:your\s+|the\s+)?(?:assessment|test|oa)|(?:assessment|test|oa)\s+(?:link|url))\b", re.I),
}


def labelled_link(kind, body):
    """Accept a unique join target beside an explicit invitation label."""
    label = LINK_LABELS.get(kind)
    if not label:
        return None
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    links = set()
    for i, line in enumerate(lines):
        for match in label.finditer(line):
            tail = line[match.end():].lstrip(" :-–—")
            if not tail and i + 1 < len(lines):
                tail = lines[i + 1]
            # A rendered HTML button can contain a visible URL followed by its href.
            target_match = re.match(r"""(?:https://[^\s<>"']+\s+)?<(https://[^\s<>]+)>""", tail)
            if target_match:
                target = target_match.group(1)
            else:
                target_match = re.match(r"""https://[^\s<>"']+""", tail)
                if not target_match:
                    continue
                target = target_match.group().rstrip(".,;!")
            try:
                parts = urlsplit(target)
                if parts.hostname and not parts.username and not parts.password and len(target) <= 3000:
                    links.add(target)
            except ValueError:
                continue
    return next(iter(links)) if len(links) == 1 else None
