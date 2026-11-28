from urllib.parse import urlencode

import httpx


class OAuthError(RuntimeError):
    pass


def authorization_url(client_id: str, redirect_uri: str, state: str) -> str:
    # No scope grants access to public information only. Never request repo or public_repo.
    query = urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "state": state, "scope": ""})
    return f"https://github.com/login/oauth/authorize?{query}"


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str) -> tuple[str, int, str]:
    try:
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            response = client.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"}, data={"client_id": client_id, "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri})
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict) or not isinstance(result.get("access_token"), str) or result.get("scope") != "":
                raise OAuthError("GitHub authorization failed or granted unexpected scopes")
            token = result["access_token"]
            response = client.get("https://api.github.com/user", headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})
            response.raise_for_status()
            if "X-OAuth-Scopes" not in response.headers or response.headers["X-OAuth-Scopes"].strip():
                raise OAuthError("GitHub token has unexpected scopes")
            identity = response.json()
            if not isinstance(identity, dict) or not isinstance(identity.get("id"), int) or not isinstance(identity.get("login"), str):
                raise OAuthError("GitHub returned an invalid identity")
            return token, identity["id"], identity["login"]
    except (httpx.HTTPError, ValueError) as error:
        raise OAuthError("GitHub authorization request failed") from error
