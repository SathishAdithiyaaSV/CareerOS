from unittest.mock import patch
import subprocess

import pytest

from app.resume.compiler import CompilationError, compile_resume
from app.resume.content import ResumeBullet, ResumeContent, ResumeProject


def sample():
    return ResumeContent(name="Candidate", projects=[ResumeProject(title="Project", bullets=[ResumeBullet(text="Built a service", evidence_refs=["e1"])])])


def test_compilation_failure_is_not_success():
    with patch("app.resume.compiler.subprocess.run", return_value=subprocess.CompletedProcess([], 1)):
        with pytest.raises(CompilationError, match="failed"):
            compile_resume(sample(), {"e1": "Built a service"})


def test_compiler_not_invoked_for_unsupported_claim():
    with patch("app.resume.compiler.subprocess.run") as run:
        with pytest.raises(ValueError, match="Unsupported"):
            compile_resume(sample(), {"e1": "A different statement"})
        run.assert_not_called()


def test_timeout_is_reported_and_cleanup_attempted():
    with patch("app.resume.compiler.subprocess.run", side_effect=[subprocess.TimeoutExpired("docker", 1), subprocess.CompletedProcess([], 0)]) as run:
        with pytest.raises(CompilationError, match="timed out"):
            compile_resume(sample(), {"e1": "Built a service"}, timeout_seconds=1)
        assert run.call_count == 2
