from pathlib import Path
import subprocess
import sys

import pytest

from md_blueprints.init import action_tag, run_init
from md_blueprints.schema import ValidationError
from md_blueprints.upgrade import add_token_secrets, run_upgrade, update_action_pins


@pytest.fixture(autouse=True)
def latest_release(monkeypatch: pytest.MonkeyPatch) -> None:
    """Explicit versions are checked against the latest release; keep these tests off the network."""
    monkeypatch.setenv("MD_BLUEPRINTS_LATEST_VERSION", "1.2.4")


def test_upgrade_preserves_reusable_workflow_paths_and_unrelated_actions() -> None:
    text = (
        "jobs:\n  deploy:\n"
        "    uses: 'motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v0.4.3' # keep\n"
        "  other:\n    uses: another/repo/.github/workflows/deploy.yml@v1\n"
    )
    updated, count = update_action_pins(text, "1.2.3")
    assert count == 1
    assert updated == text.replace("@v0.4.3", "@v1.2.3")


def test_inline_action_pin_and_comment_are_preserved() -> None:
    text = "steps:\n  - {uses: 'motherduckdb/motherduck-blueprints@v0', with: {command: validate}} # keep\n"
    updated, count = update_action_pins(text, "1.2.3")
    assert count == 1
    assert updated == text.replace("@v0", "@v1.2.3")


def test_upgrade_preserves_yaml_anchors() -> None:
    text = "steps:\n  - uses: &blueprints motherduckdb/motherduck-blueprints@v0\n  - uses: *blueprints\n"
    updated, count = update_action_pins(text, "1.2.3")
    assert count == 1
    assert updated == text.replace("@v0", "@v1.2.3")


TOKEN_LINES = (
    "    # Passes only this secret. The reusable job reads it from the GitHub Environment its target selects.\n"
    "    secrets:\n      MOTHERDUCK_TOKEN: ${{ secrets.MOTHERDUCK_TOKEN }}\n"
)


def test_token_secret_is_added_to_reusable_deploy_and_cleanup_callers() -> None:
    text = (
        "jobs:\n  deploy:\n"
        "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v0.7.7 # keep\n"
        "    with:\n      target: prod\n"
        "  cleanup:\n"
        "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_cleanup_preview_blueprints.yaml@v0.7.7"
    )
    updated, count = add_token_secrets(text)
    assert count == 2
    assert updated == (
        "jobs:\n  deploy:\n"
        "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v0.7.7 # keep\n"
        + TOKEN_LINES + "    with:\n      target: prod\n"
        "  cleanup:\n"
        "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_cleanup_preview_blueprints.yaml@v0.7.7\n"
        + TOKEN_LINES.rstrip("\n")
    )
    assert add_token_secrets(updated) == (updated, 0)


@pytest.mark.parametrize("job", [
    "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v0\n"
    "    secrets: inherit\n",
    "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v0\n"
    "    secrets:\n      MOTHERDUCK_TOKEN: ${{ secrets.STAGING_TOKEN }}\n",
    "    uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_blueprints_doctor.yaml@v0\n",
    "    uses: another/repo/.github/workflows/reusable_deploy_blueprints.yaml@v1\n",
    "    {uses: motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v0}\n",
])
def test_token_secret_leaves_other_jobs_unchanged(job: str) -> None:
    text = "jobs:\n  deploy:\n" + job
    assert add_token_secrets(text) == (text, 0)


def test_upgrade_passes_the_token_from_callers_generated_before_it_was_required(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    run_init(tmp_path)
    workflows = tmp_path / ".github/workflows"
    generated = {name: (workflows / name).read_text() for name in ("deploy_blueprints.yaml", "cleanup_preview_blueprints.yaml")}
    for name, text in generated.items():
        assert TOKEN_LINES in text
        (workflows / name).write_text(text.replace(TOKEN_LINES, ""))
    run_upgrade(tmp_path, to_version="1.2.3", write=True)
    assert "Passing MOTHERDUCK_TOKEN to 2 reusable workflow job(s)" in capsys.readouterr().out
    for name, text in generated.items():
        assert (workflows / name).read_text() == text.replace(f"@{action_tag()}", "@v1.2.3")


def test_invalid_workflow_does_not_partially_upgrade(tmp_path: Path) -> None:
    run_init(tmp_path)
    before = (tmp_path / "Makefile").read_bytes()
    (tmp_path / ".github/workflows/broken.yml").write_text("steps: [")
    with pytest.raises(ValidationError, match="Invalid workflow YAML"):
        run_upgrade(tmp_path, to_version="1.2.3", write=True)
    assert (tmp_path / "Makefile").read_bytes() == before


def test_upgrade_previews_then_updates_only_tooling_pins(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_init(tmp_path)
    workflow = tmp_path / ".github/workflows/custom.yml"
    workflow.write_text(
        "steps:\n  - uses: 'motherduckdb/motherduck-blueprints@v0.1.0' # pinned\n"
        "    with:\n      blueprints: revenue\n  - uses: actions/checkout@v7\n"
    )
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    run_upgrade(tmp_path, to_version="1.2.3")
    assert {path: path.read_bytes() for path in before} == before
    preview = capsys.readouterr().out
    assert "+CLI_VERSION := 1.2.3" in preview
    assert "selects every package" in preview
    run_upgrade(tmp_path, to_version="1.2.3", write=True)
    guidance = capsys.readouterr().out
    assert "make sync-preview" in guidance
    assert "README, docs, editor schemas and examples stay as they were" in guidance
    assert workflow.read_text() == (
        "steps:\n  - uses: 'motherduckdb/motherduck-blueprints@v1.2.3' # pinned\n"
        "    with:\n      blueprints: revenue\n  - uses: actions/checkout@v7\n"
    )
    for path, content in before.items():
        if path.name != "Makefile" and ".github/workflows" not in str(path):
            assert path.read_bytes() == content
    run_upgrade(tmp_path, to_version="1.2.3", write=True)
    assert "already aligned" in capsys.readouterr().out


def test_upgrade_rejects_external_workflow_before_any_write(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    run_init(root)
    outside = tmp_path / "external.yml"
    outside.write_text("steps:\n  - uses: motherduckdb/motherduck-blueprints@v0.1.0\n")
    (root / ".github/workflows/extra.yml").symlink_to(outside)
    original = (root / "Makefile").read_bytes()
    with pytest.raises(ValidationError, match="must stay within"):
        run_upgrade(root, to_version="1.2.3", write=True)
    assert (root / "Makefile").read_bytes() == original


def test_customer_make_upgrade_prepares_pins_with_one_command(tmp_path: Path) -> None:
    run_init(tmp_path)
    cli = Path(sys.executable).parent / "md-blueprints"
    result = subprocess.run(
        ["make", f"CLI={cli}", "upgrade", "VERSION=1.2.3"],
        cwd=tmp_path, text=True, capture_output=True, check=True,
    )
    assert "+CLI_VERSION := 1.2.3" in result.stdout
    assert "Updated tooling pins" in result.stdout
    assert "CLI_VERSION := 1.2.3" in (tmp_path / "Makefile").read_text()


def test_cleanup_upgrade_preserves_adopted_resources_and_legacy_files(tmp_path: Path) -> None:
    """A customer upgrade changes pins, never removes old layout or adoption metadata."""
    run_init(tmp_path)
    files = {
        'projects/customer/blueprint.yml': (
            'name: customer\nresources:\n  flights:\n    existing:\n'
            '      id: 00000000-0000-0000-0000-000000000001\n'
            '      owner: customer@example.com\n      manageSchedule: false\n'
        ),
        'projects/customer/src/flight.py': '# customer source\n',
        'templates/blueprint/README.md': 'Customized old scaffold\n',
        'shared/README.md': 'Customer guidance\n',
        'docs/github-setup.md': 'Existing local documentation\n',
        '.devcontainer/devcontainer.json': '{"name":"Customer workspace"}\n',
        '.github/workflows/legacy.yaml': (
            'name: Custom deploy\non: [workflow_dispatch]\njobs:\n  deploy:\n'
            '    runs-on: ubuntu-latest\n    environment: customer-production\n'
            '    steps:\n      - uses: motherduckdb/motherduck-blueprints@v0.4.3\n'
            '        env:\n          MOTHERDUCK_TOKEN: ${{ secrets.MOTHERDUCK_TOKEN }}\n'
            '        with: {command: deploy, target: prod}\n'
        ),
    }
    for file_name, text in files.items():
        path = tmp_path / file_name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    run_upgrade(tmp_path, to_version='1.2.3', write=True)
    after = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    assert after.keys() == before.keys()
    for name, content in before.items():
        if name.as_posix().startswith('.github/workflows/'):
            expected, _ = update_action_pins(content.decode(), '1.2.3')
            assert after[name] == expected.encode()
        elif name != Path('Makefile'):
            assert after[name] == content


def test_offline_upgrade_never_contacts_github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    from md_blueprints.cli import main

    run_init(tmp_path)
    monkeypatch.delenv("MD_BLUEPRINTS_LATEST_VERSION", raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("network used offline"))
    with pytest.raises(ValidationError, match="Cannot determine the latest release offline. Pass --to X.Y.Z"):
        run_upgrade(tmp_path, offline=True)
    assert main(["upgrade", "--root", str(tmp_path), "--offline", "--to", "1.2.3", "--write"]) == 0
    assert "CLI_VERSION := 1.2.3" in (tmp_path / "Makefile").read_text()


def test_upgrade_updates_the_makefile_without_blueprints_workflows(tmp_path: Path) -> None:
    import shutil

    run_init(tmp_path)
    shutil.rmtree(tmp_path / ".github/workflows")

    run_upgrade(tmp_path, to_version="1.2.3", write=True)

    assert "CLI_VERSION := 1.2.3" in (tmp_path / "Makefile").read_text()


def test_upgrade_refuses_an_unreleased_version_before_any_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    run_init(tmp_path)
    original = (tmp_path / "Makefile").read_bytes()
    with pytest.raises(ValidationError, match="md-blueprints 9.9.9 is not released; the latest release is 1.2.4"):
        run_upgrade(tmp_path, to_version="9.9.9", write=True)
    assert (tmp_path / "Makefile").read_bytes() == original

    run_upgrade(tmp_path, to_version="1.2.4", write=True)
    run_upgrade(tmp_path, to_version="1.2.3", write=True)
    assert "warning: 1.2.3 is older than the current CLI_VERSION 1.2.4" in capsys.readouterr().out
