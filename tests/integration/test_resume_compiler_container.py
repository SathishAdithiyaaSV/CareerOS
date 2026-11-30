import os

import pytest
from pypdf import PdfReader
from io import BytesIO

from app.resume.compiler import compile_resume
from app.resume.content import ResumeBullet, ResumeContent, ResumeProject

pytestmark = pytest.mark.skipif(os.getenv("CAREEROS_COMPILER_TESTS") != "1", reason="requires locally built compiler image")


def test_compiles_readable_pdf_with_real_container():
    content = ResumeContent(name="Demo Candidate", projects=[ResumeProject(title="Project", bullets=[ResumeBullet(text="Built a service", evidence_refs=["fact"])])])
    tex, pdf = compile_resume(content, {"fact": "Built a service"})
    assert "Built a service" in tex
    assert len(PdfReader(BytesIO(pdf), strict=True).pages) == 1
