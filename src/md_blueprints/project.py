from __future__ import annotations

import ast
import hashlib
import heapq
import os
import re
import subprocess
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, cast
from uuid import UUID

import yaml

from .schema import SchemaValidator, ValidationError, breaking_change, load_yaml, validate_required_cli_version
from .template import Template, as_text


DIVE_STATUSES = {"draft", "ready", "endorsed", "archived"}
GUIDE_ACCESS = {"user", "organization"}
ROLE_MODES = {"additive", "authoritative"}
SHARE_ACCESS = {"ORGANIZATION", "UNRESTRICTED", "RESTRICTED"}
SHARE_VISIBILITY = {"DISCOVERABLE", "HIDDEN"}
BRANCH_SLUG_MAX_LENGTH = 48
PACKAGE_ROOTS = ("flights", "dives", "guides", "roles", "projects", "blueprints")
# Resource group -> schema definition in blueprint.schema.json.
RESOURCE_DEFINITIONS = {
    "shares": "share",
    "flights": "flight",
    "dives": "dive",
    "context": "context",
    "guides": "guide",
    "roles": "role",
}


def github_flight_source(github: dict[str, object]) -> str:
    """Format the native owner/repo@commit[:folder] argument. Never deploy a moving ref."""
    repo = str(github["repository"])
    commit = str(github["commit"])
    path = str(github.get("path", ""))
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or {".", ".."}.intersection(repo.split("/")):
        raise ValidationError("github.repository must be owner/repository")
    if not re.fullmatch(r"[a-fA-F0-9]{40}", commit):
        raise ValidationError("github.commit must be a full 40-character Git commit SHA")
    if path and (
        path.strip() != path or any(part in {"", ".", ".."} for part in path.split("/"))
        or not path.isprintable() or "\\" in path
    ):
        raise ValidationError("github.path must be a relative folder without empty, . or .. segments")
    return f"{repo}@{commit.lower()}" + (f":{path}" if path else "")


class CommandError(Exception):
    pass


class AuthenticationError(Exception):
    """MotherDuck rejected the deployment token. Not a CommandError, so no caller downgrades it to a warning."""


def included_manifest_paths(root: Path, include: object) -> list[Path]:
    if not isinstance(include, list):
        raise ValidationError("$.include must be array")
    paths: set[Path] = set()
    for pattern in include:
        if not isinstance(pattern, str):
            raise ValidationError("Include patterns must be strings")
        if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            raise ValidationError(f"Include pattern must stay within the project root: {pattern}")
        for path in root.glob(pattern):
            paths.add(require_within(path, root, f"Included blueprint {path}"))
    return sorted(paths)


def branch_slug(branch: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", branch.lower())
    slug = re.sub(r"_+", "_", slug).strip("_")
    if len(slug) >= BRANCH_SLUG_MAX_LENGTH:
        # Plain truncation made long branches that differ only after the cut share
        # preview names. Hashing at exactly the limit too keeps every current slug
        # distinct from every legacy (truncated) slug that cleanup still reads.
        # Shorter slugs stay byte-for-byte unchanged for open previews.
        digest = hashlib.sha1(branch.encode("utf-8")).hexdigest()[:8]
        slug = slug[: BRANCH_SLUG_MAX_LENGTH - len(digest) - 1].rstrip("_") + "_" + digest
    if not slug and branch:
        # Branches without ASCII letters or digits used to share the slug "preview"; cleanup still reads it.
        return "preview_" + hashlib.sha1(branch.encode("utf-8")).hexdigest()[:8]
    return slug or "preview"


def legacy_branch_slug(branch: str) -> str:
    """Slug used before long slugs were hashed; only preview cleanup still reads it."""
    slug = re.sub(r"[^a-z0-9]+", "_", branch.lower())
    slug = re.sub(r"_+", "_", slug).strip("_")[:BRANCH_SLUG_MAX_LENGTH]
    return slug or "preview"


def contains_branch_marker(value: str, marker: str) -> bool:
    """Return whether ``marker`` appears in ``value`` as a whole delimited token.

    The marker must be the whole value or be bounded by non-alphanumeric characters
    (for example ``_``, ``-``, ``:``, ``/`` or spaces), so ``main`` does not match
    ``domain_data``.
    """
    if not marker:
        return False
    pattern = rf"(?<![A-Za-z0-9]){re.escape(marker)}(?![A-Za-z0-9])"
    return re.search(pattern, value) is not None


def deep_merge(left: object, right: object) -> object:
    if not isinstance(right, dict):
        return left

    merged: dict[str, object] = dict(left) if isinstance(left, dict) else {}
    for key, value in right.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


def run_command(
    argv: list[str],
    *,
    stdin_data: str | None = None,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> str:
    command_env = os.environ.copy()
    if env:
        command_env.update(env)
    completed = subprocess.run(
        argv,
        input=stdin_data,
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=str(cwd) if cwd else None,
        env=command_env,
        check=False,
    )
    if completed.returncode == 0:
        return completed.stdout

    stderr = completed.stderr.strip()
    raise CommandError(f"{' '.join(argv)} failed: {stderr}")

@dataclass(frozen=True)
class Blueprint:
    name: str
    title: str
    path: Path
    dir: Path
    raw: dict[str, object]


@dataclass
class RenderedBlueprint:
    name: str
    title: str
    description: str
    shares: dict[str, dict[str, object]]
    flights: dict[str, dict[str, object]]
    dives: dict[str, dict[str, object]]
    contexts: dict[str, dict[str, object]]
    guides: dict[str, dict[str, object]] = field(default_factory=dict)
    roles: dict[str, dict[str, object]] = field(default_factory=dict)
    inputs: dict[str, dict[str, object]] = field(default_factory=dict)
    outputs: dict[str, dict[str, object]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "shares": self.shares,
            "flights": self.flights,
            "dives": self.dives,
            "contexts": self.contexts,
            "guides": self.guides,
            "roles": self.roles,
            "inputs": self.inputs,
            "outputs": self.outputs,
        }

class _LazyVariables(dict[str, object]):
    """``var`` while variables render: a lookup renders the referenced variable on demand."""

    def __init__(self, names: dict[str, object], resolve: Callable[[str], object]) -> None:
        super().__init__(dict.fromkeys(names))  # keys serve membership checks and suggestions
        self._resolve = resolve

    def __getitem__(self, name: str) -> object:
        return self._resolve(name)


class Project:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()
        self.manifest_path = self.root / "motherduck.yml"
        if not self.manifest_path.is_file():
            parent = next((path for path in self.root.parents if (path / "motherduck.yml").is_file()), None)
            hint = (
                f" Run the command from the repository root {parent}, or pass --root {parent}."
                if parent else " Pass --root with the repository directory, or run md-blueprints init to create one."
            )
            raise ValidationError(f"motherduck.yml not found in {self.root}.{hint}")

        self.schema = SchemaValidator()
        manifest = load_yaml(self.manifest_path)
        if not isinstance(manifest, dict):
            raise ValidationError(f"{self.manifest_path} must be an object")
        self.manifest: dict[str, object] = manifest
        validate_required_cli_version(self.manifest.get("requiredCliVersion"), path=self.manifest_path)
        try:
            self.schema.validate(self.manifest, "motherduck-root.schema.json")
        except ValidationError as exc:
            raise ValidationError(f"motherduck.yml: {exc}") from exc
        self.blueprints = self._load_blueprints()
        self._blueprints_by_name = {blueprint.name: blueprint for blueprint in self.blueprints}
        self._validate_deployment_topology()
        self.dependencies, self.consumers = self._validate_contracts()
        self._topological_names = self._topological_sort()

    def validate(self, targets: list[str] | None = None, *, branch: str | None = None) -> bool:
        self.validated_targets(targets, branch=branch, allow_placeholder=True)
        return True

    def validated_targets(
        self, targets: list[str] | None = None, *, branch: str | None = None, allow_placeholder: bool = False,
    ) -> dict[str, list[RenderedBlueprint]]:
        """Render once per target for this validation and its caller, including comparison targets.

        A placeholder branch is safe only for offline validation. Never retain mutable
        render results across calls, where the branch or source files can change.
        """
        target_names = targets or self.target_names()
        if not self.blueprints:
            raise ValidationError(
                "No blueprints found from the include patterns in motherduck.yml.\nNext: create a package with "
                "make new-project NAME=<name> (md-blueprints new project <name>), or check the include patterns."
            )

        preview_branch = branch or ("feature/mock-test" if allow_placeholder else None)
        by_target: dict[str, list[RenderedBlueprint]] = {}

        def render(target: str) -> list[RenderedBlueprint]:
            if target not in by_target:
                by_target[target] = self.render_all(target, branch=preview_branch if target == "preview" else None)
            return by_target[target]

        for target in target_names:
            rendered_branch = preview_branch if target == "preview" else None
            rendered = render(target)
            self._validate_uniqueness(
                target, rendered, placeholder_branch=rendered_branch if target == "preview" and not branch else None,
            )
            self._validate_role_graph(rendered)
            for blueprint in rendered:
                try:
                    self._validate_rendered_blueprint(target, rendered_branch, blueprint)
                except ValidationError as exc:
                    path = self._blueprints_by_name[blueprint.name].path.relative_to(self.root).as_posix()
                    raise ValidationError(f"{path} (target {target}): {exc}") from exc
            self._validate_guide_reference_targets(rendered)
            if target == "preview":
                stable_target = self.preview_stable_target()
                self._validate_preview_separation(
                    rendered,
                    render(stable_target),
                    stable_target=stable_target,
                )

        if self.has_target("staging") and ({"staging", "prod"} & set(target_names)):
            self._validate_staging_share_separation(render("staging"), render("prod"))
        return by_target

    def render_all(
        self,
        target: str,
        *,
        branch: str | None = None,
        names: list[str] | None = None,
        slug_override: str | None = None,
    ) -> list[RenderedBlueprint]:
        """Render blueprints. ``slug_override`` replaces ``target.branch_slug`` (legacy cleanup only)."""
        selected = {blueprint.name for blueprint in self._select_blueprints(names)}
        # Inputs need their producers rendered first, but not the producers' other consumers.
        needed = self._graph_closure(selected, self.dependencies) if names else selected
        rendered: dict[str, RenderedBlueprint] = {}
        for name in self._topological_names:
            if name not in needed:
                continue
            blueprint = self._blueprints_by_name[name]
            rendered[name] = self._render_blueprint(
                blueprint,
                target,
                branch=branch,
                rendered_blueprints=rendered,
                slug_override=slug_override,
            )
        return [rendered[name] for name in self._topological_names if name in selected]

    def all_blueprint_names(self) -> list[str]:
        return list(self._topological_names)

    def target_names(self) -> list[str]:
        targets = self.manifest.get("targets")
        if not isinstance(targets, dict):
            return []
        return [str(name) for name in targets]

    def has_target(self, target: str) -> bool:
        return target in self.target_names()

    def preview_stable_target(self) -> str:
        return "staging" if self.has_target("staging") else "prod"

    def deployment_warnings(self) -> list[str]:
        warnings: list[str] = []
        for target in self.target_names():
            config = self.target_config(target)
            if not str(config.get("environment", "")).strip():
                warnings.append(
                    f"target {target!r} does not declare a GitHub Environment; repository-level deployment "
                    "secrets are deprecated"
                )
            deployment = config.get("deployment")
            identity = deployment.get("identity") if isinstance(deployment, dict) else None
            if not str(identity or "").strip():
                warnings.append(f"target {target!r} does not document deployment.identity")
            if (
                isinstance(deployment, dict)
                and str(deployment.get("tokenEnvVar", "MOTHERDUCK_TOKEN")) != "MOTHERDUCK_TOKEN"
            ):
                warnings.append(
                    f"target {target!r} uses deployment.tokenEnvVar other than MOTHERDUCK_TOKEN; generated "
                    "GitHub Environment workflows require the canonical secret name"
                )
        return warnings

    def deployment_blueprint_names(self, target: str, names: list[str] | None) -> list[str]:
        """Expand an explicit deployment selection according to target graph semantics."""
        selected = {blueprint.name for blueprint in self._select_blueprints(names)}
        if not names:
            return list(self._topological_names)

        # Every target redeploys the consumers of a changed package.
        expanded = self._graph_closure(selected, self.consumers)
        if target == "preview":
            # A branch preview starts empty, so it also needs the producers those packages read.
            # Other consumers of those producers are unchanged and stay out of the preview.
            expanded = self._graph_closure(expanded, self.dependencies)
        return [name for name in self._topological_names if name in expanded]

    @staticmethod
    def _graph_closure(start: set[str], edges: dict[str, set[str]]) -> set[str]:
        reached = set(start)
        queue = deque(sorted(start))
        while queue:
            for candidate in sorted(edges[queue.popleft()]):
                if candidate not in reached:
                    reached.add(candidate)
                    queue.append(candidate)
        return reached

    def changed_blueprints(
        self, *, base: str | None, head: str | None, warn: Callable[[str], None] | None = None,
    ) -> list[str]:
        all_names = self.all_blueprint_names()
        if not base or re.fullmatch(r"0+", base):
            return all_names

        revisions = f"{base}...{head or 'HEAD'}"
        try:
            # --no-renames lists a moved file under both paths, so the package it left is selected too.
            # -z prints paths verbatim; otherwise git quotes non-ASCII paths and they match no package.
            diff = run_command(["git", "-C", str(self.root), "diff", "--name-only", "--no-renames", "-z", revisions])
        except CommandError as exc:
            # Selecting everything is the safe fallback, but say why so a mistyped --base is noticed.
            if warn:
                reason = str(exc).split(" failed: ", 1)[-1].strip().removeprefix("fatal: ").splitlines()[0]
                warn(
                    f"could not compare {revisions} ({reason}); selecting every package. Check that both "
                    "revisions exist locally; in GitHub Actions, check out with fetch-depth: 0."
                )
            return all_names

        repo_files = [path for path in diff.split("\0") if path]
        if not repo_files:
            return []
        # git prints paths relative to the repository root, not to a motherduck.yml in a subdirectory.
        prefix = self._repository_prefix()
        changed_files = [file[len(prefix):] for file in repo_files if file.startswith(prefix)]
        if warn:
            for name in self._removed_blueprints(base, repo_files):
                warn(
                    f"package {name!r} was removed from the repository. Blueprints does not delete its deployed "
                    "Flights, Dives, Guides, shares, or roles, and a scheduled Flight keeps running. "
                    "See docs/repository-reference.md#retire-a-package."
                )

        global_patterns = [
            "motherduck.yml",
            "schemas/",
            "src/",
            "tools/",
            "scripts/",
            "templates/",
            "pyproject.toml",
            "action.yml",
        ]
        # Workflows live at the repository root even when motherduck.yml is in a subdirectory.
        workflow_patterns = [
            ".github/workflows/deploy_blueprints.yaml",
            ".github/workflows/cleanup_preview_blueprints.yaml",
        ]
        if any(
            file == pattern or file.startswith(pattern)
            for file in changed_files
            for pattern in global_patterns
        ) or any(file in workflow_patterns for file in repo_files):
            return all_names

        changed: list[str] = []
        for blueprint in self.blueprints:
            rel_dir = blueprint.dir.relative_to(self.root).as_posix()
            if any(file == rel_dir or file.startswith(f"{rel_dir}/") for file in changed_files):
                changed.append(blueprint.name)
        return sorted(set(changed))

    def _removed_blueprints(self, base: str, repo_files: list[str]) -> list[str]:
        """Names of packages whose manifest existed at ``base`` and is gone now. A moved package keeps its name."""
        prefix = self._repository_prefix()
        removed: set[str] = set()
        for file in repo_files:
            relative = Path(file[len(prefix):])
            if (
                not file.startswith(prefix) or relative.name != "blueprint.yml"
                or relative.parts[0] not in PACKAGE_ROOTS or (self.root / relative).exists()
            ):
                continue
            try:
                manifest = yaml.safe_load(run_command(["git", "-C", str(self.root), "show", f"{base}:{file}"]))
            except (CommandError, yaml.YAMLError):
                continue
            name = manifest.get("name") if isinstance(manifest, dict) else None
            if isinstance(name, str) and name not in self._blueprints_by_name:
                removed.add(name)
        return sorted(removed)

    def _repository_prefix(self) -> str:
        root = self.root.resolve()
        for parent in (root, *root.parents):
            if (parent / ".git").exists():
                prefix = root.relative_to(parent).as_posix()
                return "" if prefix == "." else f"{prefix}/"
        return ""

    def _relative(self, path: Path) -> str:
        """A repository-relative path for messages, so errors read the same locally and in CI."""
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return str(path)

    def target_config(self, target: str) -> dict[str, object]:
        targets = self.manifest.get("targets")
        target_config = targets.get(target) if isinstance(targets, dict) else None
        if isinstance(target_config, dict):
            return cast(dict[str, object], target_config)
        known = ", ".join(self.target_names()) or "none"
        hint = (
            " See docs/setup-your-repository.md#add-staging-optional to add it."
            if target == "staging"
            else f" Pass one of these to --target, or add targets.{target} to motherduck.yml."
        )
        raise ValidationError(f"Unknown target {target}; motherduck.yml declares: {known}.{hint}")

    def _validate_deployment_topology(self) -> None:
        if not self.has_target("preview") or not self.has_target("prod"):
            return
        preview_environment = str(self.target_config("preview").get("environment", "")).strip()
        production_environment = str(self.target_config("prod").get("environment", "")).strip()
        if self.has_target("staging"):
            staging_environment = str(self.target_config("staging").get("environment", "")).strip()
            if preview_environment and staging_environment and preview_environment != staging_environment:
                raise ValidationError(
                    "targets.preview.environment must match targets.staging.environment so previews use the "
                    "staging service account"
                )
            if staging_environment and production_environment and staging_environment == production_environment:
                raise ValidationError(
                    "targets.staging.environment must differ from targets.prod.environment so production "
                    "credentials are not exposed to staging jobs"
                )
        elif preview_environment and production_environment and preview_environment != production_environment:
            raise ValidationError(
                "without targets.staging, targets.preview.environment must match targets.prod.environment"
            )

    def _load_blueprints(self) -> list[Blueprint]:
        paths = included_manifest_paths(self.root, self.manifest.get("include"))

        blueprints: list[Blueprint] = []
        blueprint_paths: dict[str, Path] = {}
        for path in sorted(paths):
            raw = load_yaml(path)
            if not isinstance(raw, dict):
                raise ValidationError(f"{path} must be an object")
            try:
                self.schema.validate(raw, "blueprint.schema.json")
            except ValidationError as exc:
                raise ValidationError(f"{path.relative_to(self.root).as_posix()}: {exc}") from exc
            name = str(raw["name"])
            if name in blueprint_paths:
                raise ValidationError(
                    f"Duplicate blueprint name {name!r}: {self._relative(blueprint_paths[name])} and {self._relative(path)}"
                )
            blueprint_paths[name] = path
            self._validate_canonical_path(path, name, raw)
            blueprints.append(
                Blueprint(
                    name=name,
                    title=str(raw["title"]),
                    path=path,
                    dir=path.parent,
                    raw=raw,
                )
            )
        return blueprints

    def _validate_canonical_path(self, path: Path, name: str, raw: dict[str, object]) -> None:
        relative = path.relative_to(self.root)
        if not relative.parts:
            return
        root = relative.parts[0]
        if root not in {"flights", "dives", "guides", "roles", "projects"}:
            return
        if path.parent.name != name:
            raise ValidationError(
                f"Canonical blueprint path {relative} must use a parent directory matching name {name!r}"
            )

        resources = raw.get("resources")
        assert isinstance(resources, dict)
        populated = {str(key) for key, value in resources.items() if isinstance(value, dict) and value}
        allowed = {
            "flights": {"shares", "flights"},
            "dives": {"dives"},
            "guides": {"guides", "context"},
            "roles": {"roles"},
            "projects": {"shares", "flights", "dives", "guides", "context", "roles"},
        }[root]
        disallowed = populated - allowed
        if disallowed:
            raise ValidationError(
                f"Canonical {root}/ blueprint {name!r} cannot declare resource group(s): "
                f"{', '.join(sorted(disallowed))}"
            )
        required_groups = {
            "flights": {"flights"},
            "dives": {"dives"},
            "guides": {"guides", "context"},
            "roles": {"roles"},
            "projects": set(),
        }[root]
        if required_groups and not (populated & required_groups):
            expected = " or ".join(sorted(required_groups))
            raise ValidationError(f"Canonical {root}/ blueprint {name!r} must declare {expected} resources")

    def _validate_contracts(self) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
        dependencies: dict[str, set[str]] = {blueprint.name: set() for blueprint in self.blueprints}
        consumers: dict[str, set[str]] = {blueprint.name: set() for blueprint in self.blueprints}
        for blueprint in self.blueprints:
            outputs = blueprint.raw.get("outputs", {})
            if isinstance(outputs, dict):
                shares = nested_dict(blueprint.raw, "resources", "shares") or {}
                assert isinstance(shares, dict)
                for output_name, output_value in outputs.items():
                    assert isinstance(output_value, dict)
                    share_key = str(output_value["share"])
                    if share_key not in shares:
                        raise ValidationError(
                            f"blueprint {blueprint.name!r} output {output_name!r} references missing share {share_key!r}"
                        )

            inputs = blueprint.raw.get("inputs", {})
            if not isinstance(inputs, dict):
                continue
            for input_name, input_value in inputs.items():
                assert isinstance(input_value, dict)
                producer_name = str(input_value["blueprint"])
                output_name = str(input_value["output"])
                if producer_name == blueprint.name:
                    raise ValidationError(f"blueprint {blueprint.name!r} input {input_name!r} cannot reference itself")
                producer = self._blueprints_by_name.get(producer_name)
                if producer is None:
                    raise ValidationError(
                        f"blueprint {blueprint.name!r} input {input_name!r} references missing blueprint {producer_name!r}"
                    )
                producer_outputs = producer.raw.get("outputs", {})
                if not isinstance(producer_outputs, dict) or output_name not in producer_outputs:
                    raise ValidationError(
                        f"blueprint {blueprint.name!r} input {input_name!r} references missing output "
                        f"{producer_name}.{output_name}"
                    )
                dependencies[blueprint.name].add(producer_name)
                consumers[producer_name].add(blueprint.name)

            guides = nested_dict(blueprint.raw, "resources", "guides") or {}
            if not isinstance(guides, dict):
                continue
            for guide_key, guide_value in guides.items():
                if not isinstance(guide_value, dict):
                    continue
                # Target overrides can replace references, so check every variant the graph may deploy.
                variants = [guide_value.get("references", [])]
                guide_targets = guide_value.get("targets")
                if isinstance(guide_targets, dict):
                    variants.extend(
                        override["references"] for override in guide_targets.values()
                        if isinstance(override, dict) and "references" in override
                    )
                for index, reference in (
                    item for references in variants if isinstance(references, list) for item in enumerate(references)
                ):
                    if not isinstance(reference, dict):
                        continue
                    producer_name = str(reference.get("blueprint", blueprint.name))
                    resource_key = str(reference.get("resource", ""))
                    reference_type = str(reference.get("type", ""))
                    if not resource_key:
                        continue
                    producer = self._blueprints_by_name.get(producer_name)
                    if producer is None:
                        raise ValidationError(
                            f"guide {blueprint.name}.{guide_key} reference {index} uses missing blueprint "
                            f"{producer_name!r}"
                        )
                    group_name = {
                        "dive": "dives",
                        "flight": "flights",
                        "guide": "guides",
                    }.get(reference_type)
                    producer_resources = producer.raw.get("resources", {})
                    group = producer_resources.get(group_name, {}) if isinstance(producer_resources, dict) else {}
                    if group_name is None or not isinstance(group, dict) or resource_key not in group:
                        raise ValidationError(
                            f"guide {blueprint.name}.{guide_key} reference {index} uses missing "
                            f"{producer_name}.{reference_type}.{resource_key}"
                        )
                    if producer_name != blueprint.name:
                        dependencies[blueprint.name].add(producer_name)
                        consumers[producer_name].add(blueprint.name)
        return dependencies, consumers

    def _topological_sort(self) -> list[str]:
        indegree = {name: len(dependencies) for name, dependencies in self.dependencies.items()}
        ready = sorted(name for name, count in indegree.items() if count == 0)
        ordered: list[str] = []
        while ready:
            name = heapq.heappop(ready)
            ordered.append(name)
            for consumer in sorted(self.consumers[name]):
                indegree[consumer] -= 1
                if indegree[consumer] == 0:
                    heapq.heappush(ready, consumer)
        if len(ordered) != len(self.blueprints):
            cycle = self._find_dependency_cycle()
            raise ValidationError(f"Blueprint dependency cycle: {' -> '.join(cycle)}")
        return ordered

    def _find_dependency_cycle(self) -> list[str]:
        visiting: list[str] = []
        visited: set[str] = set()

        def visit(name: str) -> list[str] | None:
            if name in visiting:
                index = visiting.index(name)
                return visiting[index:] + [name]
            if name in visited:
                return None
            visiting.append(name)
            for dependency in sorted(self.dependencies[name]):
                cycle = visit(dependency)
                if cycle:
                    return cycle
            visiting.pop()
            visited.add(name)
            return None

        for name in sorted(self.dependencies):
            cycle = visit(name)
            if cycle:
                return cycle
        return []

    def _select_blueprints(self, names: list[str] | None) -> list[Blueprint]:
        if not names:
            return self.blueprints

        wanted = set(names)
        selected = [blueprint for blueprint in self.blueprints if blueprint.name in wanted]
        missing = wanted - {blueprint.name for blueprint in selected}
        if missing:
            known = ", ".join(sorted(blueprint.name for blueprint in self.blueprints)) or "none"
            raise ValidationError(
                f"Unknown blueprint(s): {', '.join(sorted(missing))}; known blueprints: {known}"
            )
        return selected

    def _render_blueprint(
        self,
        blueprint: Blueprint,
        target: str,
        *,
        branch: str | None = None,
        rendered_blueprints: dict[str, RenderedBlueprint],
        slug_override: str | None = None,
    ) -> RenderedBlueprint:
        target_settings = self.target_config(target)
        if target == "preview" and not branch:
            raise ValidationError(
                "Preview target requires --branch, because preview resources are named after the branch.\n"
                "Next: add --branch <branch-name>, for example --branch my-change, or select a stable target "
                "such as --target prod."
            )

        rendered_inputs: dict[str, dict[str, object]] = {}
        raw_inputs = blueprint.raw.get("inputs", {})
        if isinstance(raw_inputs, dict):
            for input_name, input_value in raw_inputs.items():
                assert isinstance(input_value, dict)
                producer_name = str(input_value["blueprint"])
                output_name = str(input_value["output"])
                producer_output = rendered_blueprints[producer_name].outputs[output_name]
                rendered_inputs[str(input_name)] = {
                    **producer_output,
                    "blueprint": producer_name,
                    "output": output_name,
                }

        context: dict[str, object] = {
            "repository": self.manifest["repository"],
            "target": {
                "name": target,
                "branch": branch or "",
                "branch_slug": slug_override if slug_override is not None else branch_slug(branch or ""),
            },
            "var": {},
            "resources": {"shares": {}, "roles": {}},
            "inputs": rendered_inputs,
        }

        self._check_override_targets(blueprint.raw.get("targets"), f"{self._relative(blueprint.path)}: targets")
        raw_variables: dict[str, object] = {}
        raw_variables.update(self._extract_variable_values(self.manifest.get("variables", {})))
        raw_variables.update(self._extract_variable_values(target_settings.get("variables", {})))
        raw_variables.update(self._extract_variable_values(blueprint.raw.get("variables", {})))
        raw_variables.update(
            self._extract_variable_values(
                nested_dict(blueprint.raw, "targets", target, "variables") or {}
            )
        )
        try:
            context["var"] = self._render_variables(raw_variables, context)
        except ValidationError as exc:
            raise ValidationError(
                f"{self._relative(blueprint.path)}: variables for target {target!r}: {exc}"
            ) from exc

        resources_node = blueprint.raw["resources"]
        if not isinstance(resources_node, dict):
            raise ValidationError(f"{self._relative(blueprint.path)}: resources must be an object")

        roles = self._render_resources(
            resources_node.get("roles", {}), target, context, blueprint=blueprint, group="roles"
        )
        for role in roles.values():
            role.setdefault("includedRoles", [])
            role.setdefault("members", [])
            role.setdefault("mode", "additive")
            role["deploy"] = role.get("deploy", target != "preview")
            if target == "preview":
                role["deploy"] = False
        context_resources = context["resources"]
        assert isinstance(context_resources, dict)
        context_roles = context_resources["roles"]
        assert isinstance(context_roles, dict)
        context_roles.update(roles)

        shares = self._render_resources(
            resources_node.get("shares", {}), target, context, blueprint=blueprint, group="shares"
        )
        for share in shares.values():
            share.setdefault("access", "ORGANIZATION")
            share.setdefault("visibility", "DISCOVERABLE")
            grants = share.get("grants", {})
            if isinstance(grants, dict):
                grants.setdefault("roles", [])
                grants.setdefault("users", [])
                grants.setdefault("mode", "additive")
        context_shares = context_resources["shares"]
        assert isinstance(context_shares, dict)
        for key, value in shares.items():
            context_shares[key] = value

        flights = self._render_resources(
            resources_node.get("flights", {}), target, context, blueprint=blueprint, group="flights"
        )
        for key, flight in flights.items():
            github = flight.get("github")
            if isinstance(github, dict):
                # Reject conflicting declarations before adding local-file defaults.
                conflicts = {
                    "source", "requirements", "chart", "config", "secrets", "accessTokenName",
                    "instanceType", "maxRuntimeSec", "scheduleCron", "manageSchedule",
                }.intersection(flight)
                if conflicts:
                    raise ValidationError(
                        f"{blueprint.name}.flights.{key}.github cannot be combined with {', '.join(sorted(conflicts))}"
                    )
                try:
                    github_flight_source(github)
                except ValidationError as exc:
                    raise ValidationError(f"{blueprint.name}.flights.{key} for {target}: {exc}") from exc
                if target == "preview":
                    github["includeSchedule"] = False
            else:
                flight["sourcePath"] = str(
                    require_within(
                        blueprint.dir / str(flight["source"]),
                        blueprint.dir,
                        f"Flight source for {blueprint.name}",
                    )
                )
                flight["requirementsPath"] = str(
                    require_within(
                        blueprint.dir / str(flight["requirements"]),
                        blueprint.dir,
                        f"Flight requirements for {blueprint.name}",
                    )
                )
                if flight.get("chart"):
                    flight["chartPath"] = str(
                        require_within(
                            blueprint.dir / str(flight["chart"]),
                            blueprint.dir,
                            f"Flight chart for {blueprint.name}",
                        )
                    )
                policies = target_settings.get("policies", {})
                if target == "preview" and isinstance(policies, dict) and policies.get("disableSchedules") is True:
                    flight["scheduleCron"] = ""
                config = flight.get("config", {})
                flight["config"] = {
                    str(key): config_value(value) for key, value in (config if isinstance(config, dict) else {}).items()
                }
                flight.setdefault("secrets", [])
                flight.setdefault("accessTokenName", "")
                flight.setdefault("scheduleCron", "")
                if "maxRuntimeSec" in flight:
                    flight["maxRuntimeSec"] = int(str(flight["maxRuntimeSec"]))  # validated by _render_resources
            flight["runOnDeploy"] = flight.get("runOnDeploy", False)
            flight["waitForRun"] = flight.get("waitForRun", False)
            grants = flight.get("grants")
            if isinstance(grants, dict):
                grants.setdefault("roles", [])
                grants.setdefault("users", [])
                grants.setdefault("organization", False)
                grants.setdefault("mode", "additive")

        dives = self._render_resources(
            resources_node.get("dives", {}), target, context, blueprint=blueprint, group="dives"
        )
        for dive in dives.values():
            dive["sourcePath"] = str(
                require_within(
                    blueprint.dir / str(dive["source"]),
                    blueprint.dir,
                    f"Dive source for {blueprint.name}",
                )
            )
            dive.setdefault("description", "")
            if target == "preview":
                dive.setdefault("status", "draft")
            grants = dive.get("grants")
            if isinstance(grants, dict):
                grants.setdefault("roles", [])
                grants.setdefault("users", [])
                grants.setdefault("organization", False)
                grants.setdefault("mode", "additive")

        contexts = self._render_resources(
            resources_node.get("context", {}), target, context, blueprint=blueprint, group="context"
        )
        for ctx in contexts.values():
            ctx["sourcePath"] = str(
                require_within(
                    blueprint.dir / str(ctx["source"]),
                    blueprint.dir,
                    f"Context source for {blueprint.name}",
                )
            )
            ctx["deploy"] = ctx.get("deploy", False)

        guides = self._render_resources(
            resources_node.get("guides", {}), target, context, blueprint=blueprint, group="guides"
        )
        for guide in guides.values():
            guide["sourcePath"] = str(
                require_within(
                    blueprint.dir / str(guide["source"]),
                    blueprint.dir,
                    f"Guide source for {blueprint.name}",
                )
            )
            guide.setdefault("topic", "")
            guide.setdefault("description", "")
            guide.setdefault("access", "user")
            grants = guide.get("grants")
            if isinstance(grants, dict):
                grants.setdefault("roles", [])
                grants.setdefault("users", [])
                grants.setdefault("mode", "additive")
            guide.setdefault("references", [])
            guide.setdefault("cleanup", True)
            guide["deploy"] = guide.get("deploy", False)

        outputs: dict[str, dict[str, object]] = {}
        raw_outputs = blueprint.raw.get("outputs", {})
        if isinstance(raw_outputs, dict):
            for output_name, output_value in raw_outputs.items():
                assert isinstance(output_value, dict)
                share_key = str(output_value["share"])
                outputs[str(output_name)] = {"share": share_key, **shares[share_key]}

        try:
            rendered_title = str(Template.render(blueprint.title, context))
            rendered_description = str(Template.render(blueprint.raw.get("description", ""), context))
        except ValidationError as exc:
            raise ValidationError(f"{self._relative(blueprint.path)}: title/description for target {target!r}: {exc}") from exc

        return RenderedBlueprint(
            name=blueprint.name,
            title=rendered_title,
            description=rendered_description,
            shares=shares,
            flights=flights,
            dives=dives,
            contexts=contexts,
            guides=guides,
            roles=roles,
            inputs=rendered_inputs,
            outputs=outputs,
        )

    def _render_resources(
        self,
        resources: object,
        target: str,
        context: dict[str, object],
        *,
        blueprint: Blueprint | None = None,
        group: str | None = None,
    ) -> dict[str, dict[str, object]]:
        if not resources:
            return {}
        location = f"{self._relative(blueprint.path)}: " if blueprint is not None else ""
        if not isinstance(resources, dict):
            raise ValidationError(f"{location}resources.{group or '<group>'} entries must be objects")

        rendered: dict[str, dict[str, object]] = {}
        for key, raw_value in resources.items():
            label = f"resources.{group}.{key}" if group else f"resources.{key}"
            if not isinstance(raw_value, dict):
                raise ValidationError(f"{location}{label} must be an object")
            self._check_override_targets(raw_value.get("targets"), f"{location}{label}.targets")
            base = {field: value for field, value in raw_value.items() if field != "targets"}
            target_value = nested_dict(raw_value, "targets", target) or {}
            merged = deep_merge(base, target_value)
            try:
                rendered_value = Template.render(merged, context)
            except ValidationError as exc:
                raise ValidationError(f"{location}{label} for target {target!r}: {exc}") from exc
            if not isinstance(rendered_value, dict):
                raise ValidationError(f"{location}{label} must render to an object")
            definition = RESOURCE_DEFINITIONS.get(group or "")
            if definition is not None:
                self._validate_rendered_resource(rendered_value, definition, label, location, target)
            rendered[str(key)] = rendered_value
        return rendered

    def _check_override_targets(self, targets: object, label: str) -> None:
        """Overrides for an unknown target are never applied, so a typo would silently drop them (and any bound id)."""
        if not isinstance(targets, dict):
            return
        # Scaffolds add staging overrides before a repository enables staging.
        known = {*self.target_names(), "preview", "staging", "prod"}
        unknown = sorted(str(name) for name in targets if name not in known)
        if unknown:
            raise ValidationError(
                f"{label} names unknown target(s) {', '.join(unknown)}; motherduck.yml declares: "
                + ", ".join(self.target_names()) + "." + breaking_change("unknown-target-override")
            )

    def _validate_rendered_resource(
        self,
        resource: dict[str, object],
        definition: str,
        label: str,
        location: str,
        target: str,
    ) -> None:
        """Check the merged and rendered resource, including ``targets.<target>`` overrides.

        Overrides are free-form in the raw schema, so without this check a typo or
        a wrong type in a target override would reach deployment unnoticed.
        """
        runtime = resource.get("maxRuntimeSec")
        if isinstance(runtime, str) and runtime.strip().isdecimal():
            # Templated values render as strings; keep accepting whole numbers.
            resource["maxRuntimeSec"] = int(runtime.strip())
        for name, spec in self.schema.definition_properties("blueprint.schema.json", definition).items():
            value = resource.get(name)
            if isinstance(spec, dict) and spec.get("type") == "boolean" and isinstance(value, str):
                # Templated booleans render as strings; convert only exact true/false.
                if value.strip().lower() in {"true", "false"}:
                    resource[name] = value.strip().lower() == "true"
        try:
            self.schema.validate_definition(resource, "blueprint.schema.json", definition, path=label)
        except ValidationError as exc:
            raise ValidationError(
                f"{location}{label} is invalid for target {target!r} after applying targets.{target} "
                f"overrides and templates: {exc}"
            ) from exc
        # MotherDuck returns lowercase, hyphenated ids, and every later comparison is textual.
        if resource.get("id"):
            resource["id"] = str(UUID(str(resource["id"])))
        references = resource.get("references")
        for reference in references if isinstance(references, list) else []:
            if isinstance(reference, dict) and reference.get("uuid"):
                reference["uuid"] = str(UUID(str(reference["uuid"])))

    def _extract_variable_values(self, variables: object) -> dict[str, object]:
        if not isinstance(variables, dict):
            return {}
        values: dict[str, object] = {}
        for key, value in variables.items():
            if isinstance(value, dict) and "default" in value:
                values[str(key)] = value["default"]
            else:
                values[str(key)] = value
        return values

    def _render_variables(self, variables: dict[str, object], context: dict[str, object]) -> dict[str, str]:
        """Render each variable once, resolving the variables it references first."""
        resolved: dict[str, object] = {}
        resolving: list[str] = []

        def resolve(name: str) -> object:
            if name in resolved:
                return resolved[name]
            if name in resolving:
                cycle = sorted(set(resolving[resolving.index(name):]))
                raise ValidationError(
                    "variables reference each other in a cycle: " + ", ".join(cycle) + "."
                    + breaking_change("variable-cycle")
                )
            resolving.append(name)
            resolved[name] = Template.render(variables[name], context)
            resolving.pop()
            return resolved[name]

        context["var"] = _LazyVariables(variables, resolve)
        return stringify_map({name: resolve(name) for name in variables})

    def _validate_uniqueness(
        self, target: str, rendered_blueprints: list[RenderedBlueprint], *, placeholder_branch: str | None = None,
    ) -> None:
        checks: dict[str, list[tuple[object, str]]] = {
            "Flight name": [
                (flight.get("id", flight["name"]), f"{bp.name}.flights.{key}")
                for bp in rendered_blueprints for key, flight in bp.flights.items()
                if flight.get("deploy") is not False
            ],
            "Dive title": [
                (dive.get("id", dive["title"]), f"{bp.name}.dives.{key}")
                for bp in rendered_blueprints for key, dive in bp.dives.items()
                if dive.get("deploy") is not False
            ],
            "Share name": [
                (share["name"], f"{bp.name}.shares.{key}") for bp in rendered_blueprints for key, share in bp.shares.items()
            ],
            "Role name": [
                (role["name"], f"{bp.name}.roles.{key}") for bp in rendered_blueprints for key, role in bp.roles.items()
            ],
            "Guide topic/title": [
                (guide.get("id", f"{guide.get('topic', '')}\0{guide['title']}"), f"{bp.name}.guides.{key}")
                for bp in rendered_blueprints
                for key, guide in bp.guides.items()
                if guide.get("deploy")
            ],
        }
        problems: list[str] = []
        # A resource without an id is found by name, so it would also update a bound resource with that name.
        named: dict[str, list[tuple[object, str, bool]]] = {
            "Flight name": [
                (flight["name"], f"{bp.name}.flights.{key}", bool(flight.get("id")))
                for bp in rendered_blueprints for key, flight in bp.flights.items() if flight.get("deploy") is not False
            ],
            "Dive title": [
                (dive["title"], f"{bp.name}.dives.{key}", bool(dive.get("id")))
                for bp in rendered_blueprints for key, dive in bp.dives.items() if dive.get("deploy") is not False
            ],
            "Guide topic/title": [
                (f"{guide.get('topic', '')}\0{guide['title']}", f"{bp.name}.guides.{key}", bool(guide.get("id")))
                for bp in rendered_blueprints for key, guide in bp.guides.items() if guide.get("deploy")
            ],
        }
        for label, entries in named.items():
            for name in sorted({str(name) for name, _, bound in entries if bound}):
                users = [(owner, bound) for value, owner, bound in entries if str(value) == name]
                if not all(bound for _, bound in users):
                    problems.append(
                        f"- {label} {name.replace(chr(0), ' / ')!r} is used by "
                        f"{' and '.join(owner for owner, _ in users)}, but only "
                        f"{' and '.join(owner for owner, bound in users if bound)} sets an id"
                        + breaking_change("name-shared-with-bound-resource")
                    )
        for label, values in checks.items():
            owners: dict[str, list[str]] = {}
            for value, owner in values:
                owners.setdefault(str(value), []).append(owner)
            problems.extend(
                f"- {label} {value.replace(chr(0), ' / ')!r} is used by {' and '.join(users)}"
                for value, users in sorted(owners.items()) if len(users) > 1
            )
        if problems:
            note = (
                f"\nPreview names are rendered with the placeholder branch {placeholder_branch}; "
                "use ${target.branch} or ${target.branch_slug} to keep them branch-specific."
                if placeholder_branch else ""
            )
            raise ValidationError(
                f"Duplicate names in target {target}:\n" + "\n".join(problems)
                + "\nNext: give each resource its own name, for example by including the package name." + note
            )

    def _validate_role_graph(self, rendered_blueprints: list[RenderedBlueprint]) -> None:
        # Role names are compared in lowercase, as MotherDuck stores them.
        managed_names = {
            str(role["name"]).lower()
            for blueprint in rendered_blueprints
            for role in blueprint.roles.values()
        }
        dependencies: dict[str, set[str]] = {name: set() for name in managed_names}
        for blueprint in rendered_blueprints:
            for role in blueprint.roles.values():
                name = str(role["name"]).lower()
                included = role.get("includedRoles", [])
                if not isinstance(included, list):
                    continue
                for value in included:
                    included_name = str(value).lower()
                    if included_name == name:
                        raise ValidationError(f"Role {name!r} cannot include itself")
                    if included_name in managed_names:
                        dependencies[name].add(included_name)

        remaining = {name: set(values) for name, values in dependencies.items()}
        while remaining:
            ready = [name for name, values in remaining.items() if not values]
            if not ready:
                cycle = ", ".join(sorted(remaining))
                raise ValidationError(f"Role dependency cycle: {cycle}")
            for name in ready:
                remaining.pop(name)
            for values in remaining.values():
                values.difference_update(ready)

    def _validate_rendered_blueprint(
        self,
        target: str,
        branch: str | None,
        blueprint: RenderedBlueprint,
    ) -> None:
        for group in (blueprint.flights, blueprint.dives, blueprint.guides):
            for key, resource in group.items():
                resource_id = resource.get("id")
                if resource_id is not None:
                    try:
                        UUID(str(resource_id))
                    except ValueError as exc:
                        raise ValidationError(f"{blueprint.name}.{key}.id must be a UUID") from exc
                    if target == "preview":
                        raise ValidationError(f"preview resource {blueprint.name}.{key} must not use an adopted id")
                if "deploy" in resource and not isinstance(resource["deploy"], bool):
                    raise ValidationError(f"{blueprint.name}.{key}.deploy must be boolean")
                if "owner" in resource and (not isinstance(resource["owner"], str) or not resource["owner"]):
                    raise ValidationError(f"{blueprint.name}.{key}.owner must be a nonempty string")
                if resource.get("owner") and not resource.get("id"):
                    raise ValidationError(f"{blueprint.name}.{key}.owner requires an explicit id")
        rendered_branch_slug = branch_slug(branch or "")
        target_settings = self.manifest.get("targets", {})
        target_policies = nested_dict(target_settings, target, "policies") or {}

        for key, share in blueprint.shares.items():
            for required_field in ["name", "database"]:
                require_nonempty(share.get(required_field), f"shares.{key}.{required_field}")
            access = str(share.get("access", "ORGANIZATION")).upper()
            visibility = str(share.get("visibility", "DISCOVERABLE")).upper()
            if access not in SHARE_ACCESS:
                raise ValidationError(
                    f"shares.{key}.access must be one of {', '.join(sorted(SHARE_ACCESS))}; "
                    f"got {share.get('access')!r}"
                )
            if visibility not in SHARE_VISIBILITY:
                raise ValidationError(
                    f"shares.{key}.visibility must be one of {', '.join(sorted(SHARE_VISIBILITY))}; "
                    f"got {share.get('visibility')!r}"
                )
            if visibility == "HIDDEN" and access != "RESTRICTED":
                raise ValidationError(f"hidden share {blueprint.name}.{key} must use RESTRICTED access")
            include_pattern = share.get("includePattern")
            if include_pattern is not None and not isinstance(include_pattern, list):
                raise ValidationError(f"shares.{key}.includePattern must be an array or null")
            self._validate_grants(share.get("grants"), f"shares.{key}.grants")
            if (
                target == "preview"
                and isinstance(target_policies, dict)
                and target_policies.get("requireBranchSlugInDataResources")
            ):
                if not contains_branch_marker(str(share["name"]), rendered_branch_slug):
                    raise ValidationError(
                        f"preview share {blueprint.name}.{key} must include branch slug {rendered_branch_slug} "
                        "as a whole token delimited by _ or another non-alphanumeric character"
                    )
                if share.get("dropDatabase", False) and not contains_branch_marker(
                    str(share["database"]), rendered_branch_slug
                ):
                    raise ValidationError(
                        f"preview database {blueprint.name}.{key} must include branch slug {rendered_branch_slug} "
                        "as a whole token delimited by _ or another non-alphanumeric character"
                    )

        for key, flight in blueprint.flights.items():
            if "manageSchedule" in flight and not isinstance(flight["manageSchedule"], bool):
                raise ValidationError(f"flights.{key}.manageSchedule must be boolean")
            require_nonempty(flight.get("name"), f"flights.{key}.name")
            if "github" not in flight:
                require_file(Path(str(flight["sourcePath"])))
                require_text_file(Path(str(flight["requirementsPath"])))
                if flight.get("chartPath"):
                    require_text_file(Path(str(flight["chartPath"])))
                validate_python(Path(str(flight["sourcePath"])))
            schedule = str(flight.get("scheduleCron", ""))
            if schedule and (problem := cron_problem(schedule)):
                entry = (
                    "schedule-cron-zero-step" if problem.endswith(ZERO_STEP_PROBLEM)
                    else "schedule-cron-never-runs" if problem.endswith((DESCENDING_RANGE_PROBLEM, NEVER_RUNS_PROBLEM))
                    else "schedule-cron-fields"
                )
                raise ValidationError(
                    f"flights.{key}.scheduleCron {schedule!r} is not a valid 5-field UTC cron expression: {problem}."
                    + breaking_change(entry)
                )
            if (
                target == "preview"
                and isinstance(target_policies, dict)
                and target_policies.get("disableSchedules")
                and schedule
            ):
                raise ValidationError(f"preview flight {blueprint.name}.{key} must render with schedule disabled")
            if (
                target == "preview"
                and not includes_branch_scope(str(flight["name"]), branch)
            ):
                raise ValidationError(
                    f"preview Flight {blueprint.name}.{key} must include branch name or slug {rendered_branch_slug}"
                )
            max_runtime = flight.get("maxRuntimeSec")
            if max_runtime is not None and (not isinstance(max_runtime, int) or isinstance(max_runtime, bool) or max_runtime < 0):
                raise ValidationError(f"flights.{key}.maxRuntimeSec must be a non-negative integer")
            self._validate_grants(flight.get("grants"), f"flights.{key}.grants")
            grants = flight.get("grants")
            if isinstance(grants, dict) and not isinstance(grants.get("organization", False), bool):
                raise ValidationError(f"flights.{key}.grants.organization must be boolean")

        for key, dive in blueprint.dives.items():
            for required_field in ["title", "sourcePath"]:
                require_nonempty(dive.get(required_field), f"dives.{key}.{required_field}")
            require_text_file(Path(str(dive["sourcePath"])))
            required_resources = dive.get("requiredResources")
            status = dive.get("status")
            if status is not None and status not in DIVE_STATUSES:
                raise ValidationError(
                    f"dives.{key}.status must be one of {', '.join(sorted(DIVE_STATUSES))}"
                )
            if target == "preview" and status != "draft":
                raise ValidationError(f"preview Dive {blueprint.name}.{key} must use draft status")
            if (
                target == "preview"
                and not includes_branch_scope(str(dive["title"]), branch)
            ):
                raise ValidationError(
                    f"preview Dive {blueprint.name}.{key} must include branch name or slug {rendered_branch_slug}"
                )
            if not isinstance(required_resources, list):
                raise ValidationError(f"dives.{key}.requiredResources must be an array")
            self._validate_grants(dive.get("grants"), f"dives.{key}.grants")
            grants = dive.get("grants")
            if isinstance(grants, dict) and not isinstance(grants.get("organization", False), bool):
                raise ValidationError(f"dives.{key}.grants.organization must be boolean")

            aliases: set[str] = set()
            for index, resource in enumerate(required_resources):
                if not isinstance(resource, dict):
                    raise ValidationError(f"dives.{key}.requiredResources[{index}] must be an object")
                require_nonempty(resource.get("alias"), f"dives.{key}.requiredResources[{index}].alias")
                alias = str(resource["alias"])
                if alias in aliases:
                    raise ValidationError(f"dives.{key}.requiredResources has duplicate alias {alias!r}")
                aliases.add(alias)
                selectors = [key for key in ("share", "url", "input") if str(resource.get(key, ""))]
                if len(selectors) != 1:
                    raise ValidationError(
                        f"dives.{key}.requiredResources[{index}] must set exactly one of share, url, or input"
                    )
                if resource.get("share"):
                    if str(resource["share"]) not in blueprint.shares:
                        raise ValidationError(
                            f"dives.{key}.requiredResources[{index}] references missing share {resource['share']}"
                        )
                elif resource.get("input") and str(resource["input"]) not in blueprint.inputs:
                    raise ValidationError(
                        f"dives.{key}.requiredResources[{index}] references missing input {resource['input']}"
                    )

        for key, ctx in blueprint.contexts.items():
            require_file(Path(str(ctx["sourcePath"])))
            if ctx.get("deploy"):
                raise ValidationError(
                    f"context resource {blueprint.name}.{key} cannot deploy: resources.context is deprecated and "
                    "validation-only. Next: move it to resources.guides and set deploy: true there"
                )

        for key, guide in blueprint.guides.items():
            require_nonempty(guide.get("sourcePath"), f"guides.{key}.sourcePath")
            if guide.get("deploy"):
                require_nonempty(guide.get("title"), f"guides.{key}.title")
            require_file(Path(str(guide["sourcePath"])))
            content = read_utf8(Path(str(guide["sourcePath"])))
            if not content:
                raise ValidationError(f"guides.{key}.source must not be empty")
            if len(content.encode("utf-8")) > 1024 * 1024:
                raise ValidationError(f"guides.{key}.source must be at most 1048576 UTF-8 bytes")
            access = str(guide.get("access", "user"))
            if access not in GUIDE_ACCESS:
                raise ValidationError(f"guides.{key}.access must be one of {', '.join(sorted(GUIDE_ACCESS))}")
            self._validate_grants(guide.get("grants"), f"guides.{key}.grants")
            if target == "preview" and guide.get("deploy"):
                if guide.get("id"):
                    raise ValidationError(f"preview Guide {blueprint.name}.{key} must not use a production id")
                if not (
                    includes_branch_scope(str(guide["title"]), branch)
                    or includes_branch_scope(str(guide.get("topic", "")), branch)
                ):
                    raise ValidationError(
                        f"preview Guide {blueprint.name}.{key} title or topic must include branch name or slug "
                        f"{rendered_branch_slug}"
                    )
            self._validate_guide_references(blueprint, key, guide.get("references"))
        self._validate_guide_reference_cycles(blueprint)

        for key, role in blueprint.roles.items():
            require_nonempty(role.get("name"), f"roles.{key}.name")
            mode = str(role.get("mode", "additive"))
            if mode not in ROLE_MODES:
                raise ValidationError(f"roles.{key}.mode must be one of {', '.join(sorted(ROLE_MODES))}")
            if str(role["name"]).lower() in {"admin", "builder", "explorer"}:
                raise ValidationError(f"roles.{key}.name uses reserved preset role {role['name']!r}")
            if target == "preview" and role.get("deploy"):
                raise ValidationError(f"preview role {blueprint.name}.{key} cannot deploy")

    def _validate_preview_separation(
        self,
        preview_blueprints: list[RenderedBlueprint],
        stable_blueprints: list[RenderedBlueprint],
        *,
        stable_target: str,
    ) -> None:
        stable_label = "production" if stable_target == "prod" else stable_target
        stable = {blueprint.name: blueprint for blueprint in stable_blueprints}
        resource_fields = [
            ("Flight", "flights", "name"),
            ("Dive", "dives", "title"),
            ("share", "shares", "name"),
            ("database", "shares", "database"),
        ]
        for preview in preview_blueprints:
            stable_blueprint = stable.get(preview.name)
            if stable_blueprint is None:
                continue
            for label, group_name, resource_field in resource_fields:
                preview_group = cast(dict[str, dict[str, object]], getattr(preview, group_name))
                stable_group = cast(dict[str, dict[str, object]], getattr(stable_blueprint, group_name))
                for key, resource in preview_group.items():
                    stable_resource = stable_group.get(key)
                    if (
                        stable_resource is not None
                        and resource.get(resource_field) == stable_resource.get(resource_field)
                    ):
                        raise ValidationError(
                            f"preview {label} {preview.name}.{key} must not match its {stable_label} {resource_field}: "
                            f"{resource.get(resource_field)}"
                        )
            for key, guide in preview.guides.items():
                stable_guide = stable_blueprint.guides.get(key)
                # A Guide is identified by topic and title, so a branch-scoped topic keeps it separate.
                if (
                    guide.get("deploy")
                    and stable_guide is not None
                    and guide.get("title") == stable_guide.get("title")
                    and guide.get("topic", "") == stable_guide.get("topic", "")
                ):
                    raise ValidationError(
                        f"preview Guide {preview.name}.{key} must not match its {stable_label} topic and title: "
                        f"{guide.get('title')}"
                    )

    @staticmethod
    def _validate_staging_share_separation(
        staging: list[RenderedBlueprint], production: list[RenderedBlueprint],
    ) -> None:
        staging_names = {
            str(share["name"]): f"{blueprint.name}.{key}"
            for blueprint in staging
            for key, share in blueprint.shares.items()
        }
        production_names = {
            str(share["name"]): f"{blueprint.name}.{key}"
            for blueprint in production
            for key, share in blueprint.shares.items()
        }
        duplicates = sorted(set(staging_names) & set(production_names))
        if duplicates:
            details = ", ".join(
                f"{name!r} (staging {staging_names[name]}, prod {production_names[name]})"
                for name in duplicates
            )
            raise ValidationError(
                "staging and prod share names must differ because shares cannot be reused across deployment "
                f"accounts: {details}"
            )

    def _validate_grants(self, grants: object, label: str) -> None:
        if grants is None:
            return
        if not isinstance(grants, dict):
            raise ValidationError(f"{label} must be an object")
        mode = str(grants.get("mode", "additive"))
        if mode not in ROLE_MODES:
            raise ValidationError(f"{label}.mode must be one of {', '.join(sorted(ROLE_MODES))}")

    def _validate_guide_references(
        self,
        blueprint: RenderedBlueprint,
        guide_key: str,
        references: object,
    ) -> None:
        if not isinstance(references, list):
            raise ValidationError(f"guides.{guide_key}.references must be an array")
        for index, reference in enumerate(references):
            label = f"guides.{guide_key}.references[{index}]"
            if not isinstance(reference, dict):
                raise ValidationError(f"{label} must be an object")
            reference_type = str(reference.get("type", ""))
            if reference_type == "catalog":
                sources = [name for name in ("url", "share", "input") if reference.get(name)]
                if len(sources) != 1:
                    raise ValidationError(f"{label} must set exactly one of url, share, or input")
                if reference.get("share") and str(reference["share"]) not in blueprint.shares:
                    raise ValidationError(f"{label} references missing share {reference['share']!r}")
                if reference.get("input") and str(reference["input"]) not in blueprint.inputs:
                    raise ValidationError(f"{label} references missing input {reference['input']!r}")
                narrowings = [name for name in ("table", "view", "macro") if reference.get(name)]
                if len(narrowings) > 1:
                    raise ValidationError(f"{label} may set at most one of table, view, or macro")
                if narrowings and not reference.get("schema"):
                    raise ValidationError(f"{label}.{narrowings[0]} requires schema")
                if reference.get("column") and not reference.get("table"):
                    raise ValidationError(f"{label}.column requires table")
                continue
            if reference_type not in {"dive", "flight", "guide"}:
                raise ValidationError(f"{label}.type is invalid")
            selectors = [name for name in ("uuid", "resource") if reference.get(name)]
            if len(selectors) != 1:
                raise ValidationError(f"{label} must set exactly one of uuid or resource")

    def _validate_guide_reference_cycles(self, blueprint: RenderedBlueprint) -> None:
        dependencies: dict[str, set[str]] = {key: set() for key in blueprint.guides}
        for key, guide in blueprint.guides.items():
            references = guide.get("references", [])
            if not isinstance(references, list):
                continue
            for reference in references:
                if (
                    isinstance(reference, dict)
                    and reference.get("type") == "guide"
                    and reference.get("resource")
                    and str(reference.get("blueprint", blueprint.name)) == blueprint.name
                ):
                    dependencies[key].add(str(reference["resource"]))

        remaining = {key: set(values) for key, values in dependencies.items()}
        while remaining:
            ready = [key for key, values in remaining.items() if not values]
            if not ready:
                cycle = ", ".join(sorted(remaining))
                raise ValidationError(f"Guide reference cycle in blueprint {blueprint.name}: {cycle}")
            for key in ready:
                remaining.pop(key)
            for values in remaining.values():
                values.difference_update(ready)

    def _validate_guide_reference_targets(
        self,
        rendered_blueprints: list[RenderedBlueprint],
    ) -> None:
        by_name = {blueprint.name: blueprint for blueprint in rendered_blueprints}
        for blueprint in rendered_blueprints:
            for guide_key, guide in blueprint.guides.items():
                if not guide.get("deploy"):
                    continue
                references = guide.get("references", [])
                if not isinstance(references, list):
                    continue
                for index, reference in enumerate(references):
                    if not (
                        isinstance(reference, dict)
                        and reference.get("type") == "guide"
                        and reference.get("resource")
                    ):
                        continue
                    producer_name = str(reference.get("blueprint", blueprint.name))
                    producer = by_name[producer_name]
                    resource_key = str(reference["resource"])
                    referenced_guide = producer.guides[resource_key]
                    if not referenced_guide.get("deploy") and not referenced_guide.get("id"):
                        raise ValidationError(
                            f"guides.{guide_key}.references[{index}] targets validation-only Guide "
                            f"{producer_name}.{resource_key}; set deploy: true or configure its id"
                        )

CRON_NUMBER = re.compile(r"[0-9]+")
ZERO_STEP_PROBLEM = "must use a step of 1 or more"
DESCENDING_RANGE_PROBLEM = "must use a range whose start is not after its end"
NEVER_RUNS_PROBLEM = "never occurs in the configured months"
DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
CRON_FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day of month", 1, 31), ("month", 1, 12), ("day of week", 0, 7))


def cron_problem(expression: str) -> str | None:
    """Why MotherDuck would refuse this schedule, or None. It takes digits and * , / - but no names like MON."""
    fields = expression.split()
    if len(fields) != len(CRON_FIELDS):
        return f"expected 5 fields (minute hour day-of-month month day-of-week), got {len(fields)}"
    for field_text, (label, low, high) in zip(fields, CRON_FIELDS):
        for part in field_text.split(","):
            base, slash, step = part.partition("/")
            bounds = [] if base == "*" else base.split("-")
            if (
                not part or len(bounds) > 2 or (slash and not CRON_NUMBER.fullmatch(step))
                or not all(CRON_NUMBER.fullmatch(bound) for bound in bounds)
            ):
                return f"{label} field {field_text!r} may use only digits and * , / -"
            if any(not low <= int(bound) <= high for bound in bounds):
                return f"{label} field {field_text!r} must stay within {low}-{high}"
            if step and int(step) == 0:
                return f"{label} field {field_text!r} {ZERO_STEP_PROBLEM}"
            if len(bounds) == 2 and int(bounds[0]) > int(bounds[1]):
                return f"{label} field {field_text!r} {DESCENDING_RANGE_PROBLEM}"
    if fields[4] == "*":
        # With a day of week, cron fires when either day field matches, so those schedules do run.
        first_day = min(cron_values(fields[2], 1, 31))
        if first_day > max(DAYS_IN_MONTH[month - 1] for month in cron_values(fields[3], 1, 12)):
            return f"day of month {first_day} {NEVER_RUNS_PROBLEM}"
    return None


def cron_values(field_text: str, low: int, high: int) -> set[int]:
    """The values that a checked cron field matches. ``N/S`` runs from N to the end of the field."""
    values: set[int] = set()
    for part in field_text.split(","):
        base, _, step = part.partition("/")
        start, _, end = base.partition("-")
        first = low if base == "*" else int(start)
        last = int(end) if end else high if step or base == "*" else first
        values.update(range(first, last + 1, int(step or 1)))
    return values


def nested_dict(node: object, *path: str) -> object | None:
    current = node
    for segment in path:
        if isinstance(current, dict) and segment in current:
            current = current[segment]
        else:
            return None
    return current


def config_value(value: object) -> str:
    """Flight config values are strings; render YAML booleans, nulls, and nested values as JSON, not Python reprs."""
    return as_text(value)


def stringify_map(values: dict[str, object]) -> dict[str, str]:
    return {str(key): as_text(value) for key, value in values.items()}


def includes_branch_scope(value: str, branch: str | None) -> bool:
    if not branch:
        return False
    return contains_branch_marker(value, branch) or contains_branch_marker(value, branch_slug(branch))


def require_nonempty(value: object, label: str) -> None:
    if str(value or "") == "":
        raise ValidationError(f"{label} is required")


def require_file(path: Path) -> None:
    if not path.is_file():
        raise ValidationError(f"Required file not found: {path}")


def require_text_file(path: Path) -> None:
    """Check a file whose text is uploaded as it is, so a bad encoding fails here instead of mid-deploy."""
    require_file(path)
    try:
        read_utf8(path)
    except ValidationError as exc:
        raise ValidationError(f"{exc}" + breaking_change("source-files-utf8")) from exc


def require_within(path: Path, root: Path, label: str) -> Path:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError as exc:
        raise ValidationError(f"{label} must stay within {resolved_root}: {path}") from exc
    return resolved_path


def read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"Could not read {path}: the file is not UTF-8 text. Save it with UTF-8 encoding.") from exc


def validate_python(path: Path) -> None:
    try:
        ast.parse(read_utf8(path), filename=str(path))
    except SyntaxError as exc:
        raise ValidationError(f"Python syntax error in {path}: {exc}") from exc
