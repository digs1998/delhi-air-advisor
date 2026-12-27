"""Secrets must stay out of the Docker image. Skipped when Docker isn't running."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True)


pytestmark = pytest.mark.skipif(
    not shutil.which("docker") or docker("info").returncode != 0,
    reason="Docker is not running")


def test_dockerignore_keeps_env_files_out_of_the_build(tmp_path):
    shutil.copy(ROOT / ".dockerignore", tmp_path)
    for name in (".env", ".env.backup", "keep.txt"):
        (tmp_path / name).write_text("fake")
    # Copy the whole build context, the worst case, and list what arrived.
    (tmp_path / "Dockerfile").write_text(
        "FROM python:3.13-slim\nCOPY . /ctx\nRUN ls -A /ctx\n")
    result = docker("build", "--no-cache", "--progress=plain", str(tmp_path))
    assert result.returncode == 0, result.stderr
    listed = result.stderr.split("RUN ls -A /ctx")[-1]
    assert "keep.txt" in listed
    assert ".env" not in listed


def test_image_has_app_but_no_env_file_and_runs_unprivileged():
    tag = "delhi-air-advisor:test"
    result = docker("build", "-t", tag, str(ROOT))
    assert result.returncode == 0, result.stderr
    result = docker("run", "--rm", "--network=none", tag, "sh", "-c",
                    "id -u; ls -A /app; python -c 'import ingest'")
    assert result.returncode == 0, result.stderr
    uid, *files = result.stdout.split()
    assert uid != "0"
    assert sorted(files) == ["data", "ingest.py", "requirements.txt"]
