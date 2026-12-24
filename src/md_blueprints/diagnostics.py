from __future__ import annotations

import ast
import html
import os
import re
import sys
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import InvalidVersion, Version

from .deploy import required_databases_export, role_name_problem, strip_required_databases_export, users_missing_from
from .project import Project, RenderedBlueprint
from .schema import ValidationError

PACKAGE_ROOTS = ("flights", "dives", "guides", "roles", "projects", "blueprints")
SKIP_DIRS = {"node_modules", "__pycache__", "dist", "build"}
REDACT_MIN_LENGTH = 8
ENVIRONMENT_ERROR = re.compile(r"targets\.[\w-]+\.environment\b|github environment|environment must match|declare environment")


def legacy_context_blueprints(project: Project) -> list[str]:
    names = []
    for blueprint in project.blueprints:
        resources_node = blueprint.raw.get("resources")
        if isinstance(resources_node, dict) and resources_node.get("context"):
            names.append(blueprint.name)
    return names


def undiscovered_manifests(project: Project) -> list[str]:
    """blueprint.yml files below package roots that motherduck.yml include globs do not match."""
    include = project.manifest.get("include")
    roots = set(PACKAGE_ROOTS)
    for pattern in include if isinstance(include, list) else []:
        parts = Path(str(pattern)).parts
        if len(parts) > 1 and not any(char in parts[0] for char in "*?["):
            roots.add(parts[0])
    discovered = {blueprint.path.resolve() for blueprint in project.blueprints}
    found: list[str] = []
    for name in sorted(roots):
        base = project.root / name
        if not base.is_dir() or base.is_symlink():
            continue
        for directory, dirs, files in os.walk(base):
            dirs[:] = sorted(item for item in dirs if not item.startswith(".") and item not in SKIP_DIRS)
            path = Path(directory) / "blueprint.yml"
            if "blueprint.yml" in files and not path.is_symlink() and path.resolve() not in discovered:
                found.append(path.relative_to(project.root).as_posix())
    return sorted(found)


def misnamed_manifests(project: Project) -> list[str]:
    """Manifests named blueprint.yaml or with different letter case. Only blueprint.yml is discovered on
    case-sensitive filesystems such as Linux CI runners."""
    found: list[str] = []
    for name in PACKAGE_ROOTS:
        base = project.root / name
        if not base.is_dir() or base.is_symlink():
            continue
        for directory, dirs, files in os.walk(base):
            dirs[:] = sorted(item for item in dirs if not item.startswith(".") and item not in SKIP_DIRS)
            found.extend(
                (Path(directory) / item).relative_to(project.root).as_posix()
                for item in files
                if item.lower() in {"blueprint.yml", "blueprint.yaml"} and item != "blueprint.yml"
            )
    return sorted(found)


def role_name_warnings(project: Project) -> list[str]:
    """Role names MotherDuck refuses to create. plan stops on them; validate can say so without a token."""
    warnings: list[str] = []
    for blueprint in project.blueprints:
        roles = blueprint.raw.get("resources")
        roles = roles.get("roles") if isinstance(roles, dict) else None
        for key, role in (roles.items() if isinstance(roles, dict) else []):
            name = role.get("name") if isinstance(role, dict) else None
            if isinstance(name, str) and "${" not in name and (problem := role_name_problem(name)):
                path = blueprint.path.relative_to(project.root).as_posix()
                warnings.append(
                    f"{path}: roles.{key}.name {name!r} {problem}, so plan stops before creating it "
                    "unless the role already exists"
                )
    return warnings


def _imports_duckdb(source: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "duckdb" for alias in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "duckdb":
            return True
    return False


def _requirement_names(text: str) -> set[str] | None:
    """Lowercased package names, or None when the file includes others or uses options we do not follow."""
    names: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-"):
            return None
        names.add(re.split(r"[\s\[<>=!~;@]", line, maxsplit=1)[0].lower().replace("_", "-"))
    return names


# MotherDuck accepts DuckDB 1.4 and newer clients except 2.0.0, which cannot connect.
REFUSED_DUCKDB_VERSIONS = (Version("2.0.0"),)
# The duckdb version that the starter Flight, the scaffolds, and the action's Python backend pin.
FLIGHT_DUCKDB_VERSION = "2.0.1"


def _requirement_lines(text: str) -> list[str]:
    """Logical requirement lines: continuations joined, comments and per-requirement options such as --hash removed."""
    lines: list[str] = []
    pending = ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        lines.append(pending + line)
        pending = ""
    if pending:
        lines.append(pending)
    return [re.split(r"\s+--?[A-Za-z]", line.strip(), maxsplit=1)[0].strip() for line in lines]


def _refused_duckdb_pin(text: str) -> str | None:
    """The refused duckdb version a requirements file pins exactly, or None when it pins none."""
    for line in _requirement_lines(text):
        if not line or line.startswith("-"):
            continue
        try:
            requirement = Requirement(line)
        except InvalidRequirement:
            continue
        if requirement.name.lower().replace("_", "-") != "duckdb":
            continue
        for specifier in requirement.specifier:
            for refused in REFUSED_DUCKDB_VERSIONS:
                if specifier.operator == "===" and specifier.version == str(refused):
                    return str(refused)
                if specifier.operator != "==" or specifier.version.endswith(".*"):
                    continue
                try:
                    if Version(specifier.version) == refused:
                        return str(refused)
                except InvalidVersion:
                    continue
    return None


def flight_requirement_warnings(project: Project, rendered: list[RenderedBlueprint]) -> list[str]:
    """Flights whose requirements break their duckdb connection. MotherDuck installs only what requirements.txt lists."""
    duckdb_version = FLIGHT_DUCKDB_VERSION
    warnings: list[str] = []
    for blueprint in rendered:
        for key, flight in blueprint.flights.items():
            try:
                source = Path(str(flight["sourcePath"])).read_text(encoding="utf-8")
                requirements_path = Path(str(flight["requirementsPath"]))
                requirements = requirements_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError, KeyError):
                continue
            label = str(requirements_path).removeprefix(f"{project.root}/")
            if refused := _refused_duckdb_pin(requirements):
                warnings.append(
                    f"{label}: {blueprint.name}.flights.{key} pins duckdb {refused}, and MotherDuck refuses "
                    f"connections from DuckDB {refused} clients. Pin duckdb=={duckdb_version}"
                )
                continue
            names = _requirement_names(requirements)
            if names is None or "duckdb" in names or not _imports_duckdb(source):
                continue
            warnings.append(
                f"{label}: {blueprint.name}.flights.{key} imports duckdb, but its requirements do not list it. "
                "MotherDuck installs only the packages in requirements.txt, so the run fails with "
                f"\"No module named 'duckdb'\". Add duckdb=={duckdb_version}"
            )
    return warnings


def dive_source_warnings(project: Project, rendered: list[RenderedBlueprint]) -> list[str]:
    """REQUIRED_DATABASES problems that plan and deploy stop on, or that make the preview differ from MotherDuck."""
    warnings: list[str] = []
    for blueprint in rendered:
        for key, dive in blueprint.dives.items():
            if dive.get("deploy") is False:
                continue
            label = f"{dive['sourcePath']}".removeprefix(f"{project.root}/")
            try:
                source = Path(str(dive["sourcePath"])).read_text(encoding="utf-8")
                strip_required_databases_export(source)
                found = required_databases_export(source, statement_may_follow=True)
            except (OSError, UnicodeDecodeError):
                continue
            except ValidationError as exc:
                warnings.append(f"{label}: {exc}, so plan and deploy stop before any write for {blueprint.name}.{key}")
                continue
            if found is None or not isinstance(found[2], list):
                continue
            exported = sorted({str(item.get("alias")) for item in found[2] if isinstance(item, dict)})
            resources = dive.get("requiredResources")
            declared = sorted({
                str(item.get("alias")) for item in resources if isinstance(item, dict)
            } if isinstance(resources, list) else set())
            if exported != declared:
                warnings.append(
                    f"{label}: REQUIRED_DATABASES aliases ({', '.join(exported) or 'none'}) differ from "
                    f"requiredResources in {blueprint.name}.dives.{key} ({', '.join(declared) or 'none'}), so the "
                    "local preview and the deployed Dive see different databases; use the same aliases in both"
                )
    return warnings


def dive_access_warnings(target: str, rendered: list[RenderedBlueprint]) -> list[str]:
    """Compare declared readers only. External URLs and inherited access need a live check."""
    warnings: list[str] = []
    for blueprint in rendered:
        for key, dive in blueprint.dives.items():
            readers = dive.get("grants")
            mounts = dive.get("requiredResources")
            if dive.get("deploy") is False or not isinstance(readers, dict) or not isinstance(mounts, list):
                continue
            for mount in mounts:
                if not isinstance(mount, dict):
                    continue
                if "share" in mount:
                    share = blueprint.shares[str(mount["share"])]
                elif "input" in mount:
                    share = blueprint.inputs[str(mount["input"])]
                else:
                    continue
                if str(share["access"]).upper() != "RESTRICTED":
                    continue
                grants = share.get("grants", {})
                assert isinstance(grants, dict)
                missing: list[str] = []
                for kind, field in (("role", "roles"), ("user", "users")):
                    diff = users_missing_from(set(readers.get(field, [])), set(grants.get(field, [])))
                    missing.extend(f"{kind} {name}" for name in sorted(diff))
                if readers.get("organization"):
                    missing.append("the organization")
                if missing:
                    warnings.append(
                        f"{target}: {blueprint.name}.dives.{key} grants read to {', '.join(missing)}, "
                        f"but restricted share {share['name']!r} (alias {mount['alias']!r}) has no matching "
                        "grant in the manifest. Check inherited or external access, or narrow the Dive's audience."
                    )
    return warnings


def validation_warnings(
    project: Project, by_target: dict[str, list[RenderedBlueprint]] | None = None,
    *, targets: list[str] | None = None,
) -> list[str]:
    """Non-fatal findings shared by validate and doctor."""
    warnings = role_name_warnings(project)
    target = next((name for name in project.target_names() if name != "preview"), None)
    if target:
        rendered = by_target[target] if by_target and target in by_target else project.render_all(target)
        warnings.extend(dive_source_warnings(project, rendered))
        warnings.extend(flight_requirement_warnings(project, rendered))
    # Comparison targets may have been rendered only to check resource names.
    if by_target is not None:
        for name in targets or by_target:
            warnings.extend(dive_access_warnings(name, by_target[name]))
    legacy = legacy_context_blueprints(project)
    if legacy:
        warnings.append(
            "resources.context is supported for compatibility; prefer resources.guides in: " + ", ".join(legacy)
        )
    for relative in misnamed_manifests(project):
        warnings.append(
            f"{relative} is not read: Blueprints reads only files named exactly blueprint.yml, so this package "
            "is not validated or deployed in CI; rename the file to blueprint.yml"
        )
    for relative in undiscovered_manifests(project):
        top = relative.split("/", 1)[0]
        warnings.append(
            f"{relative} is not matched by the include patterns in motherduck.yml, so it is not validated or "
            f'deployed; add "{top}/**/blueprint.yml" to include'
        )
    return warnings


def report_error(error: Exception) -> None:
    message = str(error)
    for key, value in os.environ.items():
        # Short values such as TOKENIZERS_PARALLELISM=false are settings, not secrets; replacing them
        # would garble every "false" or "1" in the message.
        if len(value) >= REDACT_MIN_LENGTH and any(
            part in key.upper() for part in ("TOKEN", "PASSWORD", "SECRET", "API_KEY")
        ):
            message = message.replace(value, "[redacted]")
    lower = message.lower()
    # Add a hint only when the error carries none and clearly matches its cause. A bare word such as
    # "environment" in a path or variable name, or a local file permission error, gets no hint.
    has_next = "next:" in lower
    local_file_error = "[errno" in lower
    if not has_next and ENVIRONMENT_ERROR.search(lower):
        message += (
            "\nNext: check targets in motherduck.yml. The environment name must match GitHub Settings > "
            "Environments and the workflow job's environment. Set deployment.identity to the service account "
            "and deployment.tokenEnvVar to MOTHERDUCK_TOKEN."
        )
    if "failed to bind column reference" in lower:
        # Added even after a "Next:", because a failed Flight run's error always ends with one.
        if "flight" in lower:
            message += (
                "\nHint: DuckDB 2.0.1 can fail to plan a query that combines correlated subqueries, such as "
                "EXISTS or IN (SELECT ...), while the MotherDuck extension is loaded. Rewrite the subquery as a "
                "join, or pin duckdb==1.5.6 in the Flight's requirements.txt. See docs/setup-your-repository.md."
            )
        else:
            message += (
                "\nHint: DuckDB 2.0.1 can fail to plan a query that combines correlated subqueries while the "
                "MotherDuck extension is loaded. Report this error, with the command you ran, at "
                "https://github.com/motherduckdb/motherduck-blueprints/issues."
            )
    if has_next or local_file_error:
        pass
    elif any(text in lower for text in ("permission denied", "access denied", "insufficient privilege", "not authorized")):
        message += (
            "\nNext: check the service account's permissions on the required databases. "
            "Custom roles need admin. Builders can share Guides they own."
        )
    elif any(text in lower for text in ("invalid token", "expired token", "authentication failed", "unauthorized")):
        message += (
            "\nNext: replace MOTHERDUCK_TOKEN in the job's GitHub Environment with a valid "
            "service-account read/write token, then rerun the failed job."
        )
    print(f"Error: {message}", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with Path(summary).open("a", encoding="utf-8") as handle:
                handle.write(f"### Blueprints needs attention\n\n<pre>{html.escape(message)}</pre>\n\n")
        except OSError:
            print("Could not write the GitHub Actions summary; see the error above.", file=sys.stderr)
