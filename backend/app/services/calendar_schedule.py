"""Recover a single assigned interview/OA slot from labelled recruiter details."""
import re
from datetime import datetime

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
