import json

import pytest
from bs4 import BeautifulSoup
from app.integrations.career_pages import parse_posting, public_get


def test_import_single_posting_in_graph():
    posting = {"@type": "JobPosting", "title": "Engineer", "description": "Build products",
               "hiringOrganization": {"name": "Acme"}, "identifier": {"value": "123"},
               "jobLocation": {"address": {"addressLocality": "Bengaluru"}}}
    url = "https://careers.example.org/jobs/engineer"
    def page(records):
        data = json.dumps({"@graph": records})
        return BeautifulSoup(f'<script type="application/ld+json">{data}</script>', "html.parser")
    job = parse_posting(url, page([posting]))
    assert (job.company, job.title, job.location) == ("Acme", "Engineer", "Bengaluru")
    assert parse_posting(url+"?utm_source=mail", page([posting])).external_id == job.external_id
    with pytest.raises(ValueError):
        parse_posting(url, page([posting, posting]))


@pytest.mark.parametrize("url", ["http://careers.example.org/job", "https://127.0.0.1/job",
                                 "https://[::1]/job", "https://user:pass@example.org/job"])
def test_import_requires_public_https(url):
    with pytest.raises(ValueError):
        public_get(url, 100)
