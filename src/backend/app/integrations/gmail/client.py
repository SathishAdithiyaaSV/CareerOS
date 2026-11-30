"""Bounded sync of new Gmail inbox messages; bodies are never persisted here."""
import base64
import binascii
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser

import httpx

from app.core.config import get_settings
from app.integrations.gmail.oauth import GmailError


class InvalidCredential(GmailError):
    pass


class HistoryExpired(GmailError):
    pass


@dataclass(frozen=True)
class MessageMetadata:
    message_id: str
    thread_id: str | None
    sender: str | None
    subject: str | None
    received_at: datetime | None
    body: str | None = field(default=None, repr=False)


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "blockquote"}:
            self.hidden += 1
        elif tag == "a" and not self.hidden:
            self.anchor = dict(attrs).get("href")
        elif tag in {"p", "br", "div", "li"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor and not self.hidden:
            if self.anchor.startswith("https://"):
                self.parts.append(" <" + self.anchor + "> ")
            self.anchor = None
        if tag in {"script", "style", "blockquote"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def extract_body(payload: object) -> str | None:
    """Extract a small plain-text body, ignoring attachments and quoted history."""
    plain, html = [], []
    stack = [(payload, 0)]
    visited = 0
    while stack:
        part, depth = stack.pop()
        visited += 1
        if visited > 100 or depth > 10 or not isinstance(part, dict):
            return None
        if part.get("filename"):
            continue
        children = part.get("parts", [])
        if isinstance(children, list):
            stack.extend((child, depth + 1) for child in reversed(children))
        mime = part.get("mimeType")
        body = part.get("body")
        if mime not in {"text/plain", "text/html"} or not isinstance(body, dict) or body.get("attachmentId"):
            continue
        encoded = body.get("data")
        if not isinstance(encoded, str) or len(encoded) > 100_000:
            continue
        try:
            decoded = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8", errors="replace")
        except (ValueError, binascii.Error):
            continue
        (plain if mime == "text/plain" else html).append(decoded)
    if html:
        parser = _HTMLText()
        parser.feed("\n".join(html))
        rendered = "".join(parser.parts)
        text = rendered if not plain or "<https://" in rendered else "\n".join(plain)
    elif plain:
        text = "\n".join(plain)
    else:
        return None
    lines = []
    for line in text.splitlines():
        if line.lstrip().startswith(">") or re.match(r"^On .{0,200} wrote:\s*$", line.strip(), re.IGNORECASE):
            break
        lines.append(line)
    text = "\n".join(lines).strip()
    # Long or malformed messages must be reviewed rather than partially sent.
    return text if text and len(text) <= 12_000 else None


class GmailClient:
    def __init__(self, refresh_token: str, client: httpx.Client | None = None):
        self.refresh_token = refresh_token
        self.client = client or httpx.Client(timeout=15, follow_redirects=False)
        self._owns_client = client is None
        self.access_token = None

    def close(self):
        if self._owns_client:
            self.client.close()

    def _refresh(self):
        settings = get_settings()
        response = self.client.post("https://oauth2.googleapis.com/token", data={"client_id": settings.google_client_id, "client_secret": settings.google_client_secret, "refresh_token": self.refresh_token, "grant_type": "refresh_token"})
        if response.status_code == 400:
            try:
                if response.json().get("error") == "invalid_grant":
                    raise InvalidCredential("Gmail authorization expired or revoked")
            except ValueError:
                pass
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str):
            raise GmailError("Gmail token response is invalid")
        self.access_token = payload["access_token"]

    def _get(self, path: str, params=None):
        if not self.access_token:
            self._refresh()
        response = self.client.get("https://gmail.googleapis.com/gmail/v1/users/me/" + path, headers={"Authorization": f"Bearer {self.access_token}"}, params=params)
        if response.status_code == 401:
            raise InvalidCredential("Gmail authorization expired or revoked")
        return response

    def _history(self, start: str, on_step=lambda: None) -> tuple[set[str], str]:
        ids: set[str] = set()
        page = None
        for _ in range(10):
            on_step()
            params = {"startHistoryId": start, "historyTypes": "messageAdded", "labelId": "INBOX", "maxResults": 100}
            if page:
                params["pageToken"] = page
            response = self._get("history", params)
            if response.status_code == 404:
                raise HistoryExpired("Gmail history expired")
            response.raise_for_status()
            payload = response.json()
            for item in payload.get("history", []):
                for addition in item.get("messagesAdded", []):
                    msg_id = addition.get("message", {}).get("id")
                    if isinstance(msg_id, str):
                        ids.add(msg_id)
            page = payload.get("nextPageToken")
            if not page:
                checkpoint = payload.get("historyId")
                if not isinstance(checkpoint, str) or not checkpoint.isdigit() or len(checkpoint) > 100:
                    raise GmailError("Gmail history checkpoint missing")
                return ids, checkpoint
        raise GmailError("Gmail history exceeds the bounded sync limit")

    def current_checkpoint(self) -> tuple[str, datetime]:
        started_at = datetime.now(UTC)
        started_at = started_at.replace(microsecond=(started_at.microsecond // 1000) * 1000)
        profile = self._get("profile")
        profile.raise_for_status()
        baseline = profile.json().get("historyId")
        if not isinstance(baseline, str) or not baseline.isdigit() or len(baseline) > 100:
            raise GmailError("Gmail profile checkpoint missing")
        return baseline, started_at

    def fetch_changes(self, history_id: str | None, started_at: datetime | None, on_step=lambda: None) -> tuple[list[MessageMetadata], str, datetime, bool]:
        if history_id is None or started_at is None:
            on_step()
            baseline, baseline_time = self.current_checkpoint()
            return [], baseline, baseline_time, True
        ids, checkpoint = self._history(history_id, on_step)
        if len(ids) > 1000:
            raise GmailError("Gmail sync exceeds the bounded message limit")
        messages = []
        for msg_id in sorted(ids):
            on_step()
            if not msg_id.isalnum() or len(msg_id) > 200:
                raise GmailError("Invalid Gmail message identifier")
            # Check labels and arrival time without requesting any headers.
            response = self._get(f"messages/{msg_id}", {"format": "metadata", "fields": "id,labelIds,internalDate"})
            if response.status_code == 404:
                continue
            response.raise_for_status()
            preliminary = response.json()
            labels = preliminary.get("labelIds", [])
            if not isinstance(labels, list) or "INBOX" not in labels or "SENT" in labels or "DRAFT" in labels:
                continue
            try:
                preliminary_received = datetime.fromtimestamp(int(preliminary.get("internalDate")) / 1000, UTC)
            except (TypeError, ValueError, OverflowError, OSError):
                continue
            if preliminary_received < started_at:
                continue
            on_step()
            response = self._get(f"messages/{msg_id}", [("format", "metadata"), ("metadataHeaders", "From"), ("metadataHeaders", "Subject")])
            if response.status_code == 404:
                continue
            response.raise_for_status()
            payload = response.json()
            labels = payload.get("labelIds", [])
            if not isinstance(labels, list) or "INBOX" not in labels or "SENT" in labels or "DRAFT" in labels:
                continue
            headers = {entry.get("name", "").casefold(): entry.get("value") for entry in payload.get("payload", {}).get("headers", []) if isinstance(entry, dict) and isinstance(entry.get("name"), str)}
            sender, subject = headers.get("from"), headers.get("subject")
            try:
                received = datetime.fromtimestamp(int(payload.get("internalDate")) / 1000, UTC)
            except (TypeError, ValueError, OverflowError, OSError):
                received = None
            if received is None or received < started_at:
                continue
            body_text = None
            size = payload.get("sizeEstimate")
            if isinstance(size, int) and 0 <= size <= 1_000_000:
                on_step()
                full = self._get(f"messages/{msg_id}", {"format": "full"})
                if full.status_code != 404:
                    full.raise_for_status()
                    full_payload = full.json()
                    full_labels = full_payload.get("labelIds", [])
                    if not isinstance(full_labels, list) or "INBOX" not in full_labels or "SENT" in full_labels or "DRAFT" in full_labels or full_payload.get("internalDate") != payload.get("internalDate"):
                        continue
                    body_text = extract_body(full_payload.get("payload"))
            messages.append(MessageMetadata(msg_id, payload.get("threadId"), sender[:500] if isinstance(sender, str) else None, subject[:1000] if isinstance(subject, str) else None, received, body_text))
        return messages, checkpoint, started_at, False
