"""The pre-commit hook must block OpenAQ-style keys. All keys here are random fakes."""
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("line", [
    "OPENAQ_API_KEY={}",
    'session.headers["X-API-Key"] = "{}"',
    'k = "{}"',
])
def test_hook_blocks_commit_with_key(tmp_path, line):
    assert commit(tmp_path, line.format(secrets.token_hex(32))) != 0


@pytest.mark.parametrize("line", [
    "DATA_GOV_API_KEY={}",
    'url = "https://api.data.gov.in/resource/x?api-key={}&format=json"',
    'params = {{"api-key": "{}"}}',
])
def test_hook_blocks_commit_with_data_gov_key(tmp_path, line):
    assert commit(tmp_path, line.format(secrets.token_hex(28))) != 0


def test_hook_allows_url_that_reads_the_key_from_a_variable(tmp_path):
    assert commit(tmp_path, 'url = f"https://x.in/r?api-key={key}"') == 0


def test_hook_allows_clean_commit(tmp_path):
    assert commit(tmp_path, 'key = os.environ["OPENAQ_API_KEY"]') == 0


def commit(repo, text):
    for name in (".gitleaks.toml", ".pre-commit-config.yaml"):
        shutil.copy(ROOT / name, repo / name)
    (repo / "app.py").write_text(text + "\n")

    def run(*cmd):
        return subprocess.run(cmd, cwd=repo, capture_output=True)

    for cmd in (["git", "init"], ["pre-commit", "install"], ["git", "add", "-A"]):
        assert run(*cmd).returncode == 0
    return run("git", "-c", "user.name=t", "-c", "user.email=t@example.com",
               "commit", "-m", "test").returncode
