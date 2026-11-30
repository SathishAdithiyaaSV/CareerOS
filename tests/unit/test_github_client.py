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


def test_list_filters_other_owners_private_forks_and_archived():
    def repo(repo_id, owner_id, **flags):
        return {"id": repo_id, "name": f"repo-{repo_id}", "owner": {"id": owner_id, "login": "alice"}, "private": False, "fork": False, "archived": False, **flags}

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[repo(1, 7), repo(2, 8), repo(3, 7, fork=True), repo(4, 7, private=True), repo(5, 7, archived=True)]))
    client = GitHubClient(client=httpx.Client(base_url="https://api.github.com", transport=transport))
    repos, truncated = client.list_owned_public_repositories(7)
    assert [item.github_id for item in repos] == [1]
    assert truncated is False


def test_list_fetches_multiple_pages():
    def handle(request):
        page = int(request.url.params["page"])
        ids = range(100) if page == 1 else range(100, 101)
        return httpx.Response(200, json=[{"id": item, "name": f"repo-{item}", "owner": {"id": 7, "login": "alice"}, "private": False, "fork": False, "archived": False} for item in ids])
    client = GitHubClient(client=httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(handle)))
    repos, truncated = client.list_owned_public_repositories(7)
    assert len(repos) == 101
    assert not truncated


def test_revoked_token_prompts_reconnect():
    from app.integrations.github.client import GitHubAuthorizationExpired
    client = GitHubClient(client=httpx.Client(base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda request: httpx.Response(401))))
    with pytest.raises(GitHubAuthorizationExpired, match="Reconnect GitHub"):
        client.list_owned_public_repositories(1)
