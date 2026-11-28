import httpx
from app.integrations.gmail.client import GmailClient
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
        return httpx.Response(200, json={"threadId": "thread1", "internalDate": "1700000000000", "payload": {"headers": [{"name": "From", "value": "recruiter@example.com"}, {"name": "Subject", "value": "Interview"}]}})
    client = GmailClient("refresh", httpx.Client(transport=httpx.MockTransport(handle)))
    messages, checkpoint, resync = client.fetch_changes("100")
    assert checkpoint == "101" and not resync
    assert messages[0].subject == "Interview"
    assert any("format=metadata" in url for url in requests)


def test_expired_history_uses_controlled_recent_resync():
    def handle(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "temporary"})
        if request.url.path.endswith("/profile"):
            return httpx.Response(200, json={"historyId": "200"})
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"messages": []})
        if request.url.params.get("startHistoryId") == "old":
            return httpx.Response(404)
        return httpx.Response(200, json={"historyId": "201"})
    client = GmailClient("refresh", httpx.Client(transport=httpx.MockTransport(handle)))
    messages, checkpoint, resync = client.fetch_changes("old")
    assert messages == [] and checkpoint == "201" and resync
