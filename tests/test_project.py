from __future__ import annotations

import re
from pathlib import Path

import pytest

import md_blueprints.project as project_module
from md_blueprints.project import Project
from md_blueprints.schema import ValidationError


FIXTURES = Path(__file__).parent / "fixtures"


def write_root_manifest(root: Path, include: str = "blueprints/*/blueprint.yml") -> None:
    (root / "motherduck.yml").write_text(
        f"""
schemaVersion: 1
repository:
  name: path-safety
include:
  - {include}
targets:
  preview:
    mode: preview
    policies:
      cleanup: true
      requireBranchSlugInDataResources: true
  prod:
    mode: production
""".lstrip(),
        encoding="utf-8",
    )


def test_render_uses_root_target_blueprint_and_blueprint_target_variable_precedence(tmp_path: Path) -> None:
    blueprint_dir = tmp_path / "blueprints" / "precedence"
    source_dir = blueprint_dir / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "dive.tsx").write_text("export default function Dive() { return null; }\n", encoding="utf-8")
    (tmp_path / "motherduck.yml").write_text(
        """
schemaVersion: 1
repository:
  name: precedence
include:
  - blueprints/*/blueprint.yml
variables:
  owner:
    default: root
targets:
  preview:
    mode: preview
    variables:
      owner:
        default: target
  prod:
    mode: production
""".lstrip(),
        encoding="utf-8",
    )
    (blueprint_dir / "blueprint.yml").write_text(
        """
schemaVersion: 1
name: precedence
title: ${var.owner}
variables:
  owner:
    default: blueprint
targets:
  preview:
    variables:
      owner:
        default: blueprint-target
resources:
  dives:
    dashboard:
      title: ${var.owner}
      source: src/dive.tsx
      requiredResources:
        - url: md:_share/example/00000000-0000-0000-0000-000000000000
          alias: example
""".lstrip(),
        encoding="utf-8",
    )

    rendered = Project(tmp_path).render_all("preview", branch="feature/test")

    assert rendered[0].title == "blueprint-target"
    assert rendered[0].dives["dashboard"]["title"] == "blueprint-target"


def test_include_pattern_cannot_escape_project_root(tmp_path: Path) -> None:
    write_root_manifest(tmp_path, "../*/blueprint.yml")

    with pytest.raises(ValidationError, match="must stay within the project root"):
        Project(tmp_path)


def test_resource_source_cannot_escape_blueprint_package(tmp_path: Path) -> None:
    blueprint_dir = tmp_path / "blueprints" / "unsafe"
    blueprint_dir.mkdir(parents=True)
    (tmp_path / "outside.tsx").write_text("export default function Dive() { return null; }\n", encoding="utf-8")
    write_root_manifest(tmp_path)
    (blueprint_dir / "blueprint.yml").write_text(
        """
schemaVersion: 1
name: unsafe
title: Unsafe
resources:
  dives:
    dashboard:
      title: Unsafe:${target.branch} (Preview)
      source: ../../outside.tsx
      requiredResources:
        - url: md:_share/example/00000000-0000-0000-0000-000000000000
          alias: example
""".lstrip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="Dive source.*must stay within"):
        Project(tmp_path).render_all("preview", branch="feature/test")


def test_duplicate_blueprint_names_are_rejected(tmp_path: Path) -> None:
    write_root_manifest(tmp_path)
    for directory in ("first", "second"):
        blueprint_dir = tmp_path / "blueprints" / directory
        blueprint_dir.mkdir(parents=True)
        (blueprint_dir / "blueprint.yml").write_text(
            """
schemaVersion: 1
name: duplicate
title: Duplicate
resources: {}
""".lstrip(),
            encoding="utf-8",
        )

    with pytest.raises(ValidationError, match="Duplicate blueprint name 'duplicate'"):
        Project(tmp_path)


def test_preview_resource_identifier_cannot_match_production(tmp_path: Path) -> None:
    blueprint_dir = tmp_path / "blueprints" / "shared-name"
    source_dir = blueprint_dir / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "dive.tsx").write_text("export default function Dive() { return null; }\n", encoding="utf-8")
    write_root_manifest(tmp_path)
    (blueprint_dir / "blueprint.yml").write_text(
        """
schemaVersion: 1
name: shared-name
title: Shared Name
resources:
  dives:
    dashboard:
      title: prod dashboard
      source: src/dive.tsx
      requiredResources:
        - url: md:_share/example/00000000-0000-0000-0000-000000000000
          alias: example
""".lstrip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="must not match its production title"):
        Project(tmp_path).validate(targets=["preview"], branch="prod")


def test_preview_dive_defaults_to_draft_without_managing_production_status() -> None:
    project = Project(FIXTURES / "simple")

    preview = project.render_all("preview", branch="feature/status")[0]
    production = project.render_all("prod")[0]

    assert preview.dives["example"]["status"] == "draft"
    assert "status" not in production.dives["example"]


def test_preview_dive_rejects_non_draft_target_override(tmp_path: Path) -> None:
    blueprint_dir = tmp_path / "blueprints" / "unsafe-status"
    source_dir = blueprint_dir / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "dive.tsx").write_text("export default function Dive() { return null; }\n", encoding="utf-8")
    write_root_manifest(tmp_path)
    (blueprint_dir / "blueprint.yml").write_text(
        """
schemaVersion: 1
name: unsafe-status
title: Unsafe Status
resources:
  dives:
    dashboard:
      title: Unsafe Status
      source: src/dive.tsx
      status: ready
      requiredResources:
        - url: md:_share/example/00000000-0000-0000-0000-000000000000
          alias: example
      targets:
        preview:
          title: Unsafe Status:${target.branch} (Preview)
""".lstrip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="must use draft status"):
        Project(tmp_path).validate(targets=["preview"], branch="feature/status")


def write_staging_share_project(tmp_path: Path, *, staging_share_name: str) -> Project:
    blueprint_dir = tmp_path / "blueprints" / "data"
    blueprint_dir.mkdir(parents=True)
    (tmp_path / "motherduck.yml").write_text(
        """
schemaVersion: 1
repository:
  name: staging-share
include:
  - blueprints/*/blueprint.yml
targets:
  preview:
    mode: preview
    environment: motherduck-staging
    deployment:
      identity: staging service account
  staging:
    mode: production
    environment: motherduck-staging
    deployment:
      identity: staging service account
  prod:
    mode: production
    environment: motherduck-production
    deployment:
      identity: production service account
""".lstrip(),
        encoding="utf-8",
    )
    (blueprint_dir / "blueprint.yml").write_text(
        f"""
schemaVersion: 1
name: data
title: Data
resources:
  shares:
    data:
      name: shared_data
      database: analytics
      targets:
        preview:
          name: shared_data_preview_${{target.branch_slug}}
          database: analytics_preview_${{target.branch_slug}}
        staging:
          name: {staging_share_name}
""".lstrip(),
        encoding="utf-8",
    )
    return Project(tmp_path)


def test_staging_and_production_share_names_must_differ(tmp_path: Path) -> None:
    project = write_staging_share_project(tmp_path, staging_share_name="shared_data")

    with pytest.raises(ValidationError, match="staging and prod share names must differ"):
        project.validate()


def test_staging_and_production_databases_may_share_a_name(tmp_path: Path) -> None:
    project = write_staging_share_project(tmp_path, staging_share_name="shared_data_staging")

    assert project.validate()
    assert project.preview_stable_target() == "staging"
    assert project.render_all("staging")[0].shares["data"]["database"] == "analytics"
    assert project.render_all("prod")[0].shares["data"]["database"] == "analytics"


def test_staging_uses_a_distinct_production_environment(tmp_path: Path) -> None:
    project = write_staging_share_project(tmp_path, staging_share_name="shared_data_staging")
    targets = project.manifest["targets"]
    assert isinstance(targets, dict)
    staging = targets["staging"]
    assert isinstance(staging, dict)
    staging["environment"] = "motherduck-production"
    preview = targets["preview"]
    assert isinstance(preview, dict)
    preview["environment"] = "motherduck-production"

    with pytest.raises(ValidationError, match="must differ from targets.prod.environment"):
        project._validate_deployment_topology()


def test_roles_deploy_to_staging_like_production(tmp_path: Path) -> None:
    project = write_staging_share_project(tmp_path, staging_share_name="shared_data_staging")
    blueprint = project.blueprints[0]
    resources = blueprint.raw["resources"]
    assert isinstance(resources, dict)
    resources["roles"] = {"analyst": {"name": "analyst"}}

    rendered = project.render_all("staging")

    assert rendered[0].roles["analyst"]["deploy"] is True


def test_dive_status_rejects_unknown_value(tmp_path: Path) -> None:
    blueprint_dir = tmp_path / "blueprints" / "unknown-status"
    source_dir = blueprint_dir / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "dive.tsx").write_text("export default function Dive() { return null; }\n", encoding="utf-8")
    write_root_manifest(tmp_path)
    (blueprint_dir / "blueprint.yml").write_text(
        """
schemaVersion: 1
name: unknown-status
title: Unknown Status
resources:
  dives:
    dashboard:
      title: Unknown Status
      source: src/dive.tsx
      status: trusted
      requiredResources:
        - url: md:_share/example/00000000-0000-0000-0000-000000000000
          alias: example
""".lstrip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="must be one of"):
        Project(tmp_path)


def test_branch_slug_keeps_short_slugs_unchanged() -> None:
    assert project_module.branch_slug("feature/Fix-Login") == "feature_fix_login"
    below_limit = "a" * 47
    assert project_module.branch_slug(below_limit) == below_limit
    assert project_module.branch_slug("") == "preview"


def test_branches_without_ascii_slug_characters_get_distinct_slugs() -> None:
    first, second = project_module.branch_slug("修正"), project_module.branch_slug("バグ")
    assert first != second
    assert re.fullmatch(r"preview_[0-9a-f]{8}", first)
    assert project_module.branch_slug("///") != "preview"
    # Cleanup still finds previews created with the old shared slug.
    assert project_module.legacy_branch_slug("修正") == "preview"


def test_current_slugs_never_equal_another_branchs_legacy_slug() -> None:
    # A 48-character slug equals the legacy truncation of every longer branch with
    # that prefix, so legacy cleanup for the long branch would match it. Hash it.
    short = "feature/very-long-descriptive-branch-name-for-ti"
    long = short + "cket-1234-v2"
    assert project_module.legacy_branch_slug(long) == project_module.legacy_branch_slug(short)
    assert project_module.branch_slug(short) != project_module.legacy_branch_slug(long)
    assert re.fullmatch(r"[a-z0-9_]+_[0-9a-f]{8}", project_module.branch_slug(short))


def test_long_branch_slugs_do_not_collide_after_truncation() -> None:
    prefix = "feature/" + "x" * 45
    first = project_module.branch_slug(prefix + "-alpha")
    second = project_module.branch_slug(prefix + "-beta")

    assert first != second
    assert len(first) <= 48 and len(second) <= 48
    assert first == project_module.branch_slug(prefix + "-alpha")
    assert first.startswith("feature_xxx")
    assert re.fullmatch(r"[a-z0-9_]+_[0-9a-f]{8}", first)


@pytest.mark.parametrize(
    ("value", "marker", "expected"),
    [
        ("wikipedia_preview_main", "main", True),
        ("main", "main", True),
        ("domain_data", "main", False),
        ("mainline_data", "main", False),
        ("loader:feature/x (Preview)", "feature/x", True),
        ("loader:feature/x2 (Preview)", "feature/x", False),
    ],
)
def test_branch_marker_must_be_a_whole_token(value: str, marker: str, expected: bool) -> None:
    assert project_module.contains_branch_marker(value, marker) is expected


def write_override_project(tmp_path: Path, flight_override: str, *, extra_flight: str = "") -> Path:
    blueprint_dir = tmp_path / "blueprints" / "loader"
    (blueprint_dir / "src").mkdir(parents=True)
    (blueprint_dir / "src" / "flight.py").write_text("print('ok')\n", encoding="utf-8")
    (blueprint_dir / "src" / "requirements.txt").write_text("", encoding="utf-8")
    write_root_manifest(tmp_path)
    (blueprint_dir / "blueprint.yml").write_text(
        f"""
schemaVersion: 1
name: loader
title: Loader
variables:
  runtime: "900"
resources:
  flights:
    loader:
      name: loader
      source: src/flight.py
      requirements: src/requirements.txt
{extra_flight}      targets:
        preview:
          name: loader:${{target.branch}} (Preview)
        prod:
{flight_override}
""".lstrip(),
        encoding="utf-8",
    )
    return blueprint_dir / "blueprint.yml"


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ("          secrets: API_KEY", r"secrets must be array"),
        ("          waitForRun: true", r"waitForRun must be one of"),
        ("          scheduelCron: 0 6 * * *", r"Unknown field 'scheduelCron'"),
        ('          maxRuntimeSec: "abc"', r"maxRuntimeSec must be integer"),
        ("          maxRuntimeSec: -5", r"maxRuntimeSec must be (integer|>= 0)"),
        ("          id: not-a-uuid", r"id must be a UUID"),
        ("          instanceType: F8", r"instanceType must be one of F4, F16, or F32"),
        ("          instanceType: f16", r"instanceType must be one of F4, F16, or F32"),
    ],
)
def test_target_overrides_are_validated_against_the_resource_schema(
    tmp_path: Path, override: str, expected: str,
) -> None:
    path = write_override_project(tmp_path, override)

    with pytest.raises(ValidationError, match=expected) as exc:
        Project(tmp_path).validate(targets=["prod"])

    message = str(exc.value)
    assert path.relative_to(tmp_path).as_posix() in message
    assert str(tmp_path) not in message
    assert "resources.flights.loader" in message
    assert "target 'prod'" in message


def test_templated_instance_type_override_is_validated_after_rendering(tmp_path: Path) -> None:
    path = write_override_project(tmp_path, "          instanceType: ${var.size}")
    path.write_text(
        path.read_text(encoding="utf-8").replace('  runtime: "900"\n', '  runtime: "900"\n  size: F32\n'),
        encoding="utf-8",
    )
    project = Project(tmp_path)
    project.validate(targets=["prod"])
    assert project.render_all("prod")[0].flights["loader"]["instanceType"] == "F32"

    path.write_text(path.read_text(encoding="utf-8").replace("  size: F32\n", "  size: F64\n"), encoding="utf-8")
    with pytest.raises(ValidationError, match=r"instanceType must be one of F4, F16, or F32"):
        Project(tmp_path).validate(targets=["prod"])


def test_templated_runtime_override_still_renders_as_integer(tmp_path: Path) -> None:
    write_override_project(tmp_path, "          maxRuntimeSec: ${var.runtime}")

    project = Project(tmp_path)
    project.validate(targets=["prod"])

    assert project.render_all("prod")[0].flights["loader"]["maxRuntimeSec"] == 900


@pytest.mark.parametrize(("value", "expected"), [("true", True), ("False", False)])
def test_templated_boolean_override_renders_as_boolean(tmp_path: Path, value: str, expected: bool) -> None:
    path = write_override_project(tmp_path, "          runOnDeploy: ${var.run_on_deploy}")
    path.write_text(
        path.read_text(encoding="utf-8").replace('  runtime: "900"\n', f'  runtime: "900"\n  run_on_deploy: "{value}"\n'),
        encoding="utf-8",
    )

    project = Project(tmp_path)
    project.validate(targets=["prod"])

    assert project.render_all("prod")[0].flights["loader"]["runOnDeploy"] is expected


def test_templated_boolean_override_rejects_non_boolean_text(tmp_path: Path) -> None:
    path = write_override_project(tmp_path, "          runOnDeploy: ${var.runtime}")

    with pytest.raises(ValidationError, match="runOnDeploy must be boolean"):
        Project(tmp_path).validate(targets=["prod"])
    assert path.is_file()


def write_share_project(tmp_path: Path, share_fields: str, *, prod_override: str = "") -> None:
    blueprint_dir = tmp_path / "blueprints" / "data"
    blueprint_dir.mkdir(parents=True)
    write_root_manifest(tmp_path)
    prod_block = f"        prod:\n{prod_override}\n" if prod_override else ""
    (blueprint_dir / "blueprint.yml").write_text(
        f"""
schemaVersion: 1
name: data
title: Data
resources:
  shares:
    data:
      name: data_share
      database: data_db
{share_fields}
      targets:
{prod_block}        preview:
          name: data_share_${{target.branch_slug}}
""".lstrip(),
        encoding="utf-8",
    )


def test_share_visibility_typo_in_target_override_is_rejected(tmp_path: Path) -> None:
    write_share_project(tmp_path, "", prod_override="          visibility: hiden")

    with pytest.raises(ValidationError, match="visibility must be one of DISCOVERABLE or HIDDEN"):
        Project(tmp_path).validate(targets=["prod"])


def test_hidden_share_check_is_case_insensitive(tmp_path: Path) -> None:
    write_share_project(tmp_path, "      visibility: hidden")

    with pytest.raises(ValidationError, match="must use RESTRICTED access"):
        Project(tmp_path).validate(targets=["prod"])


def test_unknown_target_and_blueprint_errors_list_valid_names() -> None:
    project = Project(FIXTURES / "simple")

    with pytest.raises(ValidationError, match="Unknown target qa; motherduck.yml declares: preview, prod"):
        project.target_config("qa")
    with pytest.raises(ValidationError, match="Unknown blueprint\\(s\\): nope; known blueprints: simple-dive"):
        project.render_all("prod", names=["nope"])


def test_template_errors_name_the_blueprint_file_and_resource(tmp_path: Path) -> None:
    path = write_override_project(tmp_path, "          accessTokenName: ${var.missing}")

    with pytest.raises(ValidationError) as exc:
        Project(tmp_path).validate(targets=["prod"])

    message = str(exc.value)
    assert path.relative_to(tmp_path).as_posix() in message
    assert str(tmp_path) not in message
    assert "resources.flights.loader" in message
    assert "Unknown template reference ${var.missing}" in message


def test_escaped_reference_in_variable_value_stays_literal(tmp_path: Path) -> None:
    write_override_project(
        tmp_path,
        "          config:\n            pattern: ${var.literal}\n            nested: ${var.wrapper}",
    )
    blueprint = tmp_path / "blueprints" / "loader" / "blueprint.yml"
    blueprint.write_text(
        blueprint.read_text(encoding="utf-8").replace(
            'variables:\n  runtime: "900"\n',
            'variables:\n  runtime: "900"\n  literal: "\\\\${not_a_reference}"\n  wrapper: "x-${var.literal}"\n',
        ),
        encoding="utf-8",
    )

    config = Project(tmp_path).render_all("prod")[0].flights["loader"]["config"]

    assert config == {"pattern": "${not_a_reference}", "nested": "x-${not_a_reference}"}


@pytest.mark.parametrize("variables", [
    '  a: "${var.a}"\n',
    '  a: "x-${var.b}"\n  b: "y-${var.a}"\n',
])
def test_variable_cycles_are_rejected(tmp_path: Path, variables: str) -> None:
    write_override_project(tmp_path, "          config:\n            pattern: ${var.a}")
    blueprint = tmp_path / "blueprints" / "loader" / "blueprint.yml"
    blueprint.write_text(
        blueprint.read_text(encoding="utf-8").replace('variables:\n  runtime: "900"\n', 'variables:\n  runtime: "900"\n' + variables),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="variables reference each other in a cycle: a"):
        Project(tmp_path).render_all("prod")


def test_context_deploy_error_points_to_guides(tmp_path: Path) -> None:
    blueprint_dir = tmp_path / "blueprints" / "notes"
    blueprint_dir.mkdir(parents=True)
    (blueprint_dir / "notes.md").write_text("# Notes\n", encoding="utf-8")
    write_root_manifest(tmp_path)
    (blueprint_dir / "blueprint.yml").write_text(
        """
schemaVersion: 1
name: notes
title: Notes
resources:
  context:
    notes:
      source: notes.md
      deploy: true
""".lstrip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="resources.context is deprecated.*resources.guides"):
        Project(tmp_path).validate(targets=["prod"])


def test_flight_config_values_render_as_json_strings(tmp_path: Path) -> None:
    write_override_project(
        tmp_path,
        "          config:\n            dry_run: false\n            batch: 10\n            empty:\n"
        "            nested: {a: 1, b: [x, y]}\n            name: plain",
    )

    config = Project(tmp_path).render_all("prod")[0].flights["loader"]["config"]

    assert config == {
        "dry_run": "false", "batch": "10", "empty": "", "nested": '{"a": 1, "b": ["x", "y"]}', "name": "plain",
    }



def test_non_string_variable_defaults_render_as_json_text(tmp_path: Path) -> None:
    path = write_override_project(
        tmp_path,
        "          config:\n            flag: ${var.flag}\n            missing: ${var.missing}\n"
        "            names: ${var.names}\n            label: run_${var.flag}",
    )
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'variables:\n  runtime: "900"\n',
            'variables:\n  runtime: "900"\n  flag: {default: true}\n  missing: {default: }\n'
            "  names: {default: [DuckDB, MotherDuck]}\n",
        ),
        encoding="utf-8",
    )

    config = Project(tmp_path).render_all("prod")[0].flights["loader"]["config"]

    assert config == {"flag": "true", "missing": "", "names": '["DuckDB", "MotherDuck"]', "label": "run_true"}

def test_override_for_an_unknown_target_is_rejected(tmp_path: Path) -> None:
    write_override_project(
        tmp_path,
        "          name: loader",
        extra_flight="      targets:\n        production:\n          id: 00000000-0000-0000-0000-000000000001\n",
    )
    path = tmp_path / "blueprints" / "loader" / "blueprint.yml"
    # Merge the misspelled target into the existing targets block.
    text = path.read_text(encoding="utf-8").replace(
        "      targets:\n        production:\n          id: 00000000-0000-0000-0000-000000000001\n      targets:\n",
        "      targets:\n        production:\n          id: 00000000-0000-0000-0000-000000000001\n",
    )
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ValidationError, match=r"names unknown target\(s\) production; motherduck.yml declares: preview, prod"):
        Project(tmp_path).render_all("prod")


def test_staging_overrides_are_allowed_before_staging_is_declared(tmp_path: Path) -> None:
    write_override_project(tmp_path, "          name: loader\n        staging:\n          name: loader-staging")

    assert Project(tmp_path).render_all("prod")[0].flights["loader"]["name"] == "loader"


def test_unterminated_template_reference_is_rejected(tmp_path: Path) -> None:
    write_override_project(tmp_path, "          config:\n            share: ${var.runtime")
    with pytest.raises(ValidationError, match=r"Unterminated template reference in '\$\{var.runtime'"):
        Project(tmp_path).render_all("prod")


def test_blueprint_target_variables_reject_unknown_fields(tmp_path: Path) -> None:
    path = write_override_project(tmp_path, "          name: loader")
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'variables:\n  runtime: "900"\n', 'variables:\n  runtime: "900"\ntargets:\n  prod:\n    varibles: {runtime: "60"}\n',
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match=r"blueprints/loader/blueprint.yml: Unknown field 'varibles'"):
        Project(tmp_path)


def test_target_mode_must_be_preview_or_production(tmp_path: Path) -> None:
    write_override_project(tmp_path, "          name: loader")
    root = tmp_path / "motherduck.yml"
    root.write_text(root.read_text(encoding="utf-8").replace("mode: production", "mode: prodution"), encoding="utf-8")
    with pytest.raises(ValidationError, match=r"motherduck.yml: .*mode must be one of 'preview', 'production'"):
        Project(tmp_path)


@pytest.mark.parametrize(("schedule", "accepted"), [
    ("17 6 * * *", True), ("*/15 * * * *", True), ("0 9-17/2 * * 1-5", True), ("0 0 1,15 * 7", True),
    ("0 6 * *", False), ("99 99 * * *", False), ("0 6 * * MON", False), ("0 6 * * 1-2-3", False),
    ("*/0 * * * *", False), ("0 9-17/0 * * *", False),
    ("*/ * * * *", False), ("5/ * * * *", False), ("\u00b2 * * * *", False), ("30-10 * * * *", False),
    ("0 0 31 2 *", False), ("0 0 30,31 2 *", False), ("0 0 31 4,6,9,11 *", False), ("0 0 31 4/2 *", True),
    ("0 0 29 2 *", True), ("0 0 31 2 1", True), ("0 0 31 */2 *", True), ("0 0 */31 2 *", True), ("5-5 * * * *", True),
])
def test_schedule_cron_is_checked_field_by_field(schedule: str, accepted: bool) -> None:
    from md_blueprints.project import cron_problem

    assert (cron_problem(schedule) is None) is accepted


def test_unknown_fields_suggest_the_closest_name(tmp_path: Path) -> None:
    write_override_project(tmp_path, "          scheduelCron: 0 6 * * *")
    with pytest.raises(ValidationError, match=r"Unknown field 'scheduelCron' .*Did you mean 'scheduleCron'\?"):
        Project(tmp_path).validate(targets=["prod"])


def test_unknown_template_references_suggest_the_closest_name(tmp_path: Path) -> None:
    write_override_project(tmp_path, "          maxRuntimeSec: ${var.runtme}")
    with pytest.raises(ValidationError, match=r"\$\{var.runtme\}. Did you mean \$\{var.runtime\}\?"):
        Project(tmp_path).validate(targets=["prod"])


@pytest.mark.parametrize("source", ["src/flight.py", "src/requirements.txt", "src/chart.mmd", "src/dive.tsx", "guide.md"])
def test_non_utf8_sources_name_the_file(tmp_path: Path, source: str) -> None:
    import shutil

    shutil.copytree(FIXTURES / "medium", tmp_path, dirs_exist_ok=True)
    package = tmp_path / "blueprints/flight-dive"
    if source == "guide.md":
        manifest = package / "blueprint.yml"
        manifest.write_text(
            manifest.read_text(encoding="utf-8").replace(
                "resources:\n", "resources:\n  guides:\n    notes:\n      source: guide.md\n", 1,
            ),
            encoding="utf-8",
        )
    if source == "src/chart.mmd":
        manifest = package / "blueprint.yml"
        text = manifest.read_text(encoding="utf-8")
        line = next(line for line in text.splitlines() if line.strip().startswith("requirements:"))
        chart = line.replace(line.strip(), f"chart: {source}")
        manifest.write_text(text.replace(line, f"{line}\n{chart}", 1), encoding="utf-8")
    assert source in {"guide.md", "src/chart.mmd"} or (package / source).is_file()
    (package / source).write_bytes(b'x = "caf\xe9"\n')

    with pytest.raises(ValidationError, match=rf"Could not read .*{re.escape(source)}: the file is not UTF-8 text"):
        Project(tmp_path).validate()


def test_substituted_values_are_never_parsed_as_templates(tmp_path: Path) -> None:
    # Git allows ${ in branch names. A substituted value is data: it must not be resolved again or
    # rejected as an unterminated reference, whether it reaches a resource directly or via a variable.
    blueprint = write_override_project(
        tmp_path, "          name: loader", extra_flight="      config:\n        pattern: ${var.branch}\n",
    )
    blueprint.write_text(
        blueprint.read_text(encoding="utf-8").replace(
            'variables:\n  runtime: "900"\n', 'variables:\n  runtime: "900"\n  branch: "b-${target.branch}"\n',
        ),
        encoding="utf-8",
    )
    project = Project(tmp_path)
    branch = "feature/${var.runtime}"
    loader = project.render_all("preview", branch=branch)[0].flights["loader"]
    assert loader["config"] == {"pattern": "b-feature/${var.runtime}"}
    assert loader["name"] == "loader:feature/${var.runtime} (Preview)"
    project.validate(targets=["preview"], branch=branch)



@pytest.mark.parametrize(("preview_topic", "branch", "error"), [
    ("ops/${target.branch_slug}", "feature/x", None),
    ("ops", "feature/x", "title or topic must include branch name or slug"),
    # The branch name happens to be the production topic, so the preview would replace production.
    ("ops", "ops", "must not match its production topic and title: Runbook"),
])
def test_preview_guide_may_scope_its_topic_instead_of_its_title(
    tmp_path: Path, preview_topic: str, branch: str, error: str | None,
) -> None:
    # Guides are identified by topic and title, and validation accepts the branch in either.
    write_root_manifest(tmp_path)
    package = tmp_path / "blueprints" / "runbook"
    package.mkdir(parents=True)
    (package / "guide.md").write_text("# Runbook\n", encoding="utf-8")
    (package / "blueprint.yml").write_text(
        f"""
schemaVersion: 1
name: runbook
title: Runbook
resources:
  guides:
    guide:
      source: guide.md
      title: Runbook
      topic: ops
      deploy: true
      targets:
        preview:
          topic: "{preview_topic}"
""".lstrip(),
        encoding="utf-8",
    )
    if error is None:
        Project(tmp_path).validate(targets=["preview"], branch=branch)
    else:
        with pytest.raises(ValidationError, match=error):
            Project(tmp_path).validate(targets=["preview"], branch=branch)


def test_validation_renders_each_target_once_and_never_reuses_another_branch(tmp_path: Path) -> None:
    from unittest.mock import patch

    from md_blueprints.diagnostics import validation_warnings

    project = write_staging_share_project(tmp_path, staging_share_name="shared_data_staging")
    with patch.object(project, "render_all", wraps=project.render_all) as render:
        targets = project.validated_targets(branch="feature/one")
        validation_warnings(project, targets)
    assert sorted(call.args[0] for call in render.call_args_list) == ["preview", "prod", "staging"]
    assert targets["preview"][0].shares["data"]["name"] == "shared_data_preview_feature_one"
    targets["prod"][0].shares["data"]["name"] = "mutated"
    fresh = project.validated_targets(branch="feature/two")
    assert fresh["prod"][0].shares["data"]["name"] == "shared_data"
    assert fresh["preview"][0].shares["data"]["name"] == "shared_data_preview_feature_two"
    assert project.validate()
    with pytest.raises(ValidationError, match="Preview target requires --branch"):
        project.validated_targets(["preview"])
