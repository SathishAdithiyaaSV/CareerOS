import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from typing import Any
from urllib.parse import urlsplit

import httpx


class GreenhouseError(RuntimeError):
    pass


@dataclass(frozen=True)
class NormalizedJob:
    source: str
    external_id: str
    company: str
    title: str
    description: str | None
    location: str | None
    employment_type: str | None
    application_url: str
    posted_at: datetime | None
    content_hash: str


class GreenhouseClient:
    """Read-only client for Greenhouse's documented public job board feed."""

    base_url = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(timeout=httpx.Timeout(15.0), follow_redirects=False)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def list_jobs(self, board_token: str) -> list[NormalizedJob]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", board_token):
            raise GreenhouseError("Invalid Greenhouse board token")
        try:
            response = self.client.get(f"{self.base_url}/{board_token}/jobs", params={"content": "true"})
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise GreenhouseError(f"Greenhouse board fetch failed: {error}") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise GreenhouseError("Greenhouse response does not contain a jobs list")
        return [self._normalize(board_token, record) for record in payload["jobs"] if isinstance(record, dict)]

    @staticmethod
    def _normalize(board_token: str, record: dict[str, Any]) -> NormalizedJob:
        job_id = record.get("id")
        title = record.get("title")
        url = record.get("absolute_url")
        if job_id is None or not isinstance(title, str) or not title.strip() or not isinstance(url, str):
            raise GreenhouseError("Greenhouse job record is missing id, title, or application URL")
        parsed_url = urlsplit(url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise GreenhouseError("Greenhouse job record has an invalid application URL")
        description = record.get("content")
        if description is not None and not isinstance(description, str):
            description = None
        location = record.get("location") or {}
        location_name = location.get("name") if isinstance(location, dict) else None
        # Greenhouse's updated_at is not a posting date.
        created_at = record.get("first_published")
        posted_at = None
        if isinstance(created_at, str):
            try:
                posted_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            except ValueError:
                pass
        if not isinstance(location_name, str):
            location_name = None
        company = board_token
        content_hash = hashlib.sha256(
            "\n".join([title, description or "", location_name or "", url]).encode()
        ).hexdigest()
        return NormalizedJob(
            source="greenhouse",
            external_id=str(job_id),
            company=company,
            title=unescape(title).strip(),
            description=unescape(description) if description else None,
            location=unescape(location_name).strip() if isinstance(location_name, str) else None,
            employment_type=None,
            application_url=url,
            posted_at=posted_at,
            content_hash=content_hash,
        )
