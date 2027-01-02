"""End-to-end plan, deploy, and verify runs against the fake MotherDuck account."""
from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from e2e_support import FAKE_MOTHERDUCK, FIXTURES, Cli, FakeMotherDuck, edit_yaml, records, write_yaml

BRANCH = "feature/e2e"
PREVIEW_FLIGHT = "wikipedia-pageviews:feature/e2e (Preview)"
PREVIEW_DIVE = "Wikipedia Pageviews:feature/e2e (Preview)"
INGEST = "flights/wikipedia-pageviews-ingest/blueprint.yml"
DASHBOARD = "dives/wikipedia-pageviews/blueprint.yml"


def preview(root: Path, *args: str) -> tuple[str, ...]:
    return ("--root", str(root), "--target", "preview", "--branch", BRANCH, *args)


def flight_target(root: Path, target: str, **values: object) -> None:
    def change(data: dict[str, Any]) -> None:
        data["resources"]["flights"]["pageviews_loader"]["targets"].setdefault(target, {}).update(values)

    edit_yaml(root / INGEST, change)


def write_guide(root: Path, name: str, guide: dict[str, object], content: str = "# Runbook\n") -> Path:
    package = root / "guides" / name
    write_yaml(package / "blueprint.yml", {
        "schemaVersion": 1, "name": name, "title": name.title(),
        "resources": {"guides": {"guide": {"source": "guide.md", **guide}}},
    })
    (package / "guide.md").write_text(content, encoding="utf-8")
    return package


def test_plan_reads_the_account_and_never_writes(starter: Path, md_cli: Cli) -> None:
    text = md_cli.ok("plan", *preview(starter, "--blueprints", "wikipedia-pageviews")).stdout
    assert text.splitlines()[:3] == [
        "#### Deployment Plan",
        "",
        "**Selected:** `wikipedia-pageviews` · **Added by the dependency graph:** `wikipedia-pageviews-ingest`",
    ]
    assert f"| {PREVIEW_FLIGHT} | create |" in text
    assert f"| {PREVIEW_DIVE} | create | no |  | draft |" in text

    plan = records(md_cli.ok("plan", *preview(starter, "--json")))
    assert all(
        set(row) == {"blueprint", "type", "key", "name", "action", "exists", "id", "notes", "current_status",
                     "desired_status"}
        for row in plan.values()
    )
    assert {key: row["action"] for key, row in plan.items()} == {
        ("wikipedia-pageviews-ingest", "flight", "pageviews_loader"): "create",
        ("wikipedia-pageviews-ingest", "share", "pageviews"): "present",
        ("wikipedia-pageviews", "input", "pageviews"): "present",
        ("wikipedia-pageviews", "dive", "pageviews"): "create",
    }
    assert "Selected" not in md_cli.ok("plan", *preview(starter)).stdout
    assert md_cli.fake.queries() and md_cli.fake.mutations() == []


def test_preview_deploy_creates_once_then_updates_the_same_resources(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    first = md_cli.ok("deploy", *preview(starter, "--blueprints", "wikipedia-pageviews"))
    assert first.stdout.startswith(
        "**Selected:** `wikipedia-pageviews` · **Added by the dependency graph:** `wikipedia-pageviews-ingest`\n"
    )
    assert "#### Wikipedia Pageviews" in first.stdout
    assert re.search(r"<summary>Verified \d+ resources across 2 blueprints</summary>", first.stdout)
    assert first.stdout.rstrip().endswith("</details>")
    flight_id = fake.ids("flights")[PREVIEW_FLIGHT]
    dive_id = fake.ids("dives")[PREVIEW_DIVE]
    assert fake.state()["dives"][dive_id]["status"] == "draft"
    run = next(query for query in fake.queries() if "MD_RUN_FLIGHT" in query)
    assert 'MD_RUN_FLIGHT("config" => map(' in run and f"\"flight_id\" => '{flight_id}'::UUID" in run
    # A new preview Dive is created as a draft, and unsized Flights skip the DuckDB version check.
    assert not any("MD_UPDATE_DIVE_STATUS" in query or "pragma_version" in query for query in fake.queries())

    plans = [records(md_cli.ok("plan", *preview(starter, "--json"))) for _ in range(2)]
    assert plans[0] == plans[1]
    flight = plans[0][("wikipedia-pageviews-ingest", "flight", "pageviews_loader")]
    dive = plans[0][("wikipedia-pageviews", "dive", "pageviews")]
    assert (flight["action"], flight["id"], dive["action"], dive["id"]) == ("update", flight_id, "update", dive_id)
    assert not any("bind it with `id`" in row["notes"] for row in plans[0].values())

    fake.clear_log()
    second = md_cli.ok("deploy", *preview(starter, "--blueprints", "wikipedia-pageviews"))
    assert fake.ids("flights") == {PREVIEW_FLIGHT: flight_id}
    assert fake.ids("dives") == {PREVIEW_DIVE: dive_id}
    assert not any("MD_CREATE_" in query for query in fake.queries())
    # The preview Flight was created unscheduled, so clearing its schedule fails and is retried without it.
    updates = [query for query in fake.queries() if "MD_UPDATE_FLIGHT" in query]
    assert len(updates) == 2
    assert "\"schedule_cron\" => ''" in updates[0] and "schedule_cron" not in updates[1]
    assert f"Updating existing flight '{PREVIEW_FLIGHT}' ({flight_id})" in second.stderr
    assert any("MD_LIST_FLIGHT_RUNS" in query for query in fake.queries())

    flight_target(starter, "preview", waitForRun=False)
    fake.clear_log()
    md_cli.ok("deploy", *preview(starter))
    assert any("MD_RUN_FLIGHT" in query for query in fake.queries())
    assert not any("MD_LIST_FLIGHT_RUNS" in query for query in fake.queries())


def test_production_deploy_applies_declared_status_and_verify_is_read_only(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    output = md_cli.ok("deploy", "--root", str(starter)).stdout
    assert output.startswith("#### Deployment Verification\n")
    flight_id = fake.ids("flights")["wikipedia-pageviews"]
    dive_id = fake.ids("dives")["Wikipedia Pageviews"]
    assert fake.state()["flights"][flight_id]["schedule"] == "17 6 * * *"
    assert fake.state()["dives"][dive_id]["status"] == "ready"
    assert any("MD_UPDATE_DIVE_STATUS" in query and "'ready'" in query for query in fake.queries())
    assert not any("access_token_name" in query for query in fake.queries())

    plan = records(md_cli.ok("plan", "--root", str(starter), "--json"))
    for key in (("wikipedia-pageviews-ingest", "flight", "pageviews_loader"), ("wikipedia-pageviews", "dive", "pageviews")):
        assert "by name; bind it with `id`" in plan[key]["notes"]

    fake.clear_log()
    verified = md_cli.ok("verify", "--root", str(starter))
    assert verified.stdout.startswith("#### Live Verification\n")
    assert {row["action"] for row in md_cli.ok("verify", "--root", str(starter), "--json").json()} == {"verified"}
    assert fake.queries() and fake.mutations() == []


def test_postcheck_failure_fails_the_deploy_and_opt_out_skips_only_the_postcheck(
    starter: Path, md_cli: Cli,
) -> None:
    fake = md_cli.fake
    # The account accepts the status change but never applies it.
    fake.seed(ignore_dive_status=True)
    failed = md_cli.fails("deploy", "--root", str(starter))
    assert "Deployment applied, but verification failed" in failed.stderr
    assert "wikipedia-pageviews.pageviews status is draft, expected ready" in failed.stderr
    assert "No rollback was attempted" in failed.stderr
    assert any("MD_CREATE_DIVE" in query for query in fake.mutations())

    fake.clear_log()
    assert "status is draft, expected ready" in md_cli.fails("verify", "--root", str(starter)).stderr
    assert fake.mutations() == []

    skipped = md_cli.ok("deploy", "--root", str(starter), "--skip-verification")
    assert "Deployment Verification" not in skipped.stdout


def _duplicate_flights(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    return ["--target", "preview", "--branch", "feature/mock-test"], {"MOCK_DUPLICATE_FLIGHTS": "true"}, [
        "duplicate Flight name; expected 0 or 1",
    ]


def _missing_admin(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    write_guide(root, "handbook", {"title": "Handbook", "deploy": True, "access": "organization"})
    write_yaml(root / "roles/analysts/blueprint.yml", {
        "schemaVersion": 1, "name": "analysts", "title": "Analysts",
        "resources": {"roles": {"team": {"name": "analysts", "deploy": True}}},
    })
    fake.seed(user_roles=["builder"])
    return [], {}, [
        "requires the admin role (analysts manages roles)",
        "the deployment identity has: builder",
    ]


def _old_duckdb(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    flight_target(root, "prod", instanceType="F16")
    fake.seed(duckdb_version="v1.5.5")
    return [], {}, ["needs DuckDB 1.5.6 or newer, but the duckdb SQL backend runs v1.5.5"]


def _missing_upstream_output(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    return ["--blueprints", "wikipedia-pageviews"], {"MOCK_SHARE_MISSING": "true"}, [
        "deploy producer 'wikipedia-pageviews-ingest' to the same target first",
    ]


def _missing_roles(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    write_yaml(root / "roles/finance-team/blueprint.yml", {
        "schemaVersion": 1, "name": "finance-team", "title": "Finance Team",
        "resources": {"roles": {"team": {"name": "finance-team", "includedRoles": ["missing-parent"], "deploy": True}}},
    })

    def grant(data: dict[str, Any]) -> None:
        data["resources"]["shares"]["pageviews"]["grants"] = {"roles": ["missing-grantee"]}

    edit_yaml(root / INGEST, grant)
    return [], {}, [
        "included role(s) do not exist and are not selected for deployment: missing-parent",
        "grant role(s) do not exist and are not selected for deployment: missing-grantee",
        # MotherDuck refuses hyphens in new role names; plan says so before any write.
        "MotherDuck cannot create role 'finance-team'",
        "rename it, for example to 'finance_team'",
    ]


def _expired_access_token(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    flight_target(root, "prod", accessTokenName="flights")
    fake.seed(access_tokens=[["flights", "expired", "2026-10-01 00:00:00+00"], ["ci", "never", None]])
    return [], {}, ["access token 'flights' expired at 2026-10-01 00:00:00+00"]


def _unknown_access_token(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    flight_target(root, "prod", accessTokenName="flihgts")
    fake.seed(access_tokens=[["flights", "never", None]])
    return [], {}, ["accessTokenName 'flihgts' is not an access token of the deployment identity"]


def _dynamic_dive_mounts(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    source = root / "dives/wikipedia-pageviews/src/dive.tsx"
    text = source.read_text(encoding="utf-8")
    export = next(line for line in text.splitlines() if line.startswith("export const REQUIRED_DATABASES"))
    source.write_text(text.replace(export, "export const REQUIRED_DATABASES = [\n  { alias: ALIAS },\n];"), encoding="utf-8")
    return [], {}, ["REQUIRED_DATABASES must be a static array"]


def _branch_without_slug(root: Path, fake: FakeMotherDuck) -> tuple[list[str], dict[str, str], list[str]]:
    def fixed_preview_share(data: dict[str, Any]) -> None:
        data["resources"]["shares"]["pageviews"]["targets"]["preview"].update(
            name="wikipedia_pageviews_feature_mock_test", database="wikipedia_pageviews_feature_mock_test",
        )

    edit_yaml(root / INGEST, fixed_preview_share)
    return ["--target", "preview", "--branch", "feature/actual"], {}, ["must include branch slug feature_actual"]


@pytest.mark.parametrize("setup", [
    _duplicate_flights, _missing_admin, _old_duckdb, _missing_upstream_output, _missing_roles, _dynamic_dive_mounts,
    _branch_without_slug, _expired_access_token, _unknown_access_token,
])
@pytest.mark.parametrize("verify", ["--verify", "--skip-verification"])
def test_preflight_failures_block_every_write_even_without_the_postcheck(
    starter: Path, md_cli: Cli,
    setup: Callable[[Path, FakeMotherDuck], tuple[list[str], dict[str, str], list[str]]], verify: str,
) -> None:
    args, env, messages = setup(starter, md_cli.fake)
    result = md_cli.fails("deploy", "--root", str(starter), *args, verify, env=env)
    for message in messages:
        assert message in result.stderr
    assert md_cli.fake.mutations() == []
    assert md_cli.fake.state().get("flights", {}) == {}


def test_access_token_that_expires_soon_warns_once_and_deploys(starter: Path, md_cli: Cli) -> None:
    flight_target(starter, "prod", accessTokenName="flights")
    md_cli.fake.seed(access_tokens=[["flights", "soon", "2026-10-20 00:00:00+00"]])
    result = md_cli.ok("deploy", "--root", str(starter))
    assert result.stderr.count("access token 'flights' used by Flight wikipedia-pageviews-ingest.pageviews_loader") == 1
    assert any('"access_token_name" => \'flights\'' in query for query in md_cli.fake.queries())

    # verify is read-only: a token that has since expired does not fail it, while plan stops.
    md_cli.fake.seed(access_tokens=[["flights", "expired", "2026-10-20 00:00:00+00"]])
    md_cli.ok("verify", "--root", str(starter))
    assert "expired at 2026-10-20" in md_cli.fails("plan", "--root", str(starter)).stderr


def test_missing_producer_output_is_pending_only_while_a_selected_flight_will_produce_it(
    tmp_path: Path, starter: Path, md_cli: Cli,
) -> None:
    missing = {"MOCK_SHARE_MISSING": "true"}
    plan = records(md_cli.ok("plan", *preview(starter, "--json", "--blueprints", "wikipedia-pageviews"), env=missing))
    assert plan[("wikipedia-pageviews-ingest", "share", "pageviews")]["action"] == "pending"
    assert plan[("wikipedia-pageviews", "input", "pageviews")]["action"] == "pending"

    flight_target(starter, "preview", runOnDeploy=False)
    plan = records(md_cli.fails("plan", *preview(starter, "--json", "--blueprints", "wikipedia-pageviews"), env=missing))
    for key in (("wikipedia-pageviews-ingest", "share", "pageviews"), ("wikipedia-pageviews", "input", "pageviews")):
        assert plan[key]["action"] == "error" and "runOnDeploy" in plan[key]["notes"]

    summary = tmp_path / "summary.md"
    consumer_only = md_cli.fails(
        "plan", "--root", str(starter), "--blueprints", "wikipedia-pageviews", GITHUB_STEP_SUMMARY=str(summary), env=missing,
    )
    assert "required production output wikipedia-pageviews-ingest.pageviews is not available" in consumer_only.stdout
    assert "deploy producer &#x27;wikipedia-pageviews-ingest&#x27; to the same target first" in summary.read_text()


def test_live_commands_require_the_selected_targets_token(tmp_path: Path, starter: Path, md_cli: Cli) -> None:
    summary = tmp_path / "summary.md"
    missing = md_cli.fails("plan", *preview(starter), token=False, GITHUB_STEP_SUMMARY=str(summary))
    assert "MOTHERDUCK_TOKEN is required to plan target preview" in missing.stderr
    assert "motherduck-production" in summary.read_text() and "Next:" in summary.read_text()
    assert "service-account read/write token" in summary.read_text()
    assert "MOTHERDUCK_TOKEN is required to deploy target prod" in md_cli.fails(
        "deploy", "--root", str(starter), token=False,
    ).stderr
    assert md_cli.fake.queries() == []

    # The simple fixture's preview target reads its token from TARGET_MD_TOKEN.
    simple = ("--root", str(FIXTURES / "simple"), "--target", "preview", "--branch", "feature/token")
    assert "TARGET_MD_TOKEN is required to plan target preview" in md_cli.fails("plan", *simple).stderr
    assert "| Simple Dive:feature/token (Preview) | create |" in md_cli.ok(
        "plan", *simple, token=False, TARGET_MD_TOKEN="target-token",
    ).stdout


def test_native_cli_backend_receives_the_target_token(md_cli: Cli) -> None:
    simple = ("--root", str(FIXTURES / "simple"), "--target", "preview", "--branch", "feature/token")
    path = f"{FAKE_MOTHERDUCK}{os.pathsep}{os.environ['PATH']}"
    result = md_cli.ok(
        "plan", *simple, token=False, TARGET_MD_TOKEN="target-token", MD_BLUEPRINTS_SQL_BACKEND="motherduck", PATH=path,
    )
    assert "| Simple Dive:feature/token (Preview) | create |" in result.stdout
    missing_cli = md_cli.fails("plan", *simple, token=False, TARGET_MD_TOKEN="target-token", MD_BLUEPRINTS_SQL_BACKEND="motherduck",
                               PATH="/usr/bin:/bin")
    assert "make install-deploy" in missing_cli.stderr


def test_dive_status_is_managed_only_when_declared(tmp_path: Path, md_cli: Cli) -> None:
    root = tmp_path / "simple"
    shutil.copytree(FIXTURES / "simple", root)
    fake = md_cli.fake
    assert "| Simple Dive | create | no |  | draft (default) |" in md_cli.ok("plan", "--root", str(root)).stdout

    fake.seed(dives={
        "00000000-0000-0000-0000-000000000501": {"title": "Simple Dive", "status": "endorsed"},
        "00000000-0000-0000-0000-000000000502": {"title": "Simple Dive:feature/status (Preview)", "status": "ready"},
    })
    preview_plan = md_cli.ok(
        "plan", "--root", str(root), "--target", "preview", "--branch", "feature/status", token=False,
        TARGET_MD_TOKEN="target-token",
    )
    assert "| ready -> draft |" in preview_plan.stdout

    md_cli.ok("deploy", "--root", str(root), "--blueprints", "simple-dive")
    assert any("MD_UPDATE_DIVE_CONTENT" in query for query in fake.queries())
    assert not any("MD_UPDATE_DIVE_STATUS" in query for query in fake.queries())
    assert fake.state()["dives"]["00000000-0000-0000-0000-000000000501"]["status"] == "endorsed"

    def endorse(data: dict[str, Any]) -> None:
        data["resources"]["dives"]["example"]["status"] = "endorsed"
        data["resources"]["dives"]["example"]["title"] = "Simple Dive v2"

    edit_yaml(root / "blueprints/simple-dive/blueprint.yml", endorse)
    plan = records(md_cli.ok("plan", "--root", str(root), "--json"))
    assert plan[("simple-dive", "dive", "example")]["notes"].startswith("endorsing requires an organization admin")
    md_cli.ok("deploy", "--root", str(root))
    created = fake.ids("dives")["Simple Dive v2"]
    assert fake.state()["dives"][created]["status"] == "endorsed"


def test_unchanged_dive_appends_no_version(tmp_path: Path, md_cli: Cli) -> None:
    root = tmp_path / "simple"
    shutil.copytree(FIXTURES / "simple", root)
    fake = md_cli.fake
    manifest = root / "blueprints/simple-dive/blueprint.yml"
    source = root / "blueprints/simple-dive/src/dive.tsx"

    def deploy() -> str:
        fake.clear_log()
        return md_cli.ok("deploy", "--root", str(root)).stderr

    def dive() -> dict[str, Any]:
        live: dict[str, Any] = next(iter(fake.state()["dives"].values()))
        return live

    def edit(**values: object) -> None:
        edit_yaml(manifest, lambda data: data["resources"]["dives"]["example"].update(values))

    deploy()
    assert "no new version" in deploy()
    assert fake.mutations() == [] and dive()["versions"] == 1

    # A new description and status reach MotherDuck without a version.
    edit(description="Weekly numbers", status="ready")
    deploy()
    assert (dive()["versions"], dive()["description"], dive()["status"]) == (1, "Weekly numbers", "ready")

    source.write_text(source.read_text(encoding="utf-8") + "// edited\n", encoding="utf-8")
    deploy()
    assert dive()["versions"] == 2 and dive()["content"].endswith("// edited\n")

    edit(requiredResources=[{"url": "md:_share/simple/00000000-0000-0000-0000-000000000009", "alias": "simple"}])
    deploy()
    assert dive()["versions"] == 3 and dive()["required_resources"][0]["url"].endswith("9")

    # Only the recorded mounts differ, for example after an edit outside Blueprints.
    live_id = fake.ids("dives")["Simple Dive"]
    fake.seed(dives={live_id: {**dive(), "required_resources": []}})
    deploy()
    assert dive()["versions"] == 4 and dive()["required_resources"]

    # A Dive that cannot be read is written as before.
    fake.seed(failures={"MD_GET_DIVE_VERSION(": "temporary failure"})
    deploy()
    assert dive()["versions"] == 5


def test_flight_runtime_and_instance_size_reach_motherduck(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    fake.seed(duckdb_version="v1.6.0")
    flight_target(starter, "prod", maxRuntimeSec=900, instanceType="F32")
    md_cli.ok("deploy", "--root", str(starter))
    create = next(query for query in fake.queries() if "MD_CREATE_FLIGHT" in query)
    assert '"max_runtime_sec" => 900::UINTEGER' in create and "\"instance_type\" => 'F32'" in create
    assert any("pragma_version()" in query for query in fake.queries())

    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    update = next(query for query in fake.queries() if "MD_UPDATE_FLIGHT" in query)
    assert '"max_runtime_sec" => 900::UINTEGER' in update and "\"instance_type\" => 'F32'" in update

    # A disabled Flight is never sized, so an older runtime does not block the rest of the deploy.
    fake.seed(duckdb_version="v1.5.4")
    fake.clear_log()
    flight_target(starter, "prod", deploy=False)
    md_cli.ok("deploy", "--root", str(starter))
    assert not any("pragma_version()" in query or "MD_UPDATE_FLIGHT" in query for query in fake.queries())


@pytest.mark.parametrize("owned", [True, False])
def test_a_same_named_flight_of_another_owner_is_never_a_match(starter: Path, md_cli: Cli, owned: bool) -> None:
    # An admin deployment identity lists every Flight in the organization.
    fake = md_cli.fake
    other = "00000000-0000-0000-0000-000000000801"
    own = "00000000-0000-0000-0000-000000000802"
    flights = {other: {"name": "wikipedia-pageviews", "owner": "someone@example.test", "schedule": ""}}
    if owned:
        flights[own] = {"name": "wikipedia-pageviews", "owner": "ci@example.test", "schedule": ""}
    fake.seed(flights=flights)

    result = md_cli.run("deploy", "--root", str(starter))
    changed = [query for query in fake.queries() if "MD_UPDATE_FLIGHT" in query or "MD_CREATE_" in query]
    if owned:
        assert result.returncode == 0, result
        assert any(own in query for query in changed) and not any(other in query for query in changed)
    else:
        assert result.returncode != 0 and "belongs to another owner" in result.stderr + result.stdout
        assert changed == []


def test_an_uppercase_id_binds_the_same_flight(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    flight_id = "00000000-0000-0000-0000-000000000abc"
    fake.seed(flights={flight_id: {"name": "old name", "owner": "ci@example.test", "schedule": ""}})
    flight_target(starter, "prod", id=flight_id.upper())
    md_cli.ok("deploy", "--root", str(starter))
    assert fake.state()["flights"][flight_id]["name"] == "wikipedia-pageviews"


def test_a_name_shared_with_a_bound_flight_is_rejected(starter: Path, md_cli: Cli) -> None:
    flight_target(starter, "prod", id="00000000-0000-0000-0000-000000000abc")
    source = starter / "flights/wikipedia-pageviews-ingest"
    shutil.copytree(source, starter / "flights/copy")

    def rename(data: dict[str, Any]) -> None:
        data["name"] = "copy"
        data["resources"].pop("shares", None)
        data.pop("outputs", None)
        data["resources"]["flights"]["pageviews_loader"]["config"] = {}
        data["resources"]["flights"]["pageviews_loader"]["targets"].pop("prod")
        data["resources"]["flights"]["pageviews_loader"]["targets"]["preview"]["name"] = "copy:${target.branch}"

    edit_yaml(starter / "flights/copy/blueprint.yml", rename)
    result = md_cli.run("validate", "--root", str(starter))
    assert result.returncode != 0 and "#name-shared-with-bound-resource" in result.stderr


def test_roles_and_share_grants_reconcile_with_authoritative_revocations(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    write_yaml(starter / "roles/finance-team/blueprint.yml", {
        "schemaVersion": 1, "name": "finance-team", "title": "Finance Team",
        "resources": {"roles": {"team": {
            "name": "finance_team", "includedRoles": ["explorer"], "members": ["new@example.com"],
            "mode": "authoritative", "deploy": True,
        }}},
    })
    write_yaml(starter / "roles/senior-analysts/blueprint.yml", {
        "schemaVersion": 1, "name": "senior-analysts", "title": "Senior Analysts",
        "resources": {"roles": {"team": {
            "name": "senior_analysts", "includedRoles": ["finance_team"], "mode": "authoritative", "deploy": True,
        }}},
    })

    def manage_share(data: dict[str, Any]) -> None:
        data["resources"]["shares"]["pageviews"].update(
            includePattern=["reporting.*"], grants={"roles": ["finance_team"], "mode": "authoritative"},
        )

    edit_yaml(starter / INGEST, manage_share)
    fake.seed(
        current_user='ci "bot"',
        roles={"explorer": {}, "legacy": {}, "finance_team": {"included": ["legacy"], "users": ["old@example.com"]}},
        share_grantees={"wikipedia_pageviews": [["terraform-role", "role"], ["ops@example.com", "user"]]},
    )

    plan_result = md_cli.ok("plan", "--root", str(starter), "--json")
    plan = records(plan_result)
    # Member names are checked against GET /v1/users; when that cannot be read, planning continues.
    assert "could not list organization users" in plan_result.stderr
    assert 'SHOW ROLES TO USER "ci ""bot"""' in fake.queries()
    role = plan[("finance-team", "role", "team")]
    assert role["action"] == "update" and "will revoke: role legacy, user old@example.com" in role["notes"]
    assert "nothing to revoke today (new role)" in plan[("senior-analysts", "role", "team")]["notes"]
    share = plan[("wikipedia-pageviews-ingest", "share", "pageviews")]
    assert share["action"] == "update"
    assert "include pattern changes from unfiltered to [reporting.*]" in share["notes"]
    assert "will grant: role finance_team" in share["notes"]
    assert "including grants created outside Blueprints (for example by Terraform" in share["notes"]
    assert "will revoke: role terraform-role, user ops@example.com" in share["notes"]

    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    queries = fake.queries()
    expected = [
        'CREATE ROLE IF NOT EXISTS "finance_team";',
        'GRANT ROLE "explorer" TO ROLE "finance_team";',
        'GRANT ROLE "finance_team" TO USER "new@example.com";',
        'REVOKE ROLE "legacy" FROM ROLE "finance_team";',
        'REVOKE ROLE "finance_team" FROM USER "old@example.com";',
        'CREATE ROLE IF NOT EXISTS "senior_analysts";',
        'GRANT ROLE "finance_team" TO ROLE "senior_analysts";',
    ]
    assert [query for query in queries if query in expected] == expected
    assert queries.index(expected[-1]) < next(i for i, query in enumerate(queries) if "MD_CREATE_FLIGHT" in query)
    for statement in (
        "ALTER SHARE \"wikipedia_pageviews\" SET INCLUDE_PATTERN 'reporting.*';",
        'GRANT READ ON SHARE "wikipedia_pageviews" TO ROLE "finance_team";',
        'REVOKE READ ON SHARE "wikipedia_pageviews" FROM ROLE "terraform-role";',
        'REVOKE READ ON SHARE "wikipedia_pageviews" FROM USER "ops@example.com";',
    ):
        assert statement in queries
    assert fake.state()["share_grantees"]["wikipedia_pageviews"] == [["finance_team", "role"]]

    # A share that already matches plans as present and is not altered again.
    share = records(md_cli.ok("plan", "--root", str(starter), "--json"))[("wikipedia-pageviews-ingest", "share", "pageviews")]
    assert share["action"] == "present" and "include pattern and grants already match" in share["notes"]
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    assert not any(query.startswith("ALTER SHARE") or "ON SHARE" in query for query in fake.queries())

    def reset_filter(data: dict[str, Any]) -> None:
        data["resources"]["shares"]["pageviews"]["includePattern"] = None

    edit_yaml(starter / INGEST, reset_filter)
    fake.seed(failures={"SHOW ROLES TO ROLE": "permission denied"})
    note = records(md_cli.ok("plan", "--root", str(starter), "--json"))[("finance-team", "role", "team")]["notes"]
    assert "current grants could not be read at plan time" in note
    fake.seed(failures={})
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    assert 'ALTER SHARE "wikipedia_pageviews" RESET INCLUDE_PATTERN;' in fake.queries()


def test_flight_chart_is_sent_only_when_declared(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    md_cli.ok("deploy", "--root", str(starter))
    create = next(query for query in fake.queries() if "MD_CREATE_FLIGHT" in query)
    assert '"metadata" =>' not in create and "SET VARIABLE flight_chart" not in create

    chart = starter / "flights/wikipedia-pageviews-ingest/src/chart.mmd"
    chart.write_text("flowchart TD\n  load[Load pageviews]\n", encoding="utf-8")
    edit_yaml(starter / INGEST, lambda data: data["resources"]["flights"]["pageviews_loader"].update(chart="src/chart.mmd"))
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    update = next(query for query in fake.queries() if "MD_UPDATE_FLIGHT" in query)
    assert f"SET VARIABLE flight_chart = (SELECT content FROM read_text('{chart}'));" in update
    assert "\"metadata\" => MAP {'chart': getvariable('flight_chart')}" in update

    chart.unlink()
    failed = md_cli.fails("validate", "--root", str(starter))
    assert "chart.mmd" in failed.stdout + failed.stderr


def test_flight_run_grants_reconcile_case_insensitively_and_revoke_only_when_authoritative(
    starter: Path, md_cli: Cli,
) -> None:
    fake = md_cli.fake
    flight_key = ("wikipedia-pageviews-ingest", "flight", "pageviews_loader")

    def grant(**grants: object) -> None:
        edit_yaml(starter / INGEST, lambda data: data["resources"]["flights"]["pageviews_loader"].update(grants=grants))

    grant(roles=["analysts"], organization=True)
    fake.seed(roles={"analysts": {}})
    flight = records(md_cli.ok("plan", "--root", str(starter), "--json"))[flight_key]
    assert flight["action"] == "create" and "will grant run to: role analysts, organization" in flight["notes"]

    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    [flight_id] = fake.ids("flights").values()
    queries = fake.queries()
    statement = f"GRANT RUN ON FLIGHT '{flight_id}' TO ROLE \"analysts\", ORGANIZATION;"
    assert statement in queries
    # Grants land before the deploy-time run, so a Dive viewer can use the Flight once it has data.
    runs = [i for i, query in enumerate(queries) if "MD_RUN_FLIGHT" in query]
    assert all(queries.index(statement) < i for i in runs)
    assert sorted(fake.state()["flight_grantees"][flight_id]) == [["analysts", "role"], ["fake org", "organization"]]

    # Names match without regard to case, and additive mode leaves other grantees alone.
    fake.seed(flight_grantees={flight_id: [["Analysts", "role"], ["fake org", "organization"], ["ops", "user"]]})
    flight = records(md_cli.ok("plan", "--root", str(starter), "--json"))[flight_key]
    assert "run grants already match" in flight["notes"]
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    assert not any(" ON FLIGHT " in query for query in fake.mutations())

    grant(roles=["analysts"], mode="authoritative")
    flight = records(md_cli.ok("plan", "--root", str(starter), "--json"))[flight_key]
    assert "will revoke run from: user ops, organization" in flight["notes"]
    assert "including grants created outside Blueprints" in flight["notes"]
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    assert f"REVOKE RUN ON FLIGHT '{flight_id}' FROM USER \"ops\", ORGANIZATION;" in fake.queries()
    assert fake.state()["flight_grantees"][flight_id] == [["Analysts", "role"]]

    # An unknown role stops the plan before any write.
    grant(roles=["analysts", "finance"])
    fake.clear_log()
    failed = md_cli.fails("deploy", "--root", str(starter))
    assert "run grant role(s) do not exist and are not selected for deployment: finance" in failed.stdout + failed.stderr
    assert fake.mutations() == []

    # A grant that cannot be read at plan time is still reconciled at deploy time.
    grant(roles=["analysts"])
    fake.seed(failures={"md_list_flight_grantees": "permission denied"})
    flight = records(md_cli.ok("plan", "--root", str(starter), "--json"))[flight_key]
    assert "current grants could not be read at plan time" in flight["notes"]


def test_dive_read_grants_revoke_existing_organization_grant_only_when_authoritative(
    starter: Path, md_cli: Cli,
) -> None:
    fake = md_cli.fake
    dive_key = ("wikipedia-pageviews", "dive", "pageviews")

    def grant(**grants: object) -> None:
        edit_yaml(starter / DASHBOARD, lambda data: data["resources"]["dives"]["pageviews"].update(grants=grants))

    grant(roles=["analysts"])
    fake.seed(roles={"analysts": {}})
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[dive_key]
    assert dive["action"] == "create" and "will grant read to: role analysts" in dive["notes"]

    md_cli.ok("deploy", "--root", str(starter))
    dive_id = fake.ids("dives")["Wikipedia Pageviews"]
    assert f"GRANT READ ON DIVE '{dive_id}' TO ROLE \"analysts\";" in fake.queries()
    assert fake.state()["dive_grantees"][dive_id] == [["analysts", "role"]]

    # Names match without regard to case, so a second deploy changes nothing.
    fake.seed(dive_grantees={dive_id: [["Analysts", "role"], ["fake org", "organization"], ["ops", "user"]]})
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[dive_key]
    assert "read grants already match" in dive["notes"]
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    assert not any(" ON DIVE " in query for query in fake.mutations())

    grant(roles=["analysts"], mode="authoritative")
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[dive_key]
    assert "will revoke read from: user ops, organization" in dive["notes"]
    assert "including grants created outside Blueprints" in dive["notes"]
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    assert f"REVOKE READ ON DIVE '{dive_id}' FROM USER \"ops\", ORGANIZATION;" in fake.queries()
    assert fake.state()["dive_grantees"][dive_id] == [["Analysts", "role"]]

    # An unknown role stops the plan before any write.
    grant(roles=["analysts", "finance"])
    fake.clear_log()
    failed = md_cli.fails("deploy", "--root", str(starter))
    assert "read grant role(s) do not exist and are not selected for deployment: finance" in failed.stdout + failed.stderr
    assert fake.mutations() == []

    # A grant that cannot be read at plan time is still reconciled at deploy time.
    grant(roles=["analysts"])
    fake.seed(failures={"md_list_dive_grantees": "permission denied"})
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[dive_key]
    assert "current grants could not be read at plan time" in dive["notes"]


def test_new_dive_is_private_until_its_grants_are_applied(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    dive_key = ("wikipedia-pageviews", "dive", "pageviews")

    # The starter grants the organization in production and nobody in preview.
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[dive_key]
    assert dive["action"] == "create" and "will grant read to: organization" in dive["notes"]
    md_cli.ok("deploy", "--root", str(starter))
    dive_id = fake.ids("dives")["Wikipedia Pageviews"]
    assert f"GRANT READ ON DIVE '{dive_id}' TO ORGANIZATION;" in fake.queries()
    assert fake.state()["dive_grantees"][dive_id] == [["fake org", "organization"]]

    preview = records(md_cli.ok("plan", "--root", str(starter), "--target", "preview", "--branch", "feature/x", "--json"))
    assert "will grant" not in preview[dive_key]["notes"]


def test_new_dive_without_grants_is_flagged_and_left_private(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    edit_yaml(starter / DASHBOARD, lambda data: (
        data["resources"]["dives"]["pageviews"].pop("grants"),
        data["resources"]["dives"]["pageviews"]["targets"]["preview"].pop("grants"),
    ))
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[("wikipedia-pageviews", "dive", "pageviews")]
    assert "no grants declared: MotherDuck makes a new Dive readable only by its owner" in dive["notes"]
    assert "unless" not in dive["notes"]

    md_cli.ok("deploy", "--root", str(starter))
    dive_id = fake.ids("dives")["Wikipedia Pageviews"]
    assert not any(" ON DIVE " in query for query in fake.mutations())
    assert fake.state()["dive_grantees"][dive_id] == []

    # An existing Dive keeps whatever grants it has, so the note is only for new Dives.
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[("wikipedia-pageviews", "dive", "pageviews")]
    assert dive["action"] == "update" and "no grants declared" not in dive["notes"]


def test_new_dive_with_authoritative_grants_starts_without_the_organization_grant(
    starter: Path, md_cli: Cli,
) -> None:
    fake = md_cli.fake
    edit_yaml(starter / DASHBOARD, lambda data: data["resources"]["dives"]["pageviews"].update(
        grants={"roles": ["analysts"], "mode": "authoritative"},
    ))
    fake.seed(roles={"analysts": {}})
    dive = records(md_cli.ok("plan", "--root", str(starter), "--json"))[("wikipedia-pageviews", "dive", "pageviews")]
    assert "will grant read to: role analysts" in dive["notes"] and "will revoke" not in dive["notes"]

    md_cli.ok("deploy", "--root", str(starter))
    dive_id = fake.ids("dives")["Wikipedia Pageviews"]
    assert not any("REVOKE READ ON DIVE" in query for query in fake.queries())
    assert fake.state()["dive_grantees"][dive_id] == [["analysts", "role"]]


def test_guides_publish_once_and_append_versions_only_for_changes(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    package = write_guide(starter, "runbook", {
        "title": "Runbook", "topic": "operations", "deploy": True, "access": "organization",
        "description": "Read before paging the on-call engineer.",
    })
    deploy = ("deploy", "--root", str(starter), "--blueprints", "runbook")
    md_cli.ok(*deploy)
    create = next(query for query in fake.queries() if "MD_CREATE_GUIDE" in query)
    assert "\"access\" := 'organization'" in create and "\"topic\" := 'operations'" in create
    guide_id = fake.ids("guides")["Runbook"]
    assert fake.state()["guides"][guide_id]["content"] == "# Runbook\n"

    plan = records(md_cli.ok("plan", "--root", str(starter), "--blueprints", "runbook", "--json"))
    assert (plan[("runbook", "guide", "guide")]["action"], plan[("runbook", "guide", "guide")]["id"]) == ("update", guide_id)
    assert "matched existing Guide 'Runbook' by name" in plan[("runbook", "guide", "guide")]["notes"]

    def guide_writes() -> list[str]:
        return [query for query in fake.mutations() if "GUIDE" in query]

    fake.clear_log()
    md_cli.ok(*deploy)
    assert guide_writes() == []
    # A newer commit alone does not append a version with identical content.
    md_cli.ok(*deploy, GITHUB_SHA="def456")
    assert guide_writes() == []

    (package / "guide.md").write_text("# Runbook\n\nPage the on-call engineer.\n", encoding="utf-8")
    fake.clear_log()
    md_cli.ok(*deploy, GITHUB_SHA="abc123")
    [update] = guide_writes()
    assert 'FROM MD_UPDATE_GUIDE("id" :=' in update and "'abc123'" in update
    assert "MD_UPDATE_GUIDE_METADATA" not in update and "MD_SET_GUIDE_ACCESS" not in update
    assert fake.state()["guides"][guide_id]["content"].endswith("Page the on-call engineer.\n")

    def describe(data: dict[str, Any]) -> None:
        data["resources"]["guides"]["guide"].update(description="Read during incidents.", access="user")

    edit_yaml(package / "blueprint.yml", describe)
    fake.clear_log()
    md_cli.ok(*deploy, GITHUB_SHA="abc123")
    [update] = guide_writes()
    assert "MD_UPDATE_GUIDE(" not in update
    assert "MD_UPDATE_GUIDE_METADATA" in update and "\"description\" := 'Read during incidents.'" in update
    assert "\"access\" := 'user'" in update
    assert fake.ids("guides") == {"Runbook": guide_id}


def test_unchanged_guide_with_crlf_line_endings_appends_no_version(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    package = write_guide(starter, "runbook", {"title": "Runbook", "deploy": True})
    (package / "guide.md").write_bytes(b"# Runbook\r\n\r\nPage the on-call engineer.\r\n")
    deploy = ("deploy", "--root", str(starter), "--blueprints", "runbook")
    md_cli.ok(*deploy)
    guide_id = fake.ids("guides")["Runbook"]
    assert fake.state()["guides"][guide_id]["content"] == "# Runbook\r\n\r\nPage the on-call engineer.\r\n"

    fake.clear_log()
    md_cli.ok(*deploy)
    assert [query for query in fake.mutations() if "GUIDE" in query] == []


def test_multi_line_mount_export_is_removed_before_upload(starter: Path, md_cli: Cli) -> None:
    source = starter / "dives/wikipedia-pageviews/src/dive.tsx"
    text = source.read_text(encoding="utf-8")
    export = next(line for line in text.splitlines() if line.startswith("export const REQUIRED_DATABASES"))
    source.write_text(text.replace(export, (
        "export const REQUIRED_DATABASES: Array<{ alias: string; shareName: string }> = [\n"
        "  // mounted for local preview only\n"
        '  { alias: "wikipedia_pageviews", shareName: "wikipedia_pageviews" },\n'
        "];"
    )), encoding="utf-8")
    md_cli.ok("deploy", *preview(starter))
    create = next(query for query in md_cli.fake.queries() if "MD_CREATE_DIVE" in query)
    # The local-preview export is removed and the deployed mounts are written in its place.
    assert "mounted for local preview" not in create and "shareName" not in create
    assert create.count("export const REQUIRED_DATABASES") == 1
    assert '"path": "md:_share/' in create and '"alias": "wikipedia_pageviews"' in create
    assert "useSQLQuery" in create


def test_guide_sharing_keeps_organization_and_named_grants_independent(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    fake.seed(user_roles=["builder"], roles={"analysts": {}, "support": {}})
    package = write_guide(starter, "runbook", {
        "title": "Runbook", "access": "organization", "deploy": True, "grants": {"roles": ["analysts"]},
        "targets": {"preview": {"title": "Runbook ${target.branch}", "access": "user", "grants": {"roles": []}}},
    })
    args = ("--root", str(starter), "--blueprints", "runbook")
    key = ("runbook", "guide", "guide")
    plan = records(md_cli.ok("plan", *args, "--json"))[key]
    assert "will grant read to: role analysts" in plan["notes"]
    preview_plan = records(md_cli.ok("plan", *args, "--target", "preview", "--branch", BRANCH, "--json"))[key]
    assert "will grant" not in preview_plan["notes"]
    assert fake.mutations() == []
    md_cli.ok("deploy", *args)
    guide_id = fake.ids("guides")["Runbook"]
    assert fake.state()["guide_grantees"][guide_id] == [["analysts", "role"]]

    # Reapplying an additive grant preserves other users and does not append a version.
    fake.seed(guide_grantees={guide_id: [["Analysts", "role"], ["ops", "user"]]})
    fake.clear_log()
    md_cli.ok("deploy", *args)
    assert fake.mutations() == []

    edit_yaml(package / "blueprint.yml", lambda data: data["resources"]["guides"]["guide"].update(
        grants={"roles": ["support"], "users": ["new reader"], "mode": "authoritative"},
    ))
    (package / "guide.md").write_text("# Revised runbook\n", encoding="utf-8")
    plan = records(md_cli.ok("plan", *args, "--json"))[key]
    assert "will revoke read from: role Analysts, user ops" in plan["notes"]
    assert "organization" not in plan["notes"]
    assert fake.mutations() == []
    md_cli.ok("deploy", *args)
    revoke, update, grant = fake.mutations()
    assert revoke == f"""REVOKE READ ON GUIDE '{guide_id}' FROM ROLE "Analysts", USER "ops";"""
    assert "MD_UPDATE_GUIDE(" in update
    assert grant == f"""GRANT READ ON GUIDE '{guide_id}' TO ROLE "support", USER "new reader";"""
    assert fake.state()["guides"][guide_id]["access"] == "organization"

    # Omitting grants leaves named readers in place when organization access is removed.
    def unshare(data: dict[str, Any]) -> None:
        guide = data["resources"]["guides"]["guide"]
        guide.pop("grants")
        guide["access"] = "user"

    edit_yaml(package / "blueprint.yml", unshare)
    fake.clear_log()
    md_cli.ok("deploy", *args)
    assert fake.state()["guides"][guide_id]["access"] == "user"
    assert fake.state()["guide_grantees"][guide_id] == [["support", "role"], ["new reader", "user"]]
    assert not any("md_list_guide_grantees" in query for query in fake.queries())


def test_guide_grants_fail_before_any_writes_and_verify_after_deploy(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    write_guide(starter, "runbook", {"title": "Runbook", "deploy": True, "grants": {"roles": ["analysts"]}})
    args = ("--root", str(starter))
    fake.seed(user_roles=["explorer"])
    assert "requires builder or admin" in md_cli.fails("deploy", *args).stderr
    fake.seed(user_roles=["builder"])
    assert "read grant role(s) do not exist" in md_cli.fails("deploy", *args, "--skip-verification").stderr
    assert fake.mutations() == []

    fake.seed(roles={"analysts": {}}, ignore_object_grants=True)
    failed = md_cli.fails("deploy", *args, "--blueprints", "runbook")
    assert "Deployment applied, but verification failed" in failed.stderr
    assert "runbook.guide.guide grants differ" in failed.stderr
    fake.clear_log()
    assert "will grant read to: role analysts" in md_cli.fails("verify", *args, "--blueprints", "runbook").stderr
    fake.seed(failures={"md_list_guide_grantees": "permission denied"})
    assert "Cannot read Guide grants" in md_cli.fails("deploy", *args).stderr
    guides = fake.state()["guides"]
    guides[fake.ids("guides")["Runbook"]]["owner"] = "someone-else"
    fake.seed(guides=guides, failures={})
    assert "Builders can share only Guides they own" in md_cli.fails("deploy", *args).stderr
    assert fake.mutations() == []


def test_guide_organization_access_is_only_declared_in_access(starter: Path, md_cli: Cli) -> None:
    write_guide(starter, "runbook", {"title": "Runbook", "grants": {"organization": True}})
    assert "Unknown field 'organization'" in md_cli.fails("validate", "--root", str(starter)).stderr


def test_plan_resolves_a_shared_input_once_and_deploy_refreshes_it(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake

    def lookups() -> list[str]:
        return [q for q in fake.queries() if q.startswith("SELECT url FROM MD_LIST_DATABASE_SHARES()")]

    # The producer and consumer see the same missing share during preflight.
    md_cli.ok("plan", "--root", str(starter), MOCK_SHARE_MISSING="true")
    assert len(lookups()) == 1
    fake.clear_log()
    md_cli.ok("deploy", "--root", str(starter))
    # One preflight lookup, two live deploy reads (publish and mount), one fresh postcheck.
    assert len(lookups()) == 4


def test_ignored_object_grants_fail_postcheck_and_read_only_verification(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    fake.seed(ignore_object_grants=True)
    flight_target(starter, "prod", grants={"organization": True})
    args = ("--root", str(starter))
    failed = md_cli.fails("deploy", *args)
    assert "Deployment applied, but verification failed" in failed.stderr
    assert "nothing was changed" not in failed.stderr
    assert "wikipedia-pageviews-ingest.flight.pageviews_loader" in failed.stderr
    assert "will grant run to: organization" in failed.stderr
    assert "wikipedia-pageviews.dive.pageviews" in failed.stderr
    assert "will grant read to: organization" in failed.stderr
    assert "#verify-managed-access" in failed.stderr
    fake.clear_log()
    assert "#verify-managed-access" in md_cli.fails("verify", *args).stderr
    assert fake.mutations() == []

    fake.seed(ignore_object_grants=False)
    md_cli.ok("deploy", *args)
    dive_id = fake.ids("dives")["Wikipedia Pageviews"]
    fake.seed(dive_grantees={dive_id: [["fake org", "organization"], ["other", "user"]]})
    fake.clear_log()
    md_cli.ok("verify", *args)
    edit_yaml(starter / DASHBOARD, lambda data: data["resources"]["dives"]["pageviews"]["grants"].update(
        mode="authoritative",
    ))
    assert "will revoke read from: user other" in md_cli.fails("verify", *args).stderr
    fake.seed(failures={"md_list_dive_grantees": "permission denied"})
    assert "could not list read grants" in md_cli.fails("verify", *args).stderr
    assert fake.mutations() == []


def test_verify_detects_guide_organization_access_and_share_policy_drift(starter: Path, md_cli: Cli) -> None:
    fake = md_cli.fake
    args = ("--root", str(starter))
    write_guide(starter, "runbook", {"title": "Runbook", "deploy": True, "access": "organization"})
    fake.seed(roles={"analysts": {}})
    edit_yaml(starter / INGEST, lambda data: data["resources"]["shares"]["pageviews"].update(
        includePattern=["reporting.*"], grants={"roles": ["analysts"]},
    ))
    md_cli.ok("deploy", *args)
    guides = fake.state()["guides"]
    guides[fake.ids("guides")["Runbook"]]["access"] = "user"
    fake.seed(guides=guides, share_patterns={}, share_grantees={})
    fake.clear_log()
    failed = md_cli.fails("verify", *args)
    assert "access is user, expected organization" in failed.stderr
    assert "include pattern changes from unfiltered to [reporting.*]" in failed.stderr
    assert "will grant: role analysts" in failed.stderr
    assert "#verify-managed-access" in failed.stderr
    assert fake.mutations() == []
    md_cli.ok("deploy", *args)
    md_cli.ok("verify", *args)


def test_validate_and_doctor_flag_restricted_mount_grant_gaps_by_target(starter: Path, md_cli: Cli) -> None:
    args = ("--root", str(starter))
    edit_yaml(starter / DASHBOARD, lambda data: data["resources"]["dives"]["pageviews"]["targets"]["preview"].update(
        grants={"roles": ["analysts"], "users": ["alex"], "organization": True},
    ))
    edit_yaml(starter / INGEST, lambda data: data["resources"]["shares"]["pageviews"]["targets"]["preview"].update(
        grants={"roles": ["Analysts"]},
    ))
    for text in (
        md_cli.ok("validate", *args).stderr,
        md_cli.ok("doctor", "--offline", *args).stdout,
    ):
        assert "preview: wikipedia-pageviews.dives.pageviews grants read to user alex, the organization" in text
        assert "restricted share 'wikipedia_pageviews_preview_feature_mock_test'" in text
        assert "alias 'wikipedia_pageviews'" in text
        assert "role analysts" not in text
    assert "restricted share" not in md_cli.ok("validate", "--target", "prod", *args).stderr
    edit_yaml(starter / DASHBOARD, lambda data: data["resources"]["dives"]["pageviews"]["targets"]["preview"].update(
        grants={"roles": ["analysts"], "organization": False},
    ))
    assert "restricted share" not in md_cli.ok("validate", *args).stderr
    assert md_cli.fake.queries() == []
