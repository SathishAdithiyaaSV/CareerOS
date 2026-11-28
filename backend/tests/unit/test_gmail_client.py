import httpx
import pytest
from datetime import UTC, datetime
from app.integrations.gmail.client import GmailClient, HistoryExpired
from app.integrations.gmail.oauth import SCOPE, authorization_url


def test_oauth_requests_readonly_offline_scope():
    from urllib.parse import parse_qs, urlparse
    query = parse_qs(urlparse(authorization_url("client", "http://localhost/callback", "state")).query)
    assert query["scope"] == [SCOPE]
    assert query["access_type"] == ["offline"]


def test_incremental_sync_fetches_metadata_and_advances_checkpoint(monkeypatch):
    requests = []
    def handle(request):
        requests.append(str(request.url))
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "temporary"})
        if request.url.path.endswith("/history"):
            return httpx.Response(200, json={"history": [{"messagesAdded": [{"message": {"id": "abc123"}}]}], "historyId": "101"})
        return httpx.Response(200, json={"threadId": "thread1", "labelIds": ["INBOX"], "internalDate": "1700000000000", "payload": {"headers": [{"name": "From", "value": "recruiter@example.com"}, {"name": "Subject", "value": "Interview"}]}})
    client = GmailClient("refresh", httpx.Client(transport=httpx.MockTransport(handle)))
    messages, checkpoint, _, baseline_created = client.fetch_changes("100", datetime(2023, 1, 1, tzinfo=UTC))
    assert checkpoint == "101" and not baseline_created
    assert messages[0].subject == "Interview"
    assert any("format=metadata" in url for url in requests)
    assert any("labelId=INBOX" in url for url in requests)


def test_expired_history_never_scans_old_mail():
    paths = []
    def handle(request):
        paths.append(request.url.path)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "temporary"})
        return httpx.Response(404)
    client = GmailClient("refresh", httpx.Client(transport=httpx.MockTransport(handle)))
    with pytest.raises(HistoryExpired):
        client.fetch_changes("old", datetime(2023, 1, 1, tzinfo=UTC))
    assert not any(path.endswith("/messages") or path.endswith("/profile") for path in paths)


def test_initial_sync_only_establishes_checkpoint():
    paths = []
    def handle(request):
        paths.append(request.url.path)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "temporary"})
        return httpx.Response(200, json={"historyId": "200"})
    client = GmailClient("refresh", httpx.Client(transport=httpx.MockTransport(handle)))
    messages, checkpoint, started_at, baseline_created = client.fetch_changes(None, None)
    assert messages == [] and checkpoint == "200" and started_at and baseline_created
    assert not any(path.endswith("/messages") or path.endswith("/history") for path in paths)


def test_skips_sent_drafts_archived_and_old_messages_without_reading_their_headers():
    metadata_requests = []
    labels = {"a1": ["INBOX", "SENT"], "a2": ["DRAFT"], "a3": [], "a4": ["INBOX"], "a5": ["INBOX"]}
    def handle(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "temporary"})
        if request.url.path.endswith("/history"):
            return httpx.Response(200, json={"history": [{"messagesAdded": [{"message": {"id": item}} for item in labels]}], "historyId": "101"})
        message_id = request.url.path.rsplit("/", 1)[-1]
        if request.url.params.get_list("metadataHeaders"):
            metadata_requests.append(message_id)
        date = "1600000000000" if message_id == "a4" else "1800000000000"
        return httpx.Response(200, json={"labelIds": labels[message_id], "internalDate": date, "payload": {"headers": []}})
    client = GmailClient("refresh", httpx.Client(transport=httpx.MockTransport(handle)))
    messages, _, _, _ = client.fetch_changes("100", datetime(2023, 1, 1, tzinfo=UTC))
    assert [message.message_id for message in messages] == ["a5"]
    assert metadata_requests == ["a5"]
