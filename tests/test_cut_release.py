from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts/check-release-candidate.sh"
SUCCESS = [{"event": "push", "run_number": 1, "conclusion": "success"}]
DRY_RUN = [{"event": "workflow_dispatch", "run_number": 1, "conclusion": "success"}]
REVIEWED: list[dict[str, object]] = [{"type": "required_reviewers", "reviewers": [{"type": "User"}]}, {"type": "branch_policy"}]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd, check=True, text=True, capture_output=True,
    ).stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A clone whose main has a releasable commit followed by a newer one."""
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    git(clone, "checkout", "-q", "-B", "main")
    (clone / "scripts").mkdir()
    (clone / "src/md_blueprints").mkdir(parents=True)
    version_check = clone / "scripts/check-release-version.sh"
    version_check.write_text((REPO_ROOT / "scripts/check-release-version.sh").read_text(encoding="utf-8"), encoding="utf-8")
    version_check.chmod(0o755)
    for version in ("1.2.3", "1.2.4"):
        (clone / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
        (clone / "src/md_blueprints/__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
        (clone / "RELEASE_NOTES.md").write_text(f"**Full diff:** https://example.com/v1.0.0...v{version}\n", encoding="utf-8")
        git(clone, "add", "-A")
        git(clone, "commit", "-q", "-m", version)
    git(clone, "push", "-q", "origin", "main")
    return clone


def check(
    checkout: Path, version: str = "v1.2.3", commit: str = "", *,
    ci: list[dict[str, object]] = SUCCESS, dry_run: list[dict[str, object]] = DRY_RUN,
    protection: list[dict[str, object]] = REVIEWED,
) -> subprocess.CompletedProcess[str]:
    bin_dir = checkout.parent / "bin"
    bin_dir.mkdir()
    for name, payload in (
        ("ci", {"workflow_runs": ci}), ("release", {"workflow_runs": dry_run}), ("env", {"protection_rules": protection}),
    ):
        (bin_dir / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    gh = bin_dir / "gh"
    # Called as: gh api <path> --jq <filter>
    gh.write_text(
        "#!/usr/bin/env bash\n"
        'case "$2" in\n'
        f'  */ci.yaml/runs?head_sha=*"&branch=main"*) file="{bin_dir}/ci.json" ;;\n'
        f'  */release.yaml/runs?head_sha=*"&branch=main"*) file="{bin_dir}/release.json" ;;\n'
        f'  */environments/release-approval) file="{bin_dir}/env.json" ;;\n'
        "  *) exit 1 ;;\n"
        "esac\n"
        'jq -r "$4" "$file"\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    return subprocess.run(
        [str(SCRIPT), version, commit or git(checkout, "rev-parse", "HEAD~1")],
        cwd=checkout, text=True, capture_output=True, env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
    )


def test_release_candidate_can_be_older_than_main(checkout: Path) -> None:
    result = check(checkout)
    assert result.returncode == 0, result.stderr
    assert "Ready to release v1.2.3" in result.stdout


@pytest.mark.parametrize("version, commit, message", [
    ("v1.2", "", "vMAJOR.MINOR.PATCH"),
    ("v1.2.3; echo injected", "", "vMAJOR.MINOR.PATCH"),
    ("v1.2.3", "main", "full 40-character SHA"),
    ("v1.2.3", "0" * 40, "is not on origin/main"),
    ("v1.2.4", "", "Tag mismatch"),
])
def test_release_candidate_rejects_wrong_inputs(checkout: Path, version: str, commit: str, message: str) -> None:
    result = check(checkout, version, commit)
    assert result.returncode != 0
    assert message in result.stderr


def test_release_candidate_rejects_commit_outside_main(checkout: Path) -> None:
    git(checkout, "commit", "-q", "--allow-empty", "-m", "local only")
    result = check(checkout, commit=git(checkout, "rev-parse", "HEAD"))
    assert result.returncode != 0
    assert "is not on origin/main" in result.stderr


def test_release_candidate_rejects_existing_tag(checkout: Path) -> None:
    git(checkout, "push", "-q", "origin", "HEAD~1:refs/tags/v1.2.3")
    result = check(checkout)
    assert result.returncode != 0
    assert "already exists" in result.stderr


@pytest.mark.parametrize("runs", [
    [],
    [{"event": "push", "run_number": 1, "conclusion": None}],
    [{"event": "pull_request", "run_number": 1, "conclusion": "success"}],
    [*SUCCESS, {"event": "workflow_dispatch", "run_number": 2, "conclusion": "failure"}],
])
@pytest.mark.parametrize("workflow", ["ci", "release"])
def test_release_candidate_requires_latest_runs_to_pass(
    checkout: Path, workflow: str, runs: list[dict[str, object]],
) -> None:
    result = check(checkout, ci=runs) if workflow == "ci" else check(checkout, dry_run=runs)
    assert result.returncode != 0
    assert f"The latest {workflow}.yaml run on main" in result.stderr


def test_release_candidate_requires_an_approver(checkout: Path) -> None:
    result = check(checkout, protection=[{"type": "branch_policy"}])
    assert result.returncode != 0
    assert "must have a required reviewer" in result.stderr


def test_cut_release_waits_for_approval_and_starts_the_release() -> None:
    text = (REPO_ROOT / ".github/workflows/cut_release.yaml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    jobs = workflow["jobs"]
    assert workflow["permissions"] == {"contents": "read"}
    assert "write" not in jobs["check"]["permissions"].values()
    assert jobs["tag"]["needs"] == "check"
    assert jobs["tag"]["environment"] == "release-approval"
    for job in jobs.values():
        assert "github.ref == 'refs/heads/main'" in job["if"]
        # Inputs reach shell only as environment variables.
        assert all("${{" not in step.get("run", "") for step in job["steps"])
    assert 'gh workflow run release.yaml --ref "$RELEASE_VERSION"' in jobs["tag"]["steps"][-1]["run"]
