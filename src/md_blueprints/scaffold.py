from __future__ import annotations

import fnmatch
import json
import re
from importlib import resources
from pathlib import Path, PurePosixPath

from .project import Project, require_within
from .schema import ValidationError


SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# New packages also avoid a trailing or doubled hyphen, which renders titles such as "Events " or "Events  Ingest".
NEW_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
KINDS = {"flight": "flights", "dive": "dives", "guide": "guides", "role": "roles", "project": "projects"}


def _title(name: str) -> str:
    return " ".join(part.capitalize() for part in name.split("-"))


def _yaml_string(value: str) -> str:
    return json.dumps(value)


def _default_alias(name: str) -> str:
    alias = name.replace("-", "_")
    return alias if not alias[0].isdigit() else f"_{alias}"


def _render(text: str, *, name: str, alias: str, required_database: str | None = None) -> str:
    rendered = (
        text.replace("__BLUEPRINT_NAME__", name)
        .replace("__BLUEPRINT_TITLE__", _title(name))
        .replace("__DATABASE_NAME__", alias)
    )
    if required_database is not None:
        rendered = rendered.replace("__REQUIRED_DATABASE__", required_database)
    return rendered


def _glob_match(pattern: tuple[str, ...], path: tuple[str, ...]) -> bool:
    """Match like Path.glob: `**` spans zero or more directories, other parts one component."""
    if not pattern:
        return not path
    head, rest = pattern[0], pattern[1:]
    if head == "**":
        return any(_glob_match(rest, path[index:]) for index in range(len(path) + 1))
    return bool(path) and fnmatch.fnmatchcase(path[0], head) and _glob_match(rest, path[1:])


def included_by(patterns: object, relative: str) -> bool:
    path = PurePosixPath(relative).parts
    return isinstance(patterns, list) and any(
        isinstance(pattern, str) and _glob_match(PurePosixPath(pattern).parts, path) for pattern in patterns
    )


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _starter_source(name: str) -> str:
    return resources.files("md_blueprints").joinpath("template_repo", "templates", "blueprint", name).read_text(
        encoding="utf-8"
    )


def run_new(
    root: Path,
    kind: str,
    name: str,
    *,
    input_ref: str | None = None,
    share_url: str | None = None,
    alias: str | None = None,
) -> Path:
    root = root.expanduser().resolve()
    if kind not in KINDS:
        raise ValidationError(f"Unknown blueprint kind {kind!r}; choose flight, dive, guide, role, or project")
    if not NEW_SLUG.fullmatch(name):
        raise ValidationError(
            f"Blueprint name {name!r} must be a lowercase slug using a-z, 0-9, and single hyphens between "
            "words, for example events-ingest"
        )
    if not (root / "motherduck.yml").is_file():
        raise ValidationError(f"motherduck.yml not found in {root}")

    destination = root / KINDS[kind] / name
    require_within(destination, root, "New blueprint destination")
    if destination.exists():
        raise ValidationError(f"Blueprint already exists: {destination.relative_to(root)}")

    if kind != "dive" and (input_ref is not None or share_url is not None):
        raise ValidationError("--input and --url are only valid for new dive")
    if kind in {"guide", "role"} and alias is not None:
        raise ValidationError("--alias is only valid for new flight, dive, or project")
    if alias is not None and not alias:
        raise ValidationError("--alias must not be empty")
    if share_url is not None:
        share_url = share_url.strip()

    project = Project(root)
    manifest_path = f"{KINDS[kind]}/{name}/blueprint.yml"
    if not included_by(project.manifest.get("include"), manifest_path):
        raise ValidationError(
            f"{manifest_path} would not be discovered by the include patterns in motherduck.yml. "
            f'Add "{KINDS[kind]}/**/blueprint.yml" to include, then rerun this command. Nothing was written.'
        )
    if name in project.all_blueprint_names():
        raise ValidationError(f"Blueprint name already exists: {name}")

    resource_alias = alias or _default_alias(name)
    if kind in {"flight", "dive", "project"} and not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]*", resource_alias
    ):
        raise ValidationError("Alias must be a SQL identifier using letters, numbers, and underscores")

    if kind == "dive":
        if bool(input_ref) == bool(share_url):
            raise ValidationError("new dive requires exactly one of --input BLUEPRINT.OUTPUT or --url SHARE_URL "
                "(make new-dive NAME=<name> INPUT=<blueprint>.<output> or URL=<share-url>)")
        required_database = _required_database(
            root,
            resource_alias,
            input_ref=input_ref,
            share_url=share_url,
        )
        manifest = _dive_manifest(name, resource_alias, input_ref=input_ref, share_url=share_url)
        _write(destination / "blueprint.yml", manifest)
        _write(
            destination / "src/dive.tsx",
            _render(
                _starter_source("standalone-dive.tsx"),
                name=name,
                alias=resource_alias,
                required_database=json.dumps(required_database),
            ),
        )
    elif kind == "flight":
        _write(destination / "blueprint.yml", _flight_manifest(name, resource_alias))
        _write(destination / "src/flight.py", _render(_starter_source("flight.py"), name=name, alias=resource_alias))
        _write(destination / "src/requirements.txt", _starter_source("requirements.txt"))
    elif kind == "guide":
        _write(destination / "blueprint.yml", _guide_manifest(name))
        _write(destination / "guide.md", (
            f"# {_title(name)}\n\n"
            "## When to use\n\nDescribe the questions this Guide answers.\n\n"
            "## Rules and examples\n\nAdd source-backed definitions, query patterns, and pitfalls.\n\n"
            "## Sources and checks\n\nCite source paths and record what was checked or remains unknown.\n"
        ))
    elif kind == "role":
        _write(destination / "blueprint.yml", _role_manifest(name))
    else:
        _write(
            destination / "blueprint.yml",
            _render(_starter_source("blueprint.yml"), name=name, alias=resource_alias),
        )
        _write(destination / "src/flight.py", _render(_starter_source("flight.py"), name=name, alias=resource_alias))
        _write(destination / "src/requirements.txt", _starter_source("requirements.txt"))
        _write(destination / "src/dive.tsx", _render(_starter_source("dive.tsx"), name=name, alias=resource_alias))

    readme = (
        _render(_starter_source("README.md"), name=name, alias=resource_alias)
        if kind == "project"
        else _package_readme(kind, name, resource_alias, input_ref=input_ref)
    )
    _write(destination / "README.md", readme)
    relative = destination.relative_to(root).as_posix()
    print(f"Created {relative}")
    for path in sorted(item for item in destination.rglob("*") if item.is_file()):
        print(f"  {path.relative_to(root).as_posix()}")
    print("Next:")
    for step in _next_steps(kind, name, relative):
        print(f"  - {step}")
    return destination


def _next_steps(kind: str, name: str, relative: str) -> list[str]:
    validate = "Run make validate, then open a pull request to deploy a preview."
    if kind == "flight":
        return [
            f"Replace the sample load in {relative}/src/flight.py and list its packages in src/requirements.txt.",
            f"Add a dashboard for its data: make new-dive NAME=<name> INPUT={name}.data",
            validate,
        ]
    if kind == "dive":
        return [
            f"Write the queries and layout in {relative}/src/dive.tsx.",
            f"Build it locally: make preview-smoke NAME={name}",
            validate,
        ]
    if kind == "guide":
        return [
            f"Write the Guide in {relative}/guide.md; make guides prints context for an agent.",
            f"Set deploy: true in {relative}/blueprint.yml when it is ready. Until then it is only validated.",
            "Run make validate, then open a pull request.",
        ]
    if kind == "role":
        return [
            f"List members and includedRoles in {relative}/blueprint.yml.",
            "Set deploy: true after review. Roles deploy only to production and need an admin deployment identity.",
            "Run make validate, then open a pull request.",
        ]
    return [
        f"Replace the sample load in {relative}/src/flight.py and the dashboard in {relative}/src/dive.tsx.",
        f"Build the dashboard locally: make preview-smoke NAME={name}",
        validate,
    ]


def _package_readme(kind: str, name: str, alias: str, *, input_ref: str | None) -> str:
    title = _title(name)
    reference = "../../docs/blueprint-yml-reference.md"
    if kind == "flight":
        body = f"""This package deploys the Flight `{name}` and publishes the `{alias}` database as a share. Other packages read the share through the `data` output.

## Files

- `blueprint.yml`: the Flight, its schedule, and the share it publishes.
- `src/flight.py`: the Python that loads the data. Replace the sample load.
- `src/requirements.txt`: the packages MotherDuck installs for each run.

Pull-request previews write to a database named after the branch, disable the schedule, and run the Flight once on deploy. Production writes to `{alias}` and follows `scheduleCron`.

## Next steps

1. Replace the sample load in `src/flight.py`.
2. Add a dashboard that reads the share: `make new-dive NAME=<name> INPUT={name}.data`.
3. Run `make validate`, then open a pull request to deploy a preview.

See the [Flight fields]({reference}#flights)."""
    elif kind == "dive":
        source = (
            f"the `{input_ref}` output of another package in this repository"
            if input_ref else "an existing MotherDuck share by URL"
        )
        body = f"""This package deploys the Dive `{title}`. It reads {source}, attached under the alias `{alias}`.

## Files

- `blueprint.yml`: the Dive, its title, and the data it requires.
- `src/dive.tsx`: the React component. Query tables as `{alias}.<schema>.<table>`.

The Dive is named `{title}:<branch> (Preview)` in pull-request previews.

## Next steps

1. Write the queries and layout in `src/dive.tsx`.
2. Build it without a token: `make preview-smoke NAME={name}`. For a live preview, set `VITE_MOTHERDUCK_TOKEN` in `.dive-preview/.env` and run `make preview NAME={name}`.
3. Run `make validate`, then open a pull request to deploy a preview.

See the [Dive fields]({reference}#dives)."""
    elif kind == "guide":
        body = f"""This package holds the Guide `{title}`, Markdown that tells agents and collaborators how to use the data.

## Files

- `blueprint.yml`: the Guide's title, topic, and access. It starts with `deploy: false`, so it is validated but not deployed.
- `guide.md`: the content.

## Next steps

1. Write `guide.md`. `make guides` prints context for an agent; see [Guides as code](../../docs/guides-as-code.md).
2. Replace the `description` in `blueprint.yml` and review who should read the Guide. Use `grants` for named readers and `access` for the whole organization. Set `deploy: true` when ready.
3. Run `make validate`, then open a pull request.

See the [Guide fields]({reference}#guides)."""
    else:
        body = f"""This package manages one MotherDuck role and its members.

## Files

- `blueprint.yml`: the role name, the roles it includes, and its members. It starts with `deploy: false`.

Roles deploy only to production, never to previews, and need a deployment identity with the `admin` role. `mode: additive` only adds what is declared; `mode: authoritative` also revokes members and included roles that are not declared.

## Next steps

1. List `members` (usernames in the organization) and `includedRoles`.
2. Set `deploy: true` after the members and the production identity have been reviewed.
3. Run `make validate`, then open a pull request.

See the [role fields]({reference}#roles)."""
    return f"# {title}\n\n{body}\n"


def _share_and_flight(name: str, alias: str) -> str:
    return f"""variables:
  database:
    default: {_yaml_string(alias)}
  share:
    default: {_yaml_string(alias)}
  schema:
    default: main

resources:
  shares:
    data:
      name: ${{var.share}}
      database: ${{var.database}}
      access: ORGANIZATION
      visibility: DISCOVERABLE
      cleanup: true
      dropDatabase: false
      targets:
        staging:
          name: ${{var.share}}_staging
        preview:
          name: ${{var.share}}${{var.preview_suffix}}
          database: ${{var.database}}${{var.preview_suffix}}
          access: RESTRICTED
          visibility: HIDDEN
          dropDatabase: true
  flights:
    loader:
      name: {_yaml_string(name)}
      source: src/flight.py
      requirements: src/requirements.txt
      scheduleCron: ""
      runOnDeploy: true
      waitForRun: success
      config:
        database: ${{resources.shares.data.database}}
        schema: ${{var.schema}}
        share: ${{resources.shares.data.name}}
        share_access: ${{resources.shares.data.access}}
        share_visibility: ${{resources.shares.data.visibility}}
      targets:
        preview:
          name: {_yaml_string(f"{name}:${{target.branch}} (Preview)")}
"""


def _flight_manifest(name: str, alias: str) -> str:
    return f"""schemaVersion: 1
name: {_yaml_string(name)}
title: {_yaml_string(_title(name))}
description: Flight package that publishes a share for downstream blueprints.

outputs:
  data:
    share: data

{_share_and_flight(name, alias)}"""


def _dive_manifest(name: str, alias: str, *, input_ref: str | None, share_url: str | None) -> str:
    if input_ref:
        producer, output = _parse_input_ref(input_ref)
        contract = f"""inputs:
  data:
    blueprint: {_yaml_string(producer)}
    output: {_yaml_string(output)}

"""
        required = "input: data"
    else:
        assert share_url is not None
        if not share_url.strip():
            raise ValidationError("--url must not be empty")
        contract = ""
        required = f"url: {json.dumps(share_url)}"
    description = (
        "Dive package that reads a declared input from another package."
        if input_ref else "Dive package that reads an existing MotherDuck share by URL."
    )
    return f"""schemaVersion: 1
name: {_yaml_string(name)}
title: {_yaml_string(_title(name))}
description: {description}

{contract}resources:
  dives:
    dashboard:
      title: {_yaml_string(_title(name))}
      source: src/dive.tsx
      requiredResources:
        - {required}
          alias: {_yaml_string(alias)}
      grants:
        organization: true
      targets:
        preview:
          title: {_yaml_string(f"{_title(name)}:${{target.branch}} (Preview)")}
          grants:
            organization: false
"""


def _parse_input_ref(input_ref: str) -> tuple[str, str]:
    producer, separator, output = input_ref.partition(".")
    if not separator or not SLUG.fullmatch(producer) or not output:
        raise ValidationError("--input must use BLUEPRINT.OUTPUT with a lowercase blueprint slug")
    return producer, output


def _required_database(
    root: Path,
    alias: str,
    *,
    input_ref: str | None,
    share_url: str | None,
) -> dict[str, str]:
    if share_url is not None:
        path = share_url.strip()
        if not path:
            raise ValidationError("--url must not be empty")
        return {"type": "share", "path": path, "alias": alias}

    assert input_ref is not None
    producer, output = _parse_input_ref(input_ref)

    project = Project(root)
    if producer not in project.all_blueprint_names():
        raise ValidationError(f"--input references missing blueprint {producer!r}")
    rendered_producer = project.render_all("prod", names=[producer])[0]
    rendered_output = rendered_producer.outputs.get(output)
    if rendered_output is None:
        raise ValidationError(f"--input references missing output {producer}.{output}")
    return {"type": "share", "shareName": str(rendered_output["name"]), "alias": alias}


def _guide_manifest(name: str) -> str:
    return f"""schemaVersion: 1
name: {_yaml_string(name)}
title: {_yaml_string(_title(name))}
description: Version-controlled Guide for agents and collaborators.

resources:
  guides:
    guide:
      title: {_yaml_string(_title(name))}
      topic: {_yaml_string(name)}
      description: Replace with a one-sentence summary of when to read this Guide.
      source: guide.md
      deploy: false
      targets:
        preview:
          title: {_yaml_string(f"{_title(name)}:${{target.branch}} (Preview)")}
"""


def _role_manifest(name: str) -> str:
    # MotherDuck role names allow letters, digits, and underscores, but package slugs use hyphens.
    # They must also start with a letter, which a package slug need not.
    role_name = name.replace("-", "_")
    if not role_name[0].isalpha():
        role_name = f"role_{role_name}"
    return f"""schemaVersion: 1
name: {_yaml_string(name)}
title: {_yaml_string(_title(name))}
description: Version-controlled MotherDuck role and membership assignments.

resources:
  roles:
    role:
      name: {_yaml_string(role_name)}
      includedRoles: []
      members: []
      mode: additive
      # Roles deploy only to production and need an admin deployment identity.
      # Set deploy: true after reviewing the members and the production identity.
      deploy: false
"""
