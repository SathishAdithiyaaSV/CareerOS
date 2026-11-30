"""Read public HTTPS job pages using a validated, pinned public IP per request."""
import ipaddress
import json
import socket
from hashlib import sha256
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from protego import Protego

from app.integrations.greenhouse.client import NormalizedJob

AGENT = "CareerOS"
GOOGLE = "https://www.google.com/about/careers/applications/jobs/results/"


def normalized(source, key, company, title, description, location, url, employment=None):
    if not isinstance(company, str) or not company.strip() or not isinstance(title, str) or not title.strip():
        raise ValueError("Posting has no employer or job title")
    if urlsplit(url).scheme != "https":
        raise ValueError("Posting needs a public HTTPS link")
    digest = sha256(json.dumps([title, description, location, url]).encode()).hexdigest()
    return NormalizedJob(source, key, company.strip()[:255], title.strip()[:500],
                         description, str(location)[:255] if location else None, employment, url, None, digest)


def public_get(url, limit):
    target = httpx.URL(url)
    host = target.host
    if target.scheme != "https" or not host or target.userinfo or target.port not in (None, 443):
        raise ValueError("Enter a public HTTPS job link")
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        raise ValueError("Use the original employer posting for this job")
    addresses = [ipaddress.ip_address(r[4][0]) for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
        raise ValueError("Only public career sites are supported")
    # Connect to the validated address while verifying TLS against the original host.
    with httpx.Client(timeout=12, trust_env=False) as client:
        with client.stream("GET", target.copy_with(host=str(addresses[0])),
                           headers={"Host": host, "User-Agent": AGENT, "Accept-Encoding": "identity"},
                           extensions={"sni_hostname": host}) as response:
            data = bytearray()
            if response.is_success:
                for chunk in response.iter_bytes(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("Career page exceeds the import size limit")
            return response.status_code, response.headers, data.decode("utf-8", errors="replace")


def career_page(url):
    for _ in range(5):
        robots_url = str(httpx.URL(url).copy_with(path="/robots.txt", query=None, fragment=None))
        status, _, rules = public_get(robots_url, 600_000)
        if status not in (404, 410) and (status != 200 or not Protego.parse(rules).can_fetch(url, AGENT)):
            raise ValueError("This career site does not allow automated reading")
        status, headers, html = public_get(url, 5_000_000)
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            url = urljoin(url, headers["location"])
            continue
        if status != 200:
            raise ValueError(f"Career site returned HTTP {status}")
        return url, BeautifulSoup(html, "html.parser")
    raise ValueError("Career link has too many redirects")


def google_listings():
    _, page = career_page(GOOGLE)
    jobs = {}
    for link in page.select('li a[href^="jobs/results/"]'):
        path = link["href"].split("/")[-1]
        key = path.split("-")[0]
        card = link.find_parent("li")
        title = card.find("h3")
        if key.isdigit() and title:
            location = google_location(card)
            jobs[key] = normalized("google", key, "Google", title.get_text(strip=True),
                                   card.get_text(" ", strip=True), location, GOOGLE + path)
    if not jobs:
        raise ValueError("No Google listings found on the results page")
    return list(jobs.values())


def google_location(container):
    icon = container.find(string=lambda value: value and value.strip() == "place")
    if icon:
        return icon.parent.parent.get_text(" ", strip=True).removeprefix("place").strip()
    return None


def parse_posting(url, page):
    path = urlsplit(url)
    if path.hostname == "www.google.com" and path.path.startswith(urlsplit(GOOGLE).path):
        key = path.path.rstrip("/").split("/")[-1].split("-")[0]
        title = page.select_one("h2.p1N2lc")
        if key.isdigit() and title:
            detail = title.parent.parent
            return normalized("google", key, "Google", title.get_text(strip=True),
                              detail.get_text(" ", strip=True), google_location(detail), url.split("?")[0])
    postings = []
    for script in page.select('script[type="application/ld+json"]'):
        try:
            stack = [json.loads(script.get_text())]
        except ValueError:
            continue
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                kind = item.get("@type")
                if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
                    postings.append(item)
                elif "@graph" in item:
                    stack.append(item["@graph"])
    if len(postings) != 1:
        raise ValueError("Paste a single job posting from a supported board or a page with JobPosting data")
    job = postings[0]
    org = job.get("hiringOrganization") or {}
    location = job.get("jobLocation") or {}
    if isinstance(location, list):
        location = next(iter(location), {})
    address = location.get("address", {}) if isinstance(location, dict) else {}
    identity = job.get("identifier")
    identity = identity.get("value") if isinstance(identity, dict) else identity
    key = sha256(f"{path.hostname}/{identity or path.path + '?' + path.query}".encode()).hexdigest()
    return normalized("career_page", key, org.get("name") if isinstance(org, dict) else org,
                      job.get("title"), job.get("description"), address.get("addressLocality")
                      if isinstance(address, dict) else address, url)
