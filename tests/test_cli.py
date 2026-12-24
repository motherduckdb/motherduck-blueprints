from __future__ import annotations

from pathlib import Path

import pytest

from md_blueprints import cli


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("selection", ["", " ", ", ,"])
def test_cli_rejects_empty_explicit_selection(selection: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["deploy", "--blueprints", selection]) == 1
    assert "must contain at least one blueprint name" in capsys.readouterr().err


@pytest.mark.parametrize("args,message", [
    (["init", "DIR", "--write"], "init does not support --write"),
    (["init", "DIR", "--json"], "init does not support --json"),
    (["validate", "--dry-run"], "validate does not support --dry-run"),
    (["changed", "--target", "prod"], "changed does not support --target. Run md-blueprints changed --help"),
    (["validate", "unexpected"], "unexpected argument 'unexpected' for validate"),
    (["cleanup", "--json"], "cleanup --json requires --dry-run"),
    (["import", "--blueprints", "x"], "import selects remote UUIDs: use --resource KIND:UUID"),
])
def test_commands_reject_flags_they_do_not_support(
    args: list[str], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    args = [str(tmp_path / "init-target") if arg == "DIR" else arg for arg in args]
    root = [] if args[0] == "init" else ["--root", str(FIXTURES / "simple")]
    assert cli.main([*args, *root]) == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / "init-target").exists()



@pytest.mark.parametrize("command", ["plan", "deploy", "verify", "render"])
def test_branch_never_reaches_a_stable_target(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    root = ["--root", str(FIXTURES / "simple")]
    assert cli.main([command, *root, "--target", "prod", "--branch", "feature/x"]) == 2
    assert "--branch scopes preview resources and cannot be used with target 'prod'" in capsys.readouterr().err


def test_branch_without_target_selects_preview(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["render", "--root", str(FIXTURES / "simple"), "--branch", "feature/x"]) == 0
    assert "Simple Dive:feature/x (Preview)" in capsys.readouterr().out


def test_schema_errors_name_the_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import shutil

    shutil.copytree(FIXTURES / "simple", tmp_path, dirs_exist_ok=True)
    (tmp_path / "blueprints/simple-dive/blueprint.yml").write_text("", encoding="utf-8")
    assert cli.main(["validate", "--root", str(tmp_path)]) == 1
    assert "Error: blueprints/simple-dive/blueprint.yml: $.schemaVersion is required" in capsys.readouterr().err

    (tmp_path / "blueprints/simple-dive/blueprint.yml").write_bytes("name: caf\u00e9".encode("utf-16"))
    assert cli.main(["validate", "--root", str(tmp_path)]) == 1
    assert "the file is not UTF-8 text" in capsys.readouterr().err

def test_new_rejects_dry_run_without_writing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "motherduck.yml").write_text(
        'schemaVersion: 1\nrepository: {name: cli-new}\ninclude: ["flights/**/blueprint.yml"]\n'
        "targets:\n  preview: {mode: preview}\n  prod: {mode: production}\n",
        encoding="utf-8",
    )
    assert cli.main(["new", "flight", "events", "--root", str(tmp_path), "--dry-run"]) == 2
    assert "new does not support --dry-run" in capsys.readouterr().err
    assert not (tmp_path / "flights").exists()


def test_validate_rejects_unknown_blueprint_selection(capsys: pytest.CaptureFixture[str]) -> None:
    root = str(FIXTURES / "simple")
    assert cli.main(["validate", "--root", root, "--blueprints", "does-not-exist"]) == 1
    assert "Unknown blueprint(s): does-not-exist. Valid names: simple-dive" in capsys.readouterr().err
    assert cli.main(["validate", "--root", root, "--blueprints", "simple-dive"]) == 0


def test_command_help_lists_only_that_commands_options(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["deploy", "--help"]) == 0
    output = capsys.readouterr().out
    assert "--skip-verification" in output and "--blueprints" in output
    assert "--dry-run" not in output and "--dbt" not in output


def test_unknown_command_is_reported_before_project_lookup(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["valdiate", "--root", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "unknown command 'valdiate'" in err
    assert "motherduck.yml" not in err


def test_options_before_the_command_remain_supported() -> None:
    assert cli.main(["--root", str(FIXTURES / "simple"), "validate"]) == 0


def test_key_errors_explain_the_missing_value(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def missing(options: object) -> None:
        raise KeyError("database")

    monkeypatch.setitem(cli.HANDLERS, "validate", missing)
    assert cli.main(["validate"]) == 1
    err = capsys.readouterr().err
    assert "Missing required value 'database'" in err
    assert "Error: 'database'" not in err


def test_validate_warns_about_legacy_context_and_undiscovered_packages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    import shutil

    shutil.copytree(FIXTURES / "simple", tmp_path, dirs_exist_ok=True)
    stray = tmp_path / "blueprints/team/nested-dive"
    shutil.copytree(tmp_path / "blueprints/simple-dive", stray)
    assert cli.main(["validate", "--root", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert "Validation passed" in captured.out
    assert (
        "warning: blueprints/team/nested-dive/blueprint.yml is not matched by the include patterns in "
        'motherduck.yml, so it is not validated or deployed; add "blueprints/**/blueprint.yml" to include'
    ) in captured.err

    assert cli.main(["validate", "--root", str(FIXTURES / "complex")]) == 0
    assert "warning: resources.context is supported for compatibility" in capsys.readouterr().err


def test_validate_warns_about_misnamed_manifests(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import shutil

    shutil.copytree(FIXTURES / "simple", tmp_path, dirs_exist_ok=True)
    stray = tmp_path / "blueprints/yaml-dive"
    shutil.copytree(tmp_path / "blueprints/simple-dive", stray)
    (stray / "blueprint.yml").rename(stray / "blueprint.yaml")

    assert cli.main(["validate", "--root", str(tmp_path)]) == 0

    assert (
        "warning: blueprints/yaml-dive/blueprint.yaml is not read: Blueprints reads only files named exactly "
        "blueprint.yml"
    ) in capsys.readouterr().err


def test_changed_explains_why_an_unknown_base_selects_every_package(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    import shutil
    import subprocess

    shutil.copytree(FIXTURES / "simple", tmp_path, dirs_exist_ok=True)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert cli.main(["changed", "--root", str(tmp_path), "--base", "nope"]) == 0
    captured = capsys.readouterr()
    assert captured.out.split() == ["simple-dive"]
    assert "warning: could not compare nope...HEAD (ambiguous argument 'nope...HEAD'" in captured.err


def test_unknown_command_suggests_the_closest_one(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["valdate"]) == 2
    assert "unknown command 'valdate'. Did you mean 'validate'?" in capsys.readouterr().err


def test_bare_invocation_lists_the_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 2
    assert "validate" in capsys.readouterr().err


def test_interrupt_exits_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    def interrupt(options: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setitem(cli.HANDLERS, "validate", interrupt)
    assert cli.main(["validate", "--root", str(FIXTURES / "simple")]) == 130
    assert "Interrupted: md-blueprints validate stopped before it finished" in capsys.readouterr().err


def test_duplicate_names_list_every_owner(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import shutil

    shutil.copytree(FIXTURES / "simple", tmp_path, dirs_exist_ok=True)
    copy = tmp_path / "blueprints/other-dive"
    shutil.copytree(tmp_path / "blueprints/simple-dive", copy)
    manifest = copy / "blueprint.yml"
    manifest.write_text(manifest.read_text().replace("name: simple-dive", "name: other-dive"))

    assert cli.main(["validate", "--root", str(tmp_path), "--target", "prod"]) == 1
    err = capsys.readouterr().err
    assert "Duplicate names in target prod:\n- Dive title 'Simple Dive' is used by other-dive.dives.example and " \
        "simple-dive.dives.example" in err
    assert "placeholder branch" not in err

    assert cli.main(["validate", "--root", str(tmp_path), "--target", "preview"]) == 1
    assert "rendered with the placeholder branch feature/mock-test" in capsys.readouterr().err


def test_validate_warns_about_required_databases_problems(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import shutil

    shutil.copytree(FIXTURES / "simple", tmp_path, dirs_exist_ok=True)
    source = tmp_path / "blueprints/simple-dive/src/dive.tsx"
    original = source.read_text()
    source.write_text(original.replace('alias: "simple"', 'alias: "wiki"'))
    assert cli.main(["validate", "--root", str(tmp_path)]) == 0
    assert (
        "warning: blueprints/simple-dive/src/dive.tsx: REQUIRED_DATABASES aliases (wiki) differ from "
        "requiredResources in simple-dive.dives.example (simple)"
    ) in capsys.readouterr().err

    source.write_text(original.replace('[{ alias: "simple"', '[{ alias: ALIAS'))
    assert cli.main(["validate", "--root", str(tmp_path)]) == 0
    assert "REQUIRED_DATABASES must be a static array, so plan and deploy stop" in capsys.readouterr().err


def test_dive_source_names_the_packages_that_have_a_dive(capsys: pytest.CaptureFixture[str]) -> None:
    root = Path(__file__).resolve().parents[1]
    assert cli.main(["dive-source", "--root", str(root), "--blueprints", "wikipedia-pageviews-ingest"]) == 1
    assert "Packages with a Dive: wikipedia-pageviews" in capsys.readouterr().err


def test_help_groups_commands_by_task_and_lists_every_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    grouped = [name for _, names in cli.COMMAND_GROUPS for name in names]
    assert sorted(grouped) == sorted(cli.COMMANDS)
    for title, names in cli.COMMAND_GROUPS:
        assert f"{title}:" in out
        assert all(f"  {name} " in out for name in names)
    assert out.index("Check locally") < out.index("Read or change MotherDuck")
    assert "Typical workflow:" in out and "md-blueprints <command> --help" in out


def test_new_without_arguments_shows_examples(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["new"]) == 2
    err = capsys.readouterr().err
    assert "new needs a kind and a name" in err and "md-blueprints new project revenue" in err


def test_preview_without_branch_and_unknown_target_say_what_to_do(capsys: pytest.CaptureFixture[str]) -> None:
    root = str(FIXTURES / "simple")
    assert cli.main(["render", "--root", root, "--target", "preview"]) == 1
    err = capsys.readouterr().err
    assert "Preview target requires --branch" in err and "Next: add --branch <branch-name>" in err

    assert cli.main(["render", "--root", root, "--target", "staging"]) == 1
    assert "docs/setup-your-repository.md#add-staging-optional" in capsys.readouterr().err

    assert cli.main(["render", "--root", root, "--target", "qa"]) == 1
    assert "add targets.qa to motherduck.yml" in capsys.readouterr().err


def test_dive_source_without_a_package_lists_the_packages_with_a_dive(capsys: pytest.CaptureFixture[str]) -> None:
    root = Path(__file__).resolve().parents[1]
    assert cli.main(["dive-source", "--root", str(root)]) == 1
    assert "requires exactly one --blueprints NAME. Packages with a Dive: wikipedia-pageviews" in capsys.readouterr().err


def test_validate_warns_that_branch_is_ignored_for_a_stable_target(capsys: pytest.CaptureFixture[str]) -> None:
    root = str(FIXTURES / "simple")
    assert cli.main(["validate", "--root", root, "--target", "prod", "--branch", "x"]) == 0
    assert "--branch only scopes preview resources and is ignored for target 'prod'" in capsys.readouterr().err
    assert cli.main(["validate", "--root", root, "--branch", "x"]) == 0
    assert "is ignored" not in capsys.readouterr().err


def test_changed_notes_that_no_base_lists_every_package(capsys: pytest.CaptureFixture[str]) -> None:
    root = str(FIXTURES / "simple")
    assert cli.main(["changed", "--root", root]) == 0
    captured = capsys.readouterr()
    assert captured.out.split() == ["simple-dive"]
    assert "note: no --base revision given, so every package is listed" in captured.err
    assert cli.main(["changed", "--root", root, "--all", "--json"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == '["simple-dive"]' and captured.err == ""


def test_legacy_root_before_command_accepts_a_directory_named_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from md_blueprints.init import run_init

    run_init(tmp_path / "list")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", "list", "validate"]) == 0
    assert "Validation passed for 2 blueprint(s)." in capsys.readouterr().out
