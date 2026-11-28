import httpx
import pytest

from app.integrations.greenhouse.client import GreenhouseClient, GreenhouseError


def test_normalizes_documented_public_job_feed() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 42,
                        "title": "Platform Engineer",
                        "content": "Build &amp; operate services",
                        "location": {"name": "Remote"},
                        "absolute_url": "https://example.com/jobs/42",
                        "updated_at": "2026-11-28T10:30:00Z",
                    }
                ]
            },
        )
    )
    client = GreenhouseClient(httpx.Client(transport=transport))

    jobs = client.list_jobs("example")

    assert jobs[0].external_id == "42"
    assert jobs[0].description == "Build & operate services"
    assert jobs[0].location == "Remote"
    assert jobs[0].posted_at is None


def test_rejects_malformed_job_record() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"jobs": [{"id": 1}]}))
    client = GreenhouseClient(httpx.Client(transport=transport))

    with pytest.raises(GreenhouseError, match="missing id"):
        client.list_jobs("example")


def test_rejects_path_like_board_token() -> None:
    client = GreenhouseClient(httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))))

    with pytest.raises(GreenhouseError, match="Invalid"):
        client.list_jobs("example/../private")
