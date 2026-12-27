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


DEPLOY = (ROOT / ".github" / "workflows" / "deploy.yml").read_text()


def test_deploy_actions_are_pinned_to_exact_commits():
    used = re.findall(r"uses:\s*(\S+)", DEPLOY)
    assert used
    assert all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action) for action in used)


def test_deploy_runs_every_3_hours_and_never_for_pull_requests():
    assert 'cron: "17 */3 * * *"' in DEPLOY
    assert "pull_request" not in DEPLOY


def test_key_is_used_once_and_only_the_deploy_job_can_publish():
    assert DEPLOY.count("secrets.") == 1
    build, deploy = DEPLOY.split("\n  deploy:\n")
    assert "write" not in build
    assert "secrets." not in deploy
