"""Safety rules for the GitHub Actions workflows."""
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text()


def test_actions_are_pinned_to_exact_commits():
    used = re.findall(r"uses:\s*(\S+)", CI)
    assert used
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action) for action in used)


def test_ci_is_read_only_and_uses_no_secrets():
    assert re.search(r"permissions:\s*\n\s+contents: read\n", CI)
    assert "write" not in CI
    assert "secrets." not in CI
    assert "pull_request_target" not in CI


def test_ci_python_matches_the_docker_image():
    image = re.search(r"FROM python:([\d.]+)", (ROOT / "Dockerfile").read_text())[1]
    assert f'python-version: "{image}"' in CI
