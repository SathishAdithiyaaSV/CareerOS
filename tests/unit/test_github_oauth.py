from urllib.parse import parse_qs, urlparse

from app.integrations.github.oauth import authorization_url


def test_authorization_does_not_request_write_scopes():
    query = parse_qs(urlparse(authorization_url("client", "http://localhost/callback", "state")).query, keep_blank_values=True)
    assert query["scope"] == [""]
    assert query["state"] == ["state"]
