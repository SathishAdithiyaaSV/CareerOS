from urllib.parse import urlencode
import httpx

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class GmailError(RuntimeError):
    pass


def authorization_url(client_id: str, redirect_uri: str, state: str) -> str:
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str) -> tuple[str, str, str]:
    try:
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            response = client.post("https://oauth2.googleapis.com/token", data={"client_id": client_id, "client_secret": client_secret, "redirect_uri": redirect_uri, "code": code, "grant_type": "authorization_code"})
            response.raise_for_status()
            token = response.json()
            scopes = set(token.get("scope", "").split())
            if scopes != {SCOPE} or not isinstance(token.get("refresh_token"), str) or not isinstance(token.get("access_token"), str):
                raise GmailError("Gmail consent did not grant the required read-only offline access")
            profile = client.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", headers={"Authorization": f"Bearer {token['access_token']}"})
            profile.raise_for_status()
            profile_data = profile.json()
            email = profile_data.get("emailAddress")
            history_id = profile_data.get("historyId")
            if not isinstance(email, str) or len(email) > 320:
                raise GmailError("Gmail profile is invalid")
            if not isinstance(history_id, str) or not history_id.isdigit() or len(history_id) > 100:
                raise GmailError("Gmail profile checkpoint is invalid")
            return token["refresh_token"], email, history_id
    except (httpx.HTTPError, ValueError, KeyError, AttributeError) as error:
        raise GmailError("Gmail authorization failed") from error
