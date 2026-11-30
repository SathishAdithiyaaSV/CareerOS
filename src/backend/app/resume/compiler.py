"""Compile controlled resume content in an isolated, networkless container."""

import os
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

from pypdf import PdfReader

from app.services.live_monitor import emit
from app.resume.content import ResumeContent
from app.resume.latex_renderer import render_resume

IMAGE = "careeros-resume-compiler:local"
MAX_PDF_BYTES = 5_000_000


class CompilationError(RuntimeError):
    pass


def compile_resume(content: ResumeContent, approved_evidence: dict[str, str], timeout_seconds: int = 60) -> tuple[str, bytes]:
    tex = render_resume(content, approved_evidence)
    return tex, compile_source(tex, timeout_seconds)


def compile_source(tex: str, timeout_seconds: int = 35) -> bytes:
    if not 0 < len(tex.encode()) <= 128_000:
        raise CompilationError("LaTeX source must be between 1 and 128,000 bytes")
    emit("Tool", "LaTeX compiler", "Compile the résumé to PDF in the isolated local container.")
    container_name = f"careeros-resume-{uuid4().hex}"
    with tempfile.TemporaryDirectory(prefix="careeros-resume-") as directory:
        path = Path(directory)
        command = [
            "docker", "run", "--rm", "--name", container_name,
            "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit=64", "--memory=512m",
            "--cpus=1", "--user", f"{os.getuid()}:{os.getgid()}",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m", "--workdir", "/tmp",
            "--ulimit", "fsize=6000000:6000000", "--env", "openin_any=p", "--env", "openout_any=p",
            "--entrypoint", "/bin/sh", "-i", IMAGE, "-ec",
            "cat > resume.tex; pdflatex -no-shell-escape -interaction=nonstopmode "
            "-halt-on-error resume.tex >/dev/null; test -f resume.pdf && test ! -L resume.pdf; "
            "head -c 5000001 resume.pdf",
        ]
        try:
            with (path / "resume.pdf").open("wb") as output:
                result = subprocess.run(command, input=tex.encode(), stdout=output, stderr=subprocess.DEVNULL,
                                        timeout=timeout_seconds, check=False)
            if result.returncode != 0:
                raise CompilationError("LaTeX compilation failed. Check the source for missing braces, commands or packages.")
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
        return pdf
