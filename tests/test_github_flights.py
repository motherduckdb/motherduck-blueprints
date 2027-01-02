"""Contracts with GitHub Flight sync, origin and per-run usage in MotherDuck 2.0.1."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from e2e_support import REPO_ROOT, Cli, edit_yaml, import_snapshot, records, write_yaml
from md_blueprints.deploy import GITHUB_LINK_UNAVAILABLE, Deployer
from md_blueprints.importer import convert
from md_blueprints.project import Project

SHA = "a" * 40
ID = "00000000-0000-0000-0000-000000000033"
OTHER = "00000000-0000-0000-0000-000000000044"
ROOT = ("--blueprints", "nightly")
KEY = ("nightly", "flight", "load")


def package(starter: Path, *, source: dict[str, Any] | None = None, **values: Any) -> None:
    github = {"repository": "Acme/etl", "commit": SHA, "path": "flights/daily", **(source or {})}
    write_yaml(starter / "flights/nightly/blueprint.yml", {
        "schemaVersion": 1, "name": "nightly", "title": "Nightly",
        "resources": {"flights": {"load": {
            "name": "daily", "github": github, "targets": {"preview": {"name": "daily-${target.branch}"}},
            **values,
        }}},
    })


@pytest.mark.parametrize("source", [
    {"commit": "main"}, {"commit": "a" * 39}, {"commit": "a" * 40 + "\n"},
    {"path": "/tmp"}, {"path": "flights/../other"}, {"path": "dir//name"}, {"path": "dir/"},
    {"repository": "acme"}, {"repository": "a/.."}, {"repository": "acme/r@evil"},
    {"includeConfig": "yes"}, {"includeSecrets": True},
])
def test_github_source_requires_a_pinned_native_folder(
    starter: Path, md_cli: Cli, source: dict[str, Any],
) -> None:
    package(starter, source=source)
    assert "github" in md_cli.fails("validate", "--root", str(starter)).stderr
    assert not md_cli.fake.queries()


@pytest.mark.parametrize("local", [
    {"source": "main.py"}, {"requirements": "requirements.txt"}, {"chart": "file"},
    {"config": {}}, {"secrets": []}, {"maxRuntimeSec": 5}, {"manageSchedule": False},
    {"instanceType": "F4"}, {"accessTokenName": "job"}, {"scheduleCron": ""},
])
def test_github_source_cannot_silently_discard_local_settings(
    starter: Path, md_cli: Cli, local: dict[str, Any],
) -> None:
    package(starter, targets={"preview": {"name": "daily-${target.branch}"}, "prod": local})
    assert "github cannot be combined" in md_cli.fails("validate", "--root", str(starter)).stderr


def test_github_sync_uses_pinned_version_and_starts_runs_only_after_grants(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    package(starter, source={"path": "team's/app", "includeConfig": True, "includeSchedule": True},
            grants={"organization": True}, runOnDeploy=True, waitForRun="success")
    args = ("--root", str(starter), *ROOT)
    fake.seed(github_repositories=["acme/etl"])
    plan = records(md_cli.ok("plan", *args, "--json"))[KEY]
    assert "config and secrets, token, timeout and size, schedule" in plan["notes"] and SHA in plan["notes"]
    assert fake.mutations() == []
    md_cli.ok("deploy", *args)
    flight_id = fake.ids("flights")["daily"]
    create, grant, run = fake.mutations()
    assert "MD_CREATE_FLIGHT_FROM_GITHUB(" in create and f"Acme/etl@{SHA}:team''s/app" in create
    assert "include_config := true" in create and "include_schedule := true" in create
    assert "GRANT RUN" in grant and flight_id in grant
    assert "MD_RUN_FLIGHT" in run and "config" not in run
    assert any("MD_LIST_FLIGHT_RUNS" in query for query in fake.queries())
    fake.clear_log()
    package(starter, source={"path": "team's/app", "commit": "c" * 40})
    assert "origin differs" in md_cli.fails("verify", *args).stderr
    assert "origin differs" in records(md_cli.ok("plan", *args, "--json"))[KEY]["notes"]
    assert fake.mutations() == []
    md_cli.ok("deploy", *args)
    update, = fake.mutations()
    assert "MD_UPDATE_FLIGHT_FROM_GITHUB(" in update and flight_id in update
    assert "include_config := false" in update and "include_schedule := false" in update
    assert "c" * 40 in update
    fake.seed(github_repositories=[])
    md_cli.ok("verify", *args)


def test_preview_never_inherits_a_github_schedule(starter: Path, md_cli: Cli) -> None:
    package(starter, source={"path": "", "includeSchedule": True})
    fake = md_cli.fake
    fake.seed(github_repositories=["acme/etl"])
    args = ("--root", str(starter), *ROOT, "--branch", "topic")
    md_cli.ok("deploy", *args)
    create, = fake.mutations()
    assert "include_schedule := false" in create and f"Acme/etl@{SHA}'" in create
    flights = fake.state()["flights"]
    flights[fake.ids("flights")["daily-topic"]]["schedule"] = "0 * * * *"
    fake.seed(flights=flights)
    fake.clear_log()
    assert "existing preview Flight schedule" in md_cli.fails("deploy", *args).stderr
    assert not fake.mutations()


def test_github_preflight_blocks_all_writes_and_never_adopts_an_unrelated_source(starter: Path, md_cli: Cli) -> None:
    package(starter)
    fake = md_cli.fake
    args = ("--root", str(starter), "--skip-verification")
    fake.seed(github_repositories=["acme/elsewhere"])
    assert "No active" in md_cli.fails("deploy", *args).stderr
    fake.seed(failures={"MD_LIST_GITHUB_INSTALLATIONS": "unknown function"})
    assert "make install-deploy" in md_cli.fails("deploy", *args).stderr
    fake.seed(failures={}, github_repositories=["acme/etl"], current_user="builder",
              flights={ID: {"name": "daily", "owner": "builder"}})
    assert "different source" in md_cli.fails("deploy", *args).stderr
    targets = {"preview": {"name": "daily-${target.branch}"}, "prod": {"id": ID, "owner": "builder"}}
    package(starter, targets=targets)
    fake.seed(current_user="other")
    assert "only the Flight creator" in md_cli.fails("deploy", *args).stderr
    assert fake.mutations() == []
    fake.seed(current_user="builder")
    md_cli.ok("deploy", "--root", str(starter), *ROOT)
    update, = fake.mutations()
    assert ID in update and "MD_UPDATE_FLIGHT_FROM_GITHUB(" in update


def test_unconfirmed_sync_never_retries_grants_or_runs(starter: Path, md_cli: Cli) -> None:
    package(starter, grants={"organization": True}, runOnDeploy=True)
    fake = md_cli.fake
    fake.seed(github_repositories=["acme/etl"], returned_sha="c" * 40)
    failed = md_cli.fails("deploy", "--root", str(starter), *ROOT, "--skip-verification")
    assert "Could not confirm GitHub sync" in failed.stderr
    assert len(fake.mutations()) == 1
    fake.seed(returned_sha=SHA, drift_after_sync=True)
    failed = md_cli.fails("deploy", "--root", str(starter), *ROOT)
    assert "Deployment applied, but verification failed" in failed.stderr and "origin differs" in failed.stderr


def test_export_preserves_origin_for_review_without_enabling_sync() -> None:
    item = import_snapshot()[0]
    assert "sourceOrigin" not in convert(item, "prod")[2]
    origin = {"repo_full_name": "acme/repo", "path": "", "ref": "main", "commit_sha": SHA, "tree_sha": "b" * 40}
    item["content"]["origin"] = {"github": {**origin, "commit_subject": "skip this", "unrelated": "skip this"}}
    _, files, report = convert(item, "prod")
    assert report["sourceOrigin"] == json.loads(files["import.json"])["sourceOrigin"] == {"github": origin}
    flight = yaml.safe_load(files["blueprint.yml"])["resources"]["flights"]["imported"]
    assert flight["deploy"] is False and "github" not in flight and flight["manageSchedule"] is False
    assert any("without GitHub origin" in warning for warning in report["warnings"])


@pytest.mark.parametrize("state", ["in_sync", "syncing", "sync_failed", "folder_not_found", "broken"])
def test_live_github_link_stops_local_and_pinned_deploys_before_any_write(
    starter: Path, md_cli: Cli, state: str,
) -> None:
    package(starter)
    fake = md_cli.fake
    link = [state, "acme/etl", "refs/heads/main", "flights/daily"]
    pinned = {"name": "daily", "owner": "builder", "origin": ["acme/etl", "flights/daily", SHA], "github_link": link}
    local = {"name": "wikipedia-pageviews", "owner": "builder", "github_link": link}
    fake.seed(current_user="builder", github_repositories=["acme/etl"], flights={ID: pinned, OTHER: local})
    for name, flight_id in (("nightly", ID), ("wikipedia-pageviews-ingest", OTHER)):
        args = ("--root", str(starter), "--blueprints", name)
        failed = md_cli.fails("deploy", *args).stderr
        assert f"acme/etl@main:flights/daily (state: {state})" in failed
        assert f"motherduck github flight unlink {flight_id}" in failed and "#flight-github-link" in failed
        assert "nothing was changed" in " ".join(failed.split())
        assert "set targets.prod.deploy: false on this Flight" in " ".join(failed.split())
        assert "linked to GitHub" in md_cli.fails("plan", *args).stderr
    assert fake.mutations() == []
    # The live Flight still matches its pin, so a link alone is not a verification failure.
    md_cli.ok("verify", "--root", str(starter), *ROOT)


def test_paused_github_link_is_noted_and_deploys(starter: Path, md_cli: Cli) -> None:
    package(starter)
    fake = md_cli.fake
    fake.seed(current_user="builder", github_repositories=["acme/etl"], flights={ID: {
        "name": "daily", "owner": "builder", "origin": ["acme/etl", "flights/daily", "b" * 40],
        "github_link": ["paused", "acme/etl", "refs/tags/v1", ""],
    }})
    args = ("--root", str(starter), *ROOT)
    notes = records(md_cli.ok("plan", *args, "--json"))[KEY]["notes"]
    assert "paused GitHub link to acme/etl@v1: resuming it replaces" in notes
    md_cli.ok("deploy", *args)
    assert len(fake.mutations()) == 1


def test_mixed_setup_guide_leaves_the_linked_flight_to_github(starter: Path, md_cli: Cli) -> None:
    """Follow docs/sync-flights-from-github.md: deploy, hand over, link, preview, verify and go back."""
    guide = (REPO_ROOT / "docs/sync-flights-from-github.md").read_text(encoding="utf-8")
    yaml_block, = re.findall(r"^```yaml\n(.*?)^```", guide, flags=re.DOTALL | re.MULTILINE)
    json_block, = re.findall(r"^```json\n(.*?)^```", guide, flags=re.DOTALL | re.MULTILINE)
    fake = md_cli.fake
    fake.seed(current_user="builder")
    prod = ("--root", str(starter), "--target", "prod")
    md_cli.ok("deploy", *prod)
    flight_id = fake.ids("flights")["wikipedia-pageviews"]

    ingest = starter / "flights/wikipedia-pageviews-ingest"
    (ingest / "src/flight.py").rename(ingest / "src/main.py")
    (ingest / "src/flight.metadata.json").write_text(json_block, encoding="utf-8")
    override = yaml.safe_load(yaml_block)["resources"]["flights"]["pageviews_loader"]
    override["targets"]["prod"]["id"] = flight_id

    def hand_over(manifest: dict[str, Any]) -> None:
        flight = manifest["resources"]["flights"]["pageviews_loader"]
        flight["targets"].update(override["targets"])
        flight.update(source=override["source"], grants={"organization": True})

    edit_yaml(ingest / "blueprint.yml", hand_over)
    flight = next(bp for bp in Project(starter).render_all("prod") if bp.flights).flights["pageviews_loader"]
    metadata = json.loads(json_block)
    assert (metadata["name"], metadata["schedule_cron"], metadata["config"], metadata["secret_names"]) == (
        flight["name"], flight["scheduleCron"], flight["config"], flight["secrets"],
    )

    # The live Flight is linked. Production deploys everything else and never touches it.
    flights = fake.state()["flights"]
    flights[flight_id]["github_link"] = ["in_sync", "acme/analytics", "refs/heads/main", "src"]
    fake.seed(flights=flights, flight_grantees={flight_id: [["fake org", "organization"]]})
    fake.clear_log()
    live = fake.state()["flights"][flight_id]
    dive, = (starter / "dives/wikipedia-pageviews").rglob("dive.tsx")
    dive.write_text(dive.read_text(encoding="utf-8") + "// edited\n", encoding="utf-8")
    md_cli.ok("deploy", *prod)
    assert fake.state()["flights"][flight_id] == live
    assert fake.mutations() and not [query for query in fake.mutations() if "FLIGHT" in query]
    key = ("wikipedia-pageviews-ingest", "flight", "pageviews_loader")
    assert records(md_cli.ok("plan", *prod, "--json"))[key]["action"] == "validated_only"
    assert records(md_cli.ok("verify", *prod, "--json"))[key]["action"] == "verified"
    fake.seed(flight_grantees={})
    assert "pageviews_loader" in md_cli.fails("verify", *prod).stderr

    # A pull request still deploys and removes its own Flight.
    branch = ("--root", str(starter), "--branch", "feature/a")
    md_cli.ok("deploy", *branch, "--target", "preview")
    assert set(fake.ids("flights")) == {"wikipedia-pageviews", "wikipedia-pageviews:feature/a (Preview)"}
    md_cli.ok("cleanup", *branch)
    assert fake.ids("flights") == {"wikipedia-pageviews": flight_id}

    # The first production deployment without a share says to run the Flight.
    assert "is configured with runOnDeploy" in md_cli.fails("plan", *prod, env={"MOCK_SHARE_MISSING": "true"}).stderr

    # Going back needs the unlink first, then updates the same Flight.
    edit_yaml(ingest / "blueprint.yml", lambda manifest: (
        manifest["resources"]["flights"]["pageviews_loader"]["targets"]["prod"].pop("deploy")
    ))
    assert "linked to GitHub folder" in md_cli.fails("deploy", *prod).stderr
    flights = fake.state()["flights"]
    del flights[flight_id]["github_link"]
    fake.seed(flights=flights)
    md_cli.ok("deploy", *prod)
    assert fake.ids("flights") == {"wikipedia-pageviews": flight_id}


@pytest.mark.parametrize("kind", ["table", "column"])
def test_extension_without_github_link_still_deploys(starter: Path, md_cli: Cli, kind: str) -> None:
    fake = md_cli.fake
    fake.seed(flights={ID: {"name": "wikipedia-pageviews"}},
              failures={"github_link": f'Binder Error: Referenced {kind} "github_link" not found!'})
    args = ("--root", str(starter), "--blueprints", "wikipedia-pageviews-ingest")
    md_cli.ok("plan", *args)
    fake.seed(failures={"github_link": "IO Error: connection lost"})
    assert "connection lost" in md_cli.fails("plan", *args).stderr


def test_missing_link_column_matches_the_real_duckdb_error() -> None:
    with duckdb.connect() as con:
        con.execute("CREATE MACRO old_flight() AS TABLE SELECT 1 AS flight_id")
        with pytest.raises(duckdb.Error) as error:
            con.execute("SELECT github_link.state FROM old_flight()")
    assert GITHUB_LINK_UNAVAILABLE.search(str(error.value))


@pytest.mark.parametrize("state,expected", [("in_sync", "pushes there update it"), ("paused", "Resuming it replaces")])
def test_export_reports_a_github_link(state: str, expected: str) -> None:
    item = import_snapshot()[0]
    item["metadata"]["github_link"] = None
    assert "githubLink" not in convert(item, "prod")[2]
    link = {"repo_full_name": "acme/repo", "ref": "refs/heads/main", "path": "", "include_config": False,
            "include_schedule": True, "state": state, "last_synced_sha": SHA}
    item["metadata"]["github_link"] = {**link, "error": None}
    _, files, report = convert(item, "prod")
    assert report["githubLink"] == json.loads(files["import.json"])["githubLink"] == link
    assert any(expected in warning for warning in report["warnings"])
    assert yaml.safe_load(files["blueprint.yml"])["resources"]["flights"]["imported"]["deploy"] is False


def test_flight_usage_scopes_to_target_and_selection(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    args = ("--root", str(starter), "--blueprints", "wikipedia-pageviews-ingest")
    fake.seed(flights={ID: {"name": "wikipedia-pageviews"}, OTHER: {"name": "wikipedia-pageviews:test (Preview)"}},
              usage=[[ID, "run-1", "start", "end", "F4", "scheduled", "0.5"],
                     [OTHER, "run-2", "start", "end", "F16", "manual", 0.125]])
    assert "between 1 and 365" in md_cli.fails("flight-usage", *args, "--days", "0").stderr
    assert not fake.queries()
    assert md_cli.ok("flight-usage", *args, "--days", "3", "--json").json() == [{
        "blueprint": "wikipedia-pageviews-ingest", "key": "pageviews_loader", "flight_id": ID,
        "run_id": "run-1", "start_time": "start", "end_time": "end",
        "flight_size": "F4", "trigger_type": "scheduled", "flight_hours": 0.5,
    }]
    assert "INTERVAL '72 hours'" in fake.queries()[-1] and OTHER not in fake.queries()[-1]
    result = md_cli.ok("flight-usage", *args, "--branch", "test")
    assert "run-2" in result.stdout and "run-1" not in result.stdout
    fake.clear_log()
    assert md_cli.ok("flight-usage", "--root", str(starter), "--blueprints", "wikipedia-pageviews",
                     "--branch", "test", "--json").json() == []
    assert not fake.queries()
    fake.seed(failures={"flight_usage": "Missing permission"})
    assert "query history" in md_cli.fails("flight-usage", *args).stderr
    fake.seed(flights={})
    assert "expected one live Flight" in md_cli.fails("flight-usage", *args).stderr
    assert not fake.mutations()


def test_usage_sql_reads_only_matching_recent_runs(starter: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deployer = Deployer(Project(starter))
    monkeypatch.setattr(deployer, "_prepare_live_command", lambda *args: None)
    monkeypatch.setattr(deployer, "_list_flight_ids", lambda name: [ID])
    with duckdb.connect() as con:
        con.execute("CREATE SCHEMA md_information_schema")
        con.execute("""
            CREATE TABLE md_information_schema.flight_usage AS
            SELECT flight_id, uuid() AS run_id, now() - age_days * INTERVAL '1 day' AS start_time,
                   now() AS end_time, 'F4' AS flight_size, 'scheduled' AS trigger_type, 0.25 AS flight_hours
            FROM (VALUES (?::UUID, 1), (?::UUID, 8), (?::UUID, 2)) t(flight_id, age_days)
        """, [ID, ID, OTHER])
        monkeypatch.setattr(deployer, "_query_rows", lambda query: con.execute(query).fetchall())
        row, = deployer.flight_usage(target="prod", branch=None, names=None, days=7)
        assert row["flight_id"] == ID and row["flight_hours"] == 0.25


def test_cleanup_only_deletes_the_same_github_folder(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    package(starter)
    args = ("--root", str(starter), *ROOT, "--branch", "topic")
    flight = {"name": "daily-topic", "owner": "builder", "origin": ["other/etl", "flights/daily", SHA]}
    fake.seed(current_user="builder", flights={ID: flight})
    assert "different source" in md_cli.fails("cleanup", *args).stderr
    fake.seed(flights={ID: flight, OTHER: flight})
    assert "ambiguous" in md_cli.fails("cleanup", *args).stderr
    flight.update(origin=["acme/etl", "flights/daily", "b" * 40])
    fake.seed(current_user="other", flights={ID: flight})
    assert "identity and owner" in md_cli.fails("cleanup", *args).stderr
    assert not fake.mutations()
    fake.seed(current_user="builder")
    md_cli.ok("cleanup", *args)
    assert fake.ids("flights") == {}
