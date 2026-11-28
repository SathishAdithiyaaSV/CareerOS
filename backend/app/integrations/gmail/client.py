"""Bounded Gmail metadata synchronization; message bodies are never fetched."""
from dataclasses import dataclass
from datetime import UTC, datetime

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
            messages.append(MessageMetadata(msg_id, payload.get("threadId"), sender[:500] if isinstance(sender, str) else None, subject[:1000] if isinstance(subject, str) else None, received))
        return messages, checkpoint, started_at, False
