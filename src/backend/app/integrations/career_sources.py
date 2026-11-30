import re
from urllib.parse import parse_qs, urlsplit

import httpx

from app.integrations.career_pages import career_page, google_listings, normalized, parse_posting
from app.integrations.greenhouse.client import GreenhouseClient

# One bounded sample per source keeps the opportunities feed usable on a local machine.
CATALOG = ("google", "lever_palantir", "ashby_openai", "stripe")
LIMIT = 30


def lever_job(item, company):
    categories = item.get("categories") or {}
    return normalized("lever", item["id"], company, item["text"], item.get("descriptionPlain"),
                      categories.get("location"), item["hostedUrl"], categories.get("commitment"))


def ashby_jobs(board):
    response = httpx.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}", timeout=25)
    response.raise_for_status()
    return response.json()["jobs"]


def ashby_job(item, company):
    return normalized("ashby", item["id"], company, item["title"], item.get("descriptionPlain"),
                      item.get("location"), item["jobUrl"], item.get("employmentType"))


def list_source(source, client):
    if source == "google":
        return google_listings()
    if source == "lever_palantir":
        response = httpx.get("https://api.lever.co/v0/postings/palantir", params={"mode": "json", "limit": LIMIT}, timeout=20)
        response.raise_for_status()
        return [lever_job(item, "Palantir") for item in response.json()[:LIMIT]]
    if source == "ashby_openai":
        return [ashby_job(item, "OpenAI") for item in ashby_jobs("openai") if item.get("isListed")][:LIMIT]
    jobs = client.list_jobs(source)
    return jobs[:LIMIT] if source in CATALOG else jobs


def import_link(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.username is not None or parsed.password is not None or parsed.port not in (443, None):
        raise ValueError("Enter a public HTTPS job link")
    parts = parsed.path.strip("/")
    host = parsed.hostname
    if host in ("stripe.com", "www.stripe.com") and parts == "jobs/search":
        key = parse_qs(parsed.query).get("gh_jid", [""])[0]
        if key.isascii() and key.isdigit():
            url = f"https://job-boards.greenhouse.io/stripe/jobs/{key}"
            return import_link(url)
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        match = re.fullmatch(r"([\w-]+)/jobs/(\d+)", parts, re.ASCII)
        if match:
            board, key = match.groups()
            response = httpx.get(f"{GreenhouseClient.base_url}/{board}/jobs/{key}", timeout=15)
            response.raise_for_status()
            return GreenhouseClient._normalize(board, response.json())
    match = re.fullmatch(r"([\w-]+)/([a-fA-F0-9-]{36})(?:/apply|/application)?", parts, re.ASCII)
    if match:
        board, key = match.groups()
        if host in ("jobs.lever.co", "jobs.eu.lever.co"):
            api = "api.eu.lever.co" if host == "jobs.eu.lever.co" else "api.lever.co"
            response = httpx.get(f"https://{api}/v0/postings/{board}/{key}", params={"mode": "json"}, timeout=15)
            response.raise_for_status()
            return lever_job(response.json(), "Palantir" if board == "palantir" else board)
        if host == "jobs.ashbyhq.com":
            for item in ashby_jobs(board):
                if item["id"] == key:
                    return ashby_job(item, "OpenAI" if board == "openai" else board)
            raise ValueError("The posting is no longer on this company board")
    final_url, page = career_page(url)
    return parse_posting(final_url, page)
