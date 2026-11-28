import base64

import httpx
import pytest

from app.integrations.github.client import GitHubClient, GitHubError


def test_fetches_bounded_readme_with_provenance():
    def response(request):
        if request.url.path.endswith("/readme"):
            return httpx.Response(200, json={"encoding": "base64", "size": 5, "content": base64.b64encode(b"hello").decode(), "path": "README.md", "sha": "abc"})
        return httpx.Response(200, json={"full_name": "alice/demo", "default_branch": "main", "description": None})

    client = GitHubClient(client=httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(response)))
    evidence = client.fetch_evidence("alice", "demo")
    assert (evidence.readme_text, evidence.readme_sha) == ("hello", "abc")


def test_large_readme_is_rejected():
    def response(request):
        if request.url.path.endswith("/readme"):
            return httpx.Response(200, json={"encoding": "base64", "size": 100001})
        return httpx.Response(200, json={"full_name": "alice/demo", "default_branch": "main"})

    client = GitHubClient(client=httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(response)))
    with pytest.raises(GitHubError, match="size limit"):
        client.fetch_evidence("alice", "demo")


def test_rejects_path_traversal():
    client = GitHubClient(client=httpx.Client(base_url="https://api.github.com"))
    with pytest.raises(GitHubError, match="Invalid"):
        client.fetch_evidence("alice", "../secret")
