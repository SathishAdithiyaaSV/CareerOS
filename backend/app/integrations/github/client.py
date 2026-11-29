import base64
import binascii
import re
from dataclasses import dataclass

import httpx

MAX_README_BYTES = 100_000
_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}")


class GitHubError(RuntimeError):
    pass


class GitHubAuthorizationExpired(GitHubError):
    pass


@dataclass(frozen=True)
class RepositoryEvidence:
    full_name: str
    description: str | None
    default_branch: str
    readme_path: str | None
    readme_sha: str | None
    readme_text: str | None


@dataclass(frozen=True)
class RepositorySummary:
    github_id: int
    owner: str
    name: str


class GitHubClient:
    """Read selected GitHub metadata without executing repository content."""

    def __init__(self, token: str | None = None, client: httpx.Client | None = None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.client = client or httpx.Client(base_url="https://api.github.com", headers=headers,
                                             timeout=15.0, follow_redirects=False)
        self._owns_client = client is None

    def close(self):
        if self._owns_client:
            self.client.close()

    def list_owned_public_repositories(self, github_user_id: int) -> tuple[list[RepositorySummary], bool]:
        """Fetch up to five pages and report when more repositories may exist."""
        try:
            repositories = []
            for page in range(1, 6):
                response = self.client.get("/user/repos", params={"visibility": "public", "affiliation": "owner", "per_page": 100, "page": page})
                if response.status_code == 401:
                    raise GitHubAuthorizationExpired("Reconnect GitHub to resume repository indexing.")
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, list):
                    raise GitHubError("Malformed repository list")
                for record in payload:
                    if not isinstance(record, dict) or record.get("private") is not False or record.get("fork") is not False or record.get("archived") is not False:
                        continue
                    owner = record.get("owner")
                    if not isinstance(owner, dict) or owner.get("id") != github_user_id:
                        continue
                    name, login, repo_id = record.get("name"), owner.get("login"), record.get("id")
                    if isinstance(repo_id, int) and isinstance(name, str) and isinstance(login, str) and _OWNER.fullmatch(login) and _REPO.fullmatch(name) and name not in {".", ".."}:
                        repositories.append(RepositorySummary(repo_id, login, name))
                if len(payload) < 100:
                    return repositories, False
            return repositories, True
        except (httpx.HTTPError, ValueError) as error:
            raise GitHubError("GitHub repository list failed") from error

    def fetch_evidence(self, owner: str, repo: str) -> RepositoryEvidence:
        if not _OWNER.fullmatch(owner) or not _REPO.fullmatch(repo) or repo in {".", ".."}:
            raise GitHubError("Invalid repository name")
        try:
            metadata_response = self.client.get(f"/repos/{owner}/{repo}")
            metadata_response.raise_for_status()
            metadata = metadata_response.json()
            readme_response = self.client.get(f"/repos/{owner}/{repo}/readme")
            if readme_response.status_code == 404:
                readme = None
            else:
                readme_response.raise_for_status()
                readme = readme_response.json()
            if not isinstance(metadata, dict) or not isinstance(metadata.get("full_name"), str) or not isinstance(metadata.get("default_branch"), str):
                raise GitHubError("Malformed repository metadata")
            path = sha = content = None
            if readme is not None:
                if not isinstance(readme, dict) or readme.get("encoding") != "base64" or not isinstance(readme.get("size"), int) or readme["size"] > MAX_README_BYTES:
                    raise GitHubError("README is malformed or exceeds the size limit")
                encoded = readme.get("content")
                if not isinstance(encoded, str) or len(encoded) > MAX_README_BYTES * 2:
                    raise GitHubError("README content exceeds the size limit")
                decoded = base64.b64decode("".join(encoded.split()), validate=True)
                if len(decoded) > MAX_README_BYTES:
                    raise GitHubError("README exceeds the size limit")
                content = decoded.decode("utf-8")
                path, sha = readme.get("path"), readme.get("sha")
                if not isinstance(path, str) or not isinstance(sha, str):
                    raise GitHubError("README provenance is missing")
            description = metadata.get("description")
            return RepositoryEvidence(metadata["full_name"], description if isinstance(description, str) else None,
                                      metadata["default_branch"], path, sha, content)
        except (httpx.HTTPError, ValueError, UnicodeDecodeError, binascii.Error) as error:
            raise GitHubError("GitHub repository fetch failed") from error
