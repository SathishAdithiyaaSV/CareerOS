"""Compile controlled resume content in an isolated, networkless container."""

import os
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

from pypdf import PdfReader

from app.resume.content import ResumeContent
from app.resume.latex_renderer import render_resume

IMAGE = "careeros-resume-compiler:local"
MAX_PDF_BYTES = 5_000_000


class CompilationError(RuntimeError):
    pass


def compile_resume(content: ResumeContent, approved_evidence: dict[str, str], timeout_seconds: int = 60) -> tuple[str, bytes]:
    """Render a fixed template, compile it, and return verified TeX and PDF bytes.

    Only the renderer's output is accepted; arbitrary LaTeX is not an input.
    Docker must be available and the local compiler image built in advance.
    """
    tex = render_resume(content, approved_evidence)
    container_name = f"careeros-resume-{uuid4().hex}"
    with tempfile.TemporaryDirectory(prefix="careeros-resume-") as directory:
        path = Path(directory)
        (path / "resume.tex").write_text(tex, encoding="utf-8")
        command = [
            "docker", "run", "--rm", "--name", container_name,
            "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit=64", "--memory=512m",
            "--cpus=1", "--user", f"{os.getuid()}:{os.getgid()}",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m", "--mount",
            f"type=bind,src={path},dst=/work", IMAGE,
            "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "resume.tex",
        ]
        try:
            result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=timeout_seconds, check=False)
            if result.returncode != 0:
                raise CompilationError("Resume compiler failed; check that the compiler image is built")
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CompilationError("Resume compiler unavailable or timed out") from error
        finally:
            # A timed-out Docker client does not necessarily stop its container.
            try:
                subprocess.run(["docker", "rm", "-f", container_name], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        pdf_path = path / "resume.pdf"
        if not pdf_path.is_file() or not 0 < pdf_path.stat().st_size <= MAX_PDF_BYTES:
            raise CompilationError("Compiler did not produce a valid-sized PDF")
        try:
            with pdf_path.open("rb") as pdf_file:
                reader = PdfReader(pdf_file, strict=True)
                if reader.is_encrypted or not 1 <= len(reader.pages) <= 3:
                    raise CompilationError("Resume PDF has an invalid page count or encryption")
                for page in reader.pages:
                    _ = page.mediabox
                pdf_file.seek(0)
                pdf = pdf_file.read(MAX_PDF_BYTES + 1)
        except CompilationError:
            raise
        except Exception as error:
            raise CompilationError("Compiler produced an unreadable PDF") from error
        return tex, pdf
