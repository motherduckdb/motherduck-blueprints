from __future__ import annotations

import json
import copy
import importlib
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from uuid import UUID

import json5

from . import __version__
from .project import (
    AuthenticationError,
    CommandError,
    Project,
    RenderedBlueprint,
    branch_slug,
    contains_branch_marker,
    github_flight_source,
    legacy_branch_slug,
)
from .schema import ValidationError, breaking_change
from .motherduck_cli import query_rows as cli_query_rows, sql_backend
from .tls import ssl_context

FLIGHT_CREATE_LOOKUP_ATTEMPTS = 7
FLIGHT_CREATE_LOOKUP_SLEEP_SECONDS = 5
# MD_CREATE_FLIGHT and MD_UPDATE_FLIGHT accept instance_type from this client release.
FLIGHT_INSTANCE_TYPE_MIN_DUCKDB = (1, 5, 6)

# GET /v1/users accepts at most 1000 users per page.
USERS_API_PAGE_SIZE = 1000

DuckDBConfigValue = str | bool | int | float | list[str]


def list_org_users(token: str) -> dict[str, bool]:
    """Map every username in the token's organization to whether it is deprovisioned."""
    # api.motherduck.com forwards /v1 calls to the token's region. Private regions set the host,
    # as they do for the MotherDuck CLI.
    host = os.environ.get("motherduck_host") or os.environ.get("MOTHERDUCK_HOST") or "api.motherduck.com"
    users: dict[str, bool] = {}
    query = {"limit": str(USERS_API_PAGE_SIZE)}
    seen_tokens: set[str] = set()
    while True:
        request = urllib.request.Request(
            f"https://{host}/v1/users?{urllib.parse.urlencode(query)}",
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {token}",
                "User-Agent": f"md-blueprints/{__version__}",
            },
        )
        with urllib.request.urlopen(request, timeout=30, context=ssl_context()) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for user in payload["users"]:
            users[str(user["username"])] = bool(user["is_deprovisioned"])
        next_token = payload.get("next_page_token")
        if not next_token:
            return users
        if next_token in seen_tokens:
            raise ValueError("GET /v1/users repeated a page token")
        seen_tokens.add(str(next_token))
        query["page_token"] = str(next_token)


def env_int(name: str, default: int, *, minimum: int | None = None) -> int:
    """An integer setting from the environment, with an error that names the variable."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = None
    if value is None or (minimum is not None and value < minimum):
        floor = f" of at least {minimum}" if minimum is not None else ""
        raise ValidationError(f"{name} must be a whole number{floor}; got {raw!r}")
    return value


def sql_string(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def sql_array(values: list[object]) -> str:
    inner = ", ".join(sql_string(value) for value in values)
    return f"[{inner}]::VARCHAR[]"


def sql_map(values: dict[str, object]) -> str:
    if not values:
        return "map([]::VARCHAR[], []::VARCHAR[])"

    keys = ", ".join(sql_string(key) for key in values.keys())
    rendered_values = ", ".join(sql_string(value) for value in values.values())
    return f"map([{keys}], [{rendered_values}])"


def quote_ident(value: object) -> str:
    """Strict identifier quoting, kept for compatibility. Deploy SQL uses ``quote_name``."""
    rendered = str(value)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", rendered):
        raise ValidationError(f"Unsafe SQL identifier: {rendered!r}")
    return f'"{rendered}"'


def users_missing_from(users: set[str], other: set[str]) -> set[str]:
    """Names not in ``other``, compared without regard to case.

    MotherDuck matches usernames that way and stores role names in lowercase, so a name declared
    with capitals is the same user or role as the lowercase name it lists.
    """
    lowered = {user.lower() for user in other}
    return {user for user in users if user.lower() not in lowered}


def role_name_problem(name: str) -> str | None:
    """Why MotherDuck refuses to create a role with this name, or None when it accepts it."""
    if not 1 <= len(name) <= 255:
        return "must be 1 to 255 characters long"
    if not name[0].isalpha():
        return "must start with a letter"
    if not all(char.isalpha() or char in "0123456789_" for char in name):
        return "may contain only letters, digits, and underscores"
    return None


def split_include_pattern(value: str) -> list[str]:
    """Split an INCLUDE_PATTERN like MotherDuck does: on commas outside double quotes, trimmed, blanks dropped."""
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    for char in value:
        if char == '"':
            quoted = not quoted
        if char == "," and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def format_include_pattern(value: list[str] | None) -> str:
    return "unfiltered" if value is None else "[" + ", ".join(value) + "]"


def quote_name(value: object) -> str:
    return '"' + str(value).replace('"', '""') + '"'


# The export starts a line, indented or not, or follows a `;` on the same line, as in a one-line bundle.
_REQUIRED_DATABASES_EXPORT = re.compile(
    r"(?:^[ \t]*|(?<=;)[ \t]*)export const REQUIRED_DATABASES\s*(?::(?:=>|[^=])+?)?=(?!>)\s*", re.MULTILINE
)
_LEGACY_REQUIRED_DATABASES_LINE = re.compile(r"export const REQUIRED_DATABASES\b[^\n]*(?:\n|$)")
_NAME = r"(?<![\w$.])REQUIRED_DATABASES(?![\w$])"
_REQUIRED_DATABASES_NAME = re.compile(_NAME)
_EXPORT_LIST = re.compile(r"(?<![\w$.])export\s*\{([^}]*)\}")
_EXPORT_NAMESPACE = re.compile(r"(?<![\w$.])export\s*\*\s*as\s+" + _NAME)
_IMPORT_CLAUSE = re.compile(r"(?<![\w$.])import\s+(?!type\b)([^;=()]*?)(?<![\w$.])from(?![\w$])")
_DECLARATION_KEYWORD = re.compile(r"(?<![\w$.])(?:const|let|var|class|function\s*\*?)\s*$")
_BINDING_KEYWORD = re.compile(r"(?<![\w$.])(?:const|let|var)(?![\w$])")
_LINE_START_DECLARATION = re.compile(
    r"^(?:export\s+)?(?:const|let|var|class|function\s*\*?)\s+" + _NAME, re.MULTILINE
)
# A `/` after one of these starts a regular expression, not a division. `<` and `>` are left out for JSX tags.
_REGEX_MAY_FOLLOW = frozenset("(,=:[!&|?{};+-*%~^")
OTHER_BRANCH_PREVIEW = "other-branch preview"
FLIGHT_RUN_DEFAULT_POLL_ATTEMPTS = 60
ACCESS_TOKEN_WARNING_DAYS = 14
LIST_PAGE_SIZE = 1000
LIST_SCAN_ATTEMPTS = 3
# MotherDuck's wording when it refuses the token itself, not a resource the token cannot reach. A revoked or
# expired access token fails at once with "Invalid personal access token" since release v1.5.6-2026-11-616.
REJECTED_TOKEN = re.compile(
    r"invalid or expired motherduck_token|request is not authenticated|jwt is not in the form"
    r"|invalid personal access token",
    re.IGNORECASE,
)
# DuckDB's wording on a MotherDuck extension older than release v2.0.1-2026-12-565, which has no github_link.
GITHUB_LINK_UNAVAILABLE = re.compile(r'Referenced (?:table|column) "github_link" not found', re.IGNORECASE)
FLIGHT_RUN_START_GRACE_SECONDS = 120
OBJECT_GRANT_PRIVILEGES = {"flight": "run", "dive": "read", "guide": "read"}
NEW_DIVE_WITHOUT_GRANTS_NOTE = (
    "no grants declared: MotherDuck makes a new Dive readable only by its owner, the deployment identity. "
    "Next: declare grants (for example organization: true) so other people can open it"
)
AUTHORITATIVE_NOTE = (
    "mode: authoritative revokes every grant not declared here, including grants created outside "
    "Blueprints (for example by Terraform or the UI)"
)


def required_databases_export(
    source: str, start: int = 0, *, statement_may_follow: bool = False
) -> tuple[int, int, object] | None:
    """Locate a static ``export const REQUIRED_DATABASES = ...`` at a line start or after a ``;``.

    Returns ``(start, end, value)`` where ``start`` includes the indentation and ``end``
    includes the trailing ``;`` and the line break. With ``statement_may_follow``, another
    statement may follow the ``;`` on the same line, and ``end`` then stops after the ``;``. The value is parsed with JSON5, so JavaScript object syntax, comments,
    trailing commas, ``as const`` and multi-line arrays are supported without
    evaluating code.
    """
    match = _REQUIRED_DATABASES_EXPORT.search(source, start)
    if match is None:
        return None
    value, error, end = json5.parse(source, start=match.end(), consume_trailing=False, allow_duplicate_keys=False)
    if error:
        raise ValidationError("REQUIRED_DATABASES must be a static array")
    suffix = re.match(r"[ \t]*(?:as[ \t]+const)?[ \t]*;?[ \t]*(?://[^\n]*)?(?:\r?\n|$)", source[end:])
    if suffix is None and statement_may_follow:
        # Another statement follows the `;` on the same line: the export ends at the `;`.
        suffix = re.match(r"[ \t]*(?:as[ \t]+const)?[ \t]*;[ \t]*", source[end:])
    if suffix is None:
        raise ValidationError("Unsupported expression after REQUIRED_DATABASES")
    return match.start(), end + suffix.end(), value


def strip_required_databases_export(source: str) -> str:
    """Remove the local-preview ``REQUIRED_DATABASES`` export before deploying a Dive.

    Single-line exports are removed exactly as before (the legacy line regex).
    Multi-line static exports are removed as a whole instead of leaving the array
    body behind, indented or not. When another statement follows the export on its
    line, only the export is removed.
    """
    result = source
    position = 0
    while True:
        try:
            found = required_databases_export(result, position, statement_may_follow=True)
        except ValidationError:
            match = _REQUIRED_DATABASES_EXPORT.search(result, position)
            if match is None:
                break
            line_end = result.find("\n", match.end())
            rest = result[match.end():len(result) if line_end == -1 else line_end]
            # Brackets inside strings or a trailing comment do not continue the expression.
            rest = re.sub(r"//.*", "", re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`", "", rest))
            if sum(rest.count(c) for c in "[{(") > sum(rest.count(c) for c in "]})"):
                # The legacy line removal would leave the rest of the expression behind.
                raise
            position = match.end()
            continue
        if found is None:
            break
        start, end, _ = found
        ends_its_line = end == len(result) or result[end - 1] == "\n"
        if "\n" in result[start:end].rstrip("\r\n") or not ends_its_line:
            # The legacy line removal would leave the array body behind, or take the statement that follows.
            result = result[:start] + result[end:]
            position = start
        else:
            position = end
    return _LEGACY_REQUIRED_DATABASES_LINE.sub("", result)


def _javascript_code(source: str) -> str:
    """``source`` with comments and the text of strings, templates and regular expressions blanked.

    The result has the same length and line breaks, so offsets and columns still match.
    Code inside a template's ``${...}`` is kept. This is a scanner, not a parser: an
    apostrophe in JSX text reads as a string up to the end of its line.
    """
    out = list(source)
    size = len(source)

    def blank(start: int, end: int) -> None:
        for index in range(start, end):
            if out[index] != "\n":
                out[index] = " "

    def template_text(start: int) -> tuple[int, bool]:
        """Blank template text from ``start``; return where code resumes and whether a ``${`` opened."""
        index = start
        while index < size:
            if source[index] == "\\":
                index += 2
            elif source[index] == "`":
                blank(start, index + 1)
                return index + 1, False
            elif source.startswith("${", index):
                blank(start, index + 2)
                return index + 2, True
            else:
                index += 1
        blank(start, size)
        return size, False

    substitutions: list[int] = []  # open braces inside each enclosing `${...}`
    previous = ""  # the last character of code, to tell a regular expression from a division
    index = 0
    while index < size:
        char = source[index]
        if source.startswith("//", index):
            end = source.find("\n", index)
            end = size if end == -1 else end
            blank(index, end)
            index = end
        elif source.startswith("/*", index):
            end = source.find("*/", index + 2)
            end = size if end == -1 else end + 2
            blank(index, end)
            index = end
        elif char in "\"'":
            end = index + 1
            while end < size and source[end] not in (char, "\n"):
                end += 2 if source[end] == "\\" else 1
            end = min(end + 1, size)
            blank(index, end)
            previous, index = '"', end
        elif char == "`":
            index, opened = template_text(index + 1)
            if opened:
                substitutions.append(0)
            previous = '"'
        elif char == "/" and (previous == "" or previous in _REGEX_MAY_FOLLOW):
            end, in_class = index + 1, False
            while end < size and source[end] != "\n" and (in_class or source[end] != "/"):
                if source[end] == "\\":
                    end += 1
                elif source[end] == "[":
                    in_class = True
                elif source[end] == "]":
                    in_class = False
                end += 1
            end = min(end + 1, size)
            blank(index, end)
            previous, index = '"', end
        else:
            if substitutions and char == "{":
                substitutions[-1] += 1
            elif substitutions and char == "}":
                if substitutions[-1] == 0:
                    substitutions.pop()
                    out[index] = " "
                    index, opened = template_text(index + 1)
                    if opened:
                        substitutions.append(0)
                    previous = '"'
                    continue
                substitutions[-1] -= 1
            if not char.isspace():
                previous = char
            index += 1
    return "".join(out)


def other_required_databases_binding(source: str) -> str | None:
    """How ``source`` binds or exports ``REQUIRED_DATABASES`` at module scope, or ``None`` when it does not.

    Deploy writes its own ``export const REQUIRED_DATABASES``. A second export of the
    name, or another module-scope binding of it, makes the deployed module a syntax
    error. Call this on source the static export has already been removed from. A
    variable inside a function, a longer name such as ``REQUIRED_DATABASES$1``, and
    text in comments or strings are not bindings.
    """
    code = _javascript_code(source)
    for match in _EXPORT_LIST.finditer(code):
        for specifier in match.group(1).split(","):
            names = specifier.split()
            if names and names[-1] == "REQUIRED_DATABASES":
                return "export { " + " ".join(names) + " }"
    if _EXPORT_NAMESPACE.search(code):
        return "export * as REQUIRED_DATABASES"
    for match in _IMPORT_CLAUSE.finditer(code):
        clause = match.group(1)
        for specifier in re.sub(r"[{}]", ",", clause).split(","):
            names = specifier.split()
            if names and names[-1] == "REQUIRED_DATABASES":
                return "import " + " ".join(clause.split())
    depths: list[int] = []
    depth = 0
    balanced = True
    for char in code:
        if char in "})]":
            depth -= 1
            balanced = balanced and depth >= 0
        depths.append(depth)
        if char in "{([":
            depth += 1
    if not balanced or depth != 0:
        # The scanner lost count, so a module-scope statement is taken to start its line.
        found = _LINE_START_DECLARATION.search(code)
        return " ".join(found.group(0).split()) if found else None
    for match in _REQUIRED_DATABASES_NAME.finditer(code):
        if depths[match.start()] != 0:
            continue
        before = code[:match.start()]
        keyword = _DECLARATION_KEYWORD.search(before)
        if keyword:
            return " ".join((keyword.group(0) + "REQUIRED_DATABASES").split())
        if before.rstrip().endswith(","):
            # A later declarator, as in `var a = 1, REQUIRED_DATABASES = [...]`.
            statement_start = max(
                (index for index in range(match.start() - 1, -1, -1) if code[index] == ";" and depths[index] == 0),
                default=-1,
            ) + 1
            for head in _BINDING_KEYWORD.finditer(code, statement_start, match.start()):
                if depths[head.start()] == 0:
                    return head.group(0) + " ..., REQUIRED_DATABASES"
    return None


def required_databases_declaration(mounts: list[tuple[str, str]]) -> str:
    """The ``REQUIRED_DATABASES`` export for a deployed Dive, written from its rendered mounts.

    The Dive viewer attaches what the source exports and does not yet read a version's
    stored ``required_resources``. A Dive deployed without the export runs against the
    viewer's own databases, so an alias is never bound to the share its target declares.
    """
    entries = [
        {"type": "share" if url.startswith("md:_share/") else "database", "path": url, "alias": alias}
        for url, alias in mounts
    ]
    return "export const REQUIRED_DATABASES = " + json.dumps(entries) + ";\n"


def format_sql_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def format_sql_rows(rows: list[tuple[object, ...]]) -> str:
    lines: list[str] = []
    for row in rows:
        if len(row) == 1:
            lines.append(format_sql_value(row[0]))
        else:
            lines.append(",".join(format_sql_value(value) for value in row))
    return "\n".join(lines)


def normalize_guide_references(value: object) -> object:
    try:
        parsed: object = json.loads(str(value))
    except json.JSONDecodeError:
        return str(value)
    if not isinstance(parsed, list):
        return parsed

    normalized: list[dict[str, object]] = []
    for raw_reference in parsed:
        if not isinstance(raw_reference, dict):
            return parsed
        reference_type = str(raw_reference.get("type", ""))
        uuid_value = raw_reference.get("uuid")
        if uuid_value is None:
            uuid_value = raw_reference.get(f"{reference_type}_id")
        normalized.append(
            {
                "type": reference_type,
                "url": raw_reference.get("url"),
                "schema": raw_reference.get("schema"),
                "table": raw_reference.get("table"),
                "column": raw_reference.get("column"),
                "view": raw_reference.get("view"),
                "macro": raw_reference.get("macro"),
                "uuid": uuid_value,
                "description": raw_reference.get("description"),
            }
        )
    return normalized


def guide_references_equal(left: object, right: object) -> bool:
    return bool(normalize_guide_references(left) == normalize_guide_references(right))


@dataclass
class PlanRecord:
    blueprint: str
    type: str
    key: str
    name: str
    action: str
    exists: bool | None
    id: str | None
    notes: str = ""
    current_status: str | None = None
    desired_status: str | None = None
    # Internal to verification. The JSON plan contract stays unchanged.
    access_issues: list[str] = field(default_factory=list)
    source_issue: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "blueprint": self.blueprint,
            "type": self.type,
            "key": self.key,
            "name": self.name,
            "action": self.action,
            "exists": self.exists,
            "id": self.id,
            "notes": self.notes,
            "current_status": self.current_status,
            "desired_status": self.desired_status,
        }

    def formatted_status(self) -> str:
        if self.type != "dive":
            return ""
        if self.desired_status is None:
            if self.current_status:
                return f"preserve {self.current_status}"
            return "draft (default)" if self.action == "create" else "unmanaged"
        if self.current_status is None:
            return self.desired_status
        if self.current_status == self.desired_status:
            return self.desired_status
        return f"{self.current_status} -> {self.desired_status}"


class PlanFormatter:
    @staticmethod
    def format(records: list[PlanRecord], *, title: str, requested: list[str] | None = None) -> str:
        if not records:
            return f"#### {title}\n\nNo resources selected."
        selection = PlanFormatter.selection(requested, [record.blueprint for record in records])
        return "\n\n".join(part for part in (f"#### {title}", selection, PlanFormatter.table(records)) if part)

    @staticmethod
    def selection(requested: list[str] | None, deployed: list[str]) -> str:
        """Separate the packages a run asked for from those the dependency graph added."""
        if not requested:
            return ""
        added = list(dict.fromkeys(name for name in deployed if name not in requested))
        line = f"**Selected:** {PlanFormatter._names(requested)}"
        if added:
            line += f" · **Added by the dependency graph:** {PlanFormatter._names(added)}"
        return line

    @staticmethod
    def table(records: list[PlanRecord]) -> str:
        lines = [
            "| Blueprint | Type | Key | Name | Action | Exists | ID | Status | Notes |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for record in records:
            row = [
                record.blueprint,
                record.type,
                record.key,
                record.name,
                record.action,
                PlanFormatter._format_exists(record.exists),
                record.id or "",
                record.formatted_status(),
                record.notes,
            ]
            lines.append("| " + " | ".join(PlanFormatter._escape_cell(value) for value in row) + " |")
        return "\n".join(lines)

    @staticmethod
    def _count(count: int, noun: str) -> str:
        return f"{count} {noun}" if count == 1 else f"{count} {noun}s"

    @staticmethod
    def _names(names: list[str]) -> str:
        return ", ".join(f"`{name}`" for name in names)

    @staticmethod
    def _format_exists(value: bool | None) -> str:
        if value is None:
            return ""
        return "yes" if value else "no"

    @staticmethod
    def _escape_cell(value: object) -> str:
        return re.sub(r"\s+", " ", str(value).replace("|", "\\|")).strip()

class ShareFilterLookupError(CommandError):
    """The owned-share catalog did not identify one share."""


class Deployer:
    def __init__(self, project: Project) -> None:
        self.project = project
        self.sql_env: dict[str, DuckDBConfigValue] | None = None
        # (token variable, target, GitHub Environment) of the live token, for authentication errors.
        self._token_source: tuple[str, str, str] | None = None
        # One Python-backend connection per command: each new md: connection costs a round of
        # MotherDuck setup, and a deploy issues dozens of statements.
        self._connection: Any = None
        # Access token name -> (never/expired/soon/later, expire_at), read once per command.
        # None until read; False when the list could not be read.
        self._access_tokens: dict[str, tuple[str, str]] | bool | None = None
        # verify is read-only; an expiring token or a GitHub link that blocks edits is a deploy concern, not a
        # verification failure.
        self._check_deploy_blockers = True
        self._warned_tokens: set[str] = set()
        self._guide_sharing_owner: str | None = None
        self.rendered_by_name: dict[str, RenderedBlueprint] = {}
        self.target: str | None = None
        # MD_LIST_* pages read while a plan is built. Plans never write, so one scan per list serves every
        # resource; None outside plan building, so lookups after a write always read live state.
        self._catalog: dict[str, list[tuple[object, ...]]] | None = None

    def plan(self, *, target: str, branch: str | None, names: list[str] | None) -> list[PlanRecord]:
        rendered = self._validate_and_render(target, branch, names)
        self._preflight_dive_sources(rendered)
        self._prepare_live_command(target, "plan")
        self._preflight_rbac(rendered)
        self._preflight_flight_instance_types(rendered)
        self._preflight_github_flights(rendered)
        records = self._build_deploy_plan(rendered)
        self._preflight_endorsements(records)
        return records

    def verify(self, *, target: str, branch: str | None, names: list[str] | None) -> list[PlanRecord]:
        rendered = copy.deepcopy(self._validate_and_render(target, branch, names))
        # Imported bindings can be checked before enabling writes in their manifests.
        for blueprint in rendered:
            for resource in [*blueprint.flights.values(), *blueprint.dives.values(), *blueprint.guides.values()]:
                if resource.get("id"):
                    resource["deploy"] = True
        self._prepare_live_command(target, "verify")
        self._preflight_rbac(rendered)
        self._check_deploy_blockers = False
        records = self._verify_rendered(rendered)
        self._verification_summary(records, names)
        return records

    def flight_usage(
        self, *, target: str, branch: str | None, names: list[str] | None, days: int,
    ) -> list[dict[str, object]]:
        """Report only explicitly selected Flights. Usage data can lag behind run status."""
        if not 1 <= days <= 365:
            raise ValidationError("--days must be between 1 and 365")
        rendered = self.project.validated_targets([target], branch=branch)[target]
        selected = [
            (bp, key, flight) for bp in rendered if not names or bp.name in names
            for key, flight in bp.flights.items() if flight.get("deploy") is not False or flight.get("id")
        ]
        if not selected:
            return []
        self._prepare_live_command(target, "flight-usage")
        by_id: dict[str, tuple[str, str]] = {}
        with self._catalog_snapshot():
            for bp, key, flight in selected:
                if flight.get("id"):
                    record = self._bound_resource_record(bp, "flight", key, flight)
                    if record.action == "error" or not record.id:
                        raise ValidationError(f"{bp.name}.{key}: {record.notes}")
                    flight_id = record.id
                else:
                    ids = self._list_flight_ids(str(flight["name"]))
                    if len(ids) != 1:
                        raise ValidationError(f"{bp.name}.{key}: expected one live Flight, found {len(ids)}")
                    flight_id = ids[0]
                if flight_id in by_id:
                    raise ValidationError(f"Multiple resources match the same Flight id {flight_id}")
                by_id[flight_id] = (bp.name, key)
        ids_sql = ", ".join(f"{sql_string(flight_id)}::UUID" for flight_id in by_id)
        try:
            rows = self._query_rows(
                "SELECT flight_id, run_id, start_time, end_time, flight_size, trigger_type, flight_hours "
                f"FROM md_information_schema.flight_usage WHERE flight_id IN ({ids_sql}) "
                f"AND start_time >= now() - INTERVAL '{days * 24} hours' AND start_time < now() "
                "ORDER BY start_time DESC, run_id"
            )
        except CommandError as exc:
            raise CommandError(
                "Cannot read Flight usage. Check query history access and run make install-deploy "
                f"or use a current MotherDuck extension for DuckDB 2.0.1. {exc}"
            ) from exc
        result: list[dict[str, object]] = []
        for live_id, run_id, start, end, size, trigger, hours in rows:
            flight_id = str(live_id)
            if flight_id not in by_id:
                raise CommandError("Flight usage returned an unrequested Flight")
            package, key = by_id[flight_id]
            result.append({
                "blueprint": package, "key": key, "flight_id": flight_id, "run_id": str(run_id),
                "start_time": str(start), "end_time": str(end) if end is not None else None,
                "flight_size": size, "trigger_type": trigger, "flight_hours": float(str(hours)) if hours is not None else None,
            })
        return result

    @staticmethod
    def _verification_summary(records: list[PlanRecord], requested: list[str] | None = None) -> str:
        summary = PlanFormatter.format(records, title="Deployment Verification", requested=requested)
        if summary_path := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary_path).open("a", encoding="utf-8") as handle:
                handle.write(summary + "\n")
        return summary

    @staticmethod
    def _preview_report(
        requested: list[str] | None,
        rendered: list[RenderedBlueprint],
        sections: list[str],
        verified: list[PlanRecord] | None,
    ) -> str:
        """Lead with what changed and the preview links; fold the full resource table away."""
        parts = [PlanFormatter.selection(requested, [blueprint.name for blueprint in rendered]), *sections]
        if verified:
            resources = PlanFormatter._count(len(verified), "resource")
            blueprints = PlanFormatter._count(len({record.blueprint for record in verified}), "blueprint")
            parts.append(
                "<details>\n"
                f"<summary>Verified {resources} across {blueprints}</summary>\n\n"
                f"{PlanFormatter.table(verified)}\n\n"
                "</details>"
            )
        return "\n\n".join(part for part in parts if part)

    def _verify_rendered(
        self, rendered: list[RenderedBlueprint], expected: list[PlanRecord] | None = None,
    ) -> list[PlanRecord]:
        actual = self._build_deploy_plan(rendered)
        self.ensure_plan_succeeds(actual, verification=True)
        baseline = self._index_by_resource(expected or [])
        observed = self._index_by_resource(actual)
        # Report every mismatch at once, so one run shows everything that needs attention.
        problems: list[str] = []
        access_problems: list[str] = []
        for key, previous in baseline.items():
            if previous.action not in {"validated_only", "skipped"} and key not in observed:
                problems.append(f"Verification omitted resource {'.'.join(key)}")
        for record in actual:
            if record.action in {"validated_only", "skipped"}:
                continue
            label = f"{record.blueprint}.{record.type}.{record.key}"
            if record.action not in {"update", "present"} or not record.id:
                problems.append(f"{label} is not present after verification")
                continue
            before = baseline.get((record.blueprint, record.type, record.key))
            if before and before.id and record.type in {"flight", "dive", "guide"} and before.id != record.id:
                problems.append(f"{label} changed identity: {before.id} -> {record.id}")
            if record.source_issue:
                problems.append(f"{label} {record.source_issue}")
            desired_status = record.desired_status
            if before and record.type == "dive" and desired_status is None:
                desired_status = before.current_status or ("draft" if before.action == "create" else None)
            if desired_status and record.current_status != desired_status:
                problems.append(f"{record.blueprint}.{record.key} status is {record.current_status}, expected {desired_status}")
            access_problems.extend(f"{label} {issue}" for issue in record.access_issues)
            # Managed shares alone use "update" for a pending policy change or
            # unreadable state. Other resource types also use it for a match.
            if record.type == "share" and record.action == "update":
                access_problems.append(f"{label} could not confirm the share policy: {record.notes}")
        problems.extend(access_problems)
        if problems:
            checked = sum(record.action not in {"validated_only", "skipped"} for record in actual)
            raise ValidationError(
                f"Verification found {PlanFormatter._count(len(problems), 'problem')} "
                f"across {PlanFormatter._count(checked, 'checked resource')}:\n"
                + "\n".join(f"- {problem}" for problem in problems)
                + "\nNext: run plan for the same target to see what deploy would change, then deploy or update the manifests."
                + (breaking_change("verify-managed-access") if access_problems else "")
            )
        return [
            replace(record, action="verified", notes="live identity and dependencies verified")
            if record.action not in {"validated_only", "skipped"} else record
            for record in actual
        ]

    def deploy(
        self, *, target: str, branch: str | None, names: list[str] | None, verify: bool = True,
    ) -> None:
        rendered = self._validate_and_render(target, branch, names)
        self._preflight_dive_sources(rendered)
        self._prepare_live_command(target, "deploy")
        self._preflight_rbac(rendered)
        self._preflight_flight_instance_types(rendered)
        self._preflight_github_flights(rendered)
        records = self._build_deploy_plan(rendered)
        self.ensure_plan_succeeds(records)
        self._preflight_endorsements(records)
        plan_index = self._index_by_resource(records)

        for blueprint, key, role in self._role_deployment_order(rendered):
            self._deploy_role(role, plan_index[(blueprint.name, "role", key)])

        sections: list[str] = []
        verified: list[PlanRecord] | None = None
        try:
            for blueprint in rendered:
                if section := self._deploy_blueprint(blueprint, target, plan_index):
                    sections.append(section)
            if verify:
                try:
                    verified = self._verify_rendered(rendered, records)
                except (ValidationError, CommandError) as exc:
                    raise CommandError(
                        f"Deployment applied, but verification failed. No rollback was attempted.\n{exc}"
                    ) from exc
        except BaseException:
            # Keep links to the packages that did deploy in the log.
            if sections:
                print("\n\n".join(sections))
            raise
        if verified is not None:
            summary = self._verification_summary(verified, names)
            if target != "preview":
                print(summary)
        if target == "preview":
            print(self._preview_report(names, rendered, sections, verified))

    def cleanup_plan(self, *, target: str, branch: str | None, names: list[str] | None) -> list[PlanRecord]:
        if target != "preview":
            raise ValidationError("cleanup is only supported for preview target")
        policies = self.project.target_config(target).get("policies", {})
        if not isinstance(policies, dict) or policies.get("cleanup") is not True:
            raise ValidationError("cleanup is disabled by the preview target policy")

        rendered = self._validate_and_render(target, branch, names)
        self._prepare_live_command(target, "cleanup")
        rendered_names = [blueprint.name for blueprint in rendered]
        stable_target = self.project.preview_stable_target()
        # Compare against every stable target, not only the one previews promote to.
        stable_renders = {
            name: {
                blueprint.name: blueprint
                for blueprint in self.project.render_all(name, names=rendered_names)
            }
            for name in self.project.target_names()
            if name != "preview"
        }
        # A name that stays the same for another branch is shared between previews, even when it
        # happens to contain this branch's name (for example events_dev on branch dev).
        stable_renders[OTHER_BRANCH_PREVIEW] = {
            blueprint.name: blueprint
            for blueprint in self.project.render_all(
                target, branch=f"{branch or 'preview'}-cleanup-probe", names=rendered_names,
            )
        }
        current_slug = branch_slug(branch or "")
        records = self._build_cleanup_plan(
            rendered,
            current_slug,
            branch=branch,
            production=stable_renders.get(stable_target),
            stable_target=stable_target,
            stable_renders=stable_renders,
        )
        legacy_slug = legacy_branch_slug(branch or "")
        # Every branch without ASCII letters or digits, and a branch named "preview", used the slug
        # "preview", so those resources cannot be attributed to this branch and are left alone.
        if legacy_slug in {current_slug, "preview"}:
            return records
        # Previews created before long slugs were hashed used the plain truncation.
        # Plan and deploy never use it; cleanup removes what it finds and nothing else.
        legacy_rendered = self.project.render_all(
            target, branch=branch, names=rendered_names, slug_override=legacy_slug,
        )
        legacy_records = self._build_cleanup_plan(
            legacy_rendered,
            legacy_slug,
            branch=branch,
            production=stable_renders.get(stable_target),
            stable_target=stable_target,
            stable_renders=stable_renders,
        )
        return records + self._legacy_cleanup_records(records, legacy_records)

    def _legacy_cleanup_records(
        self, records: list[PlanRecord], legacy_records: list[PlanRecord],
    ) -> list[PlanRecord]:
        """Keep only legacy-slug records that remove something that exists.

        Safety errors and missing resources are dropped: the legacy pass must never
        block cleanup of current previews, and it never writes unless a resource matches.
        """
        seen = {(record.type, record.name, record.id) for record in records}
        kept: list[PlanRecord] = []
        for record in legacy_records:
            identity = (record.type, record.name, record.id)
            if identity in seen:
                continue
            if record.action in {"delete", "drop_share"}:
                pass
            elif record.action == "drop_database" and self._database_exists(record.name):
                record.notes = "legacy preview slug; database exists"
            else:
                continue
            if not record.notes:
                record.notes = "legacy preview slug from before long branch slugs were hashed"
            seen.add(identity)
            kept.append(record)
        return kept

    def _database_exists(self, name: str) -> bool:
        try:
            rows = self._query_rows(
                "SELECT alias FROM MD_ALL_DATABASES() "
                f"WHERE lower(alias) = lower({sql_string(name)}) AND type = 'motherduck'"
            )
        except CommandError:
            return False
        return bool(rows)

    def cleanup(self, *, target: str, branch: str | None, names: list[str] | None) -> None:
        records = self.cleanup_plan(target=target, branch=branch, names=names)
        self.ensure_plan_succeeds(records)
        self._apply_cleanup_plan(records)

    def ensure_plan_succeeds(self, records: list[PlanRecord], *, verification: bool = False) -> None:
        identities: set[tuple[str, str]] = set()
        for record in records:
            if record.id and record.action == "update":
                identity = (record.type, record.id)
                if identity in identities:
                    raise ValidationError(f"Multiple resources would update the same {record.type} id {record.id}")
                identities.add(identity)
        errors = [record for record in records if record.action == "error"]
        if not errors:
            return
        # One line per resource, so several problems stay readable in logs and the job summary.
        details = "\n".join(f"- {record.blueprint}.{record.type}.{record.key}: {record.notes}" for record in errors)
        if verification:
            raise ValidationError(
                f"Verification could not check {PlanFormatter._count(len(errors), 'resource')}:\n{details}"
                + breaking_change("verify-managed-access")
            )
        raise ValidationError(
            f"Plan contains errors: {PlanFormatter._count(len(errors), 'resource')} cannot be applied, so nothing "
            f"was changed.\n{details}"
        )

    def _validate_and_render(
        self,
        target: str,
        branch: str | None,
        names: list[str] | None,
    ) -> list[RenderedBlueprint]:
        rendered = self.project.validated_targets([target], branch=branch)[target]
        self.target = target
        expanded_names = set(self.project.deployment_blueprint_names(target, names))
        self.rendered_by_name = {blueprint.name: blueprint for blueprint in rendered}
        return [blueprint for name, blueprint in self.rendered_by_name.items() if name in expanded_names]

    def _prepare_live_command(self, target: str, operation: str) -> None:
        deployment = self.project.target_config(target).get("deployment", {})
        token_env_var = "MOTHERDUCK_TOKEN"
        if isinstance(deployment, dict):
            token_env_var = str(deployment.get("tokenEnvVar", token_env_var))
        token = os.environ.get(token_env_var, "")
        if not token:
            if (
                operation == "import" and token_env_var == "MOTHERDUCK_TOKEN"
                and not os.environ.get("CI") and not os.environ.get("GITHUB_ACTIONS")
                and sql_backend() == "motherduck"
            ):
                # Local read-only export can use `motherduck login`. CI and all other
                # live commands still require the selected target's token.
                self.sql_env = {}
                return
            environment = self.project.target_config(target).get("environment", target)
            # Names differ only in case, e.g. motherduck_token for MOTHERDUCK_TOKEN: say which one is read.
            near = sorted(name for name in os.environ if name != token_env_var and name.lower() == token_env_var.lower())
            ci_next = (
                f"in GitHub Settings > Environments > {environment}, add the {token_env_var} secret using a "
                "service-account read/write token. Ensure the job selects that environment."
            )
            local_next = f"set {token_env_var} in your shell, for example through your secret manager."
            in_ci = bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"))
            raise ValidationError(
                f"{token_env_var} is required to {operation} target {target}."
                + (
                    f" {', '.join(near)} is set, but target {target} reads {token_env_var} "
                    "(deployment.tokenEnvVar in motherduck.yml); environment variable names are case-sensitive."
                    if near else ""
                )
                + f"\nNext: {ci_next if in_ci else local_next}"
                + ("" if in_ci else f" In CI, {ci_next[0].lower()}{ci_next[1:]}")
            )
        self.close()
        self.sql_env = {"motherduck_token": token}
        self._token_source = (token_env_var, target, str(self.project.target_config(target).get("environment", target)))

    def close(self) -> None:
        """Close the Python-backend connection, if one is open."""
        connection, self._connection = self._connection, None
        if connection is not None:
            connection.close()

    @contextmanager
    def _catalog_snapshot(self) -> Iterator[None]:
        """Reuse MD_LIST_* results within a read-only plan instead of rescanning them for every resource."""
        if self._catalog is not None:
            yield
            return
        self._catalog = {}
        try:
            yield
        finally:
            self._catalog = None

    def _build_deploy_plan(self, rendered: list[RenderedBlueprint]) -> list[PlanRecord]:
        with self._catalog_snapshot():
            return self._deploy_plan_records(rendered)

    def _deploy_plan_records(self, rendered: list[RenderedBlueprint]) -> list[PlanRecord]:
        self.rendered_by_name.update({blueprint.name: blueprint for blueprint in rendered})
        records: list[PlanRecord] = []
        selected_names = {blueprint.name for blueprint in rendered}
        # Producers and their consumers must see the same URL (including a missing
        # share) in one read-only plan. Polling, writes and postchecks read afresh.
        urls: dict[str, str] = {}

        def share_url(name: str) -> str:
            if name not in urls:
                urls[name] = self._find_share_url(name)
            return urls[name]

        managed_role_names = {
            str(role["name"])
            for blueprint in rendered
            for role in blueprint.roles.values()
            if role.get("deploy")
        }
        # All object grants share the same user and role catalogs.
        object_grants = [
            grants
            for blueprint in rendered
            for resource in (*blueprint.flights.values(), *blueprint.dives.values(), *blueprint.guides.values())
            if resource.get("deploy") is not False and isinstance(grants := resource.get("grants"), dict)
        ]
        needs_role_catalog = bool(managed_role_names) or any(
            isinstance(grants := share.get("grants"), dict) and bool(grants.get("roles"))
            for blueprint in rendered
            for share in blueprint.shares.values()
        ) or any(grants.get("roles") for grants in object_grants)
        live_role_names = self._live_role_names() if needs_role_catalog else set()
        declared_users = {
            str(value)
            for blueprint in rendered
            for role in blueprint.roles.values()
            if role.get("deploy") and isinstance(members := role.get("members"), list)
            for value in members
        } | {
            str(value)
            for blueprint in rendered
            for share in blueprint.shares.values()
            if isinstance(grants := share.get("grants"), dict)
            for value in grants.get("users", [])
        } | {str(value) for grants in object_grants for value in grants.get("users", [])}
        org_users = self._org_users() if declared_users else None
        if org_users is not None:
            deprovisioned = sorted(user for user in declared_users if org_users.get(user.lower()))
            if deprovisioned:
                print(
                    f"warning: deprovisioned user(s) are still declared as members or grantees: "
                    f"{', '.join(deprovisioned)}",
                    file=sys.stderr,
                )
        can_produce = {
            blueprint.name: any(
                flight.get("runOnDeploy") is True and flight.get("deploy") is not False
                for flight in blueprint.flights.values()
            )
            for blueprint in rendered
        }
        for blueprint in rendered:
            for key, role in blueprint.roles.items():
                name = str(role["name"])
                if not role.get("deploy"):
                    records.append(
                        PlanRecord(
                            blueprint.name,
                            "role",
                            key,
                            name,
                            "skipped",
                            None,
                            None,
                            "roles deploy only when resources.roles.<key>.deploy is true",
                        )
                    )
                    continue
                raw_included_roles = role.get("includedRoles", [])
                included_roles = (
                    {str(value) for value in raw_included_roles}
                    if isinstance(raw_included_roles, list)
                    else set()
                )
                missing_roles = sorted(users_missing_from(included_roles, live_role_names | managed_role_names))
                raw_members = role.get("members", [])
                unknown_members = self._unknown_users(
                    {str(value) for value in raw_members} if isinstance(raw_members, list) else set(),
                    org_users,
                )
                exists = not users_missing_from({name}, live_role_names)
                problems = []
                if missing_roles:
                    problems.append(
                        "included role(s) do not exist and are not selected for deployment: "
                        f"{', '.join(missing_roles)}"
                    )
                if unknown_members:
                    problems.append(f"member(s) are not users in this organization: {', '.join(unknown_members)}")
                if not exists and (name_problem := role_name_problem(name)):
                    suggestion = re.sub(r"\W", "_", name)
                    if not suggestion[:1].isalpha():
                        suggestion = "role_" + suggestion.lstrip("_")
                    problems.append(
                        f"MotherDuck cannot create role {name!r}: a role name {name_problem}. "
                        f"Next: rename it, for example to {suggestion!r}"
                    )
                role_notes = "; ".join(problems)
                if not problems and role.get("mode") == "authoritative":
                    role_notes = self._authoritative_role_note(role, exists)
                records.append(
                    PlanRecord(
                        blueprint.name,
                        "role",
                        key,
                        name,
                        "error" if problems else ("update" if exists else "create"),
                        exists,
                        name if exists else None,
                        role_notes,
                    )
                )

            for key, flight in blueprint.flights.items():
                if flight.get("deploy") is False:
                    records.append(PlanRecord(
                        blueprint.name, "flight", key, str(flight["name"]), "validated_only",
                        None, str(flight["id"]) if flight.get("id") else None,
                        "set deploy: true in the intended target after reviewing the import",
                    ))
                    continue
                if flight.get("id"):
                    record = self._bound_resource_record(blueprint, "flight", key, flight)
                else:
                    record = self._existing_resource_record(
                        blueprint=blueprint,
                        type_name="flight",
                        key=key,
                        name=str(flight["name"]),
                        ids=self._list_flight_ids(str(flight["name"])),
                        duplicate_note="duplicate Flight name; expected 0 or 1",
                    )
                    if (
                        self._check_deploy_blockers and record.action == "update"
                        and not self._list_owned_flight_ids(record.name)
                    ):
                        record.action = "error"
                        record.notes = (
                            "a Flight with this name belongs to another owner, and only its creator can update it. "
                            "Next: deploy with that identity, or rename or delete the other Flight"
                            + breaking_change("flight-owned-by-someone-else")
                        )
                if (
                    self._check_deploy_blockers and record.action in {"create", "update"}
                    and (token_name := str(flight.get("accessTokenName", "")))
                ):
                    if problem := self._access_token_problem(token_name, f"{blueprint.name}.{key}"):
                        record.action = "error"
                        record.notes = problem
                github = flight.get("github")
                if isinstance(github, dict) and record.action in {"create", "update"}:
                    self._plan_github_flight(record, github, bound=bool(flight.get("id")))
                if self._check_deploy_blockers and record.action == "update":
                    self._check_github_link(record)
                self._plan_object_grants(
                    record, flight.get("grants"), "flight", live_role_names | managed_role_names, org_users,
                )
                records.append(record)

            for key, share in blueprint.shares.items():
                url = share_url(str(share["name"]))
                grants = share.get("grants")
                desired_grant_roles = (
                    {str(value) for value in grants.get("roles", [])}
                    if isinstance(grants, dict)
                    else set()
                )
                missing_grant_roles = sorted(
                    users_missing_from(desired_grant_roles, live_role_names | managed_role_names)
                )
                unknown_grant_users = self._unknown_users(
                    {str(value) for value in grants.get("users", [])} if isinstance(grants, dict) else set(),
                    org_users,
                )
                manages_share = "includePattern" in share or isinstance(grants, dict)
                if missing_grant_roles or unknown_grant_users:
                    action = "error"
                    problems = []
                    if missing_grant_roles:
                        problems.append(
                            "grant role(s) do not exist and are not selected for deployment: "
                            f"{', '.join(missing_grant_roles)}"
                        )
                    if unknown_grant_users:
                        problems.append(
                            f"grant user(s) are not users in this organization: {', '.join(unknown_grant_users)}"
                        )
                    notes = "; ".join(problems)
                elif url and manages_share:
                    action, notes = self._managed_share_plan(share)
                elif url:
                    action = "present"
                    notes = "share is available"
                elif can_produce[blueprint.name]:
                    action = "pending"
                    notes = "will be produced by a Flight configured with runOnDeploy"
                else:
                    action = "error"
                    notes = (
                        "share is missing and no Flight in this blueprint is configured with runOnDeploy. "
                        "Next: run the data-producing Flight first, or set runOnDeploy: true in its manifest"
                    )
                records.append(
                    PlanRecord(
                        blueprint=blueprint.name,
                        type="share",
                        key=key,
                        name=str(share["name"]),
                        action=action,
                        exists=bool(url),
                        id=url or None,
                        notes=notes,
                    )
                )

            for key, input_value in blueprint.inputs.items():
                share_name = str(input_value["name"])
                producer = str(input_value["blueprint"])
                output = str(input_value["output"])
                url = share_url(share_name)
                producer_selected = producer in selected_names
                if url:
                    action = "present"
                    notes = f"resolved from {producer}.{output}"
                elif producer_selected and can_produce.get(producer, False):
                    action = "pending"
                    notes = f"will be produced by selected blueprint {producer}.{output}"
                elif producer_selected:
                    action = "error"
                    notes = (
                        f"selected blueprint {producer}.{output} is missing and has no Flight configured "
                        "with runOnDeploy. Next: run the producer first, or set runOnDeploy: true on its Flight"
                    )
                else:
                    action = "error"
                    notes = (
                        f"required production output {producer}.{output} is not available. "
                        f"Next: deploy producer {producer!r} to the same target first, "
                        "or include it in --blueprints so its data is created before this dashboard"
                    )
                records.append(
                    PlanRecord(
                        blueprint=blueprint.name,
                        type="input",
                        key=key,
                        name=share_name,
                        action=action,
                        exists=bool(url),
                        id=url or None,
                        notes=notes,
                    )
                )

            for key, dive in blueprint.dives.items():
                record = self._dive_plan_record(blueprint, key, dive)
                self._plan_object_grants(
                    record, dive.get("grants"), "dive", live_role_names | managed_role_names, org_users,
                )
                records.append(record)

            for key, ctx in blueprint.contexts.items():
                records.append(
                    PlanRecord(
                        blueprint=blueprint.name,
                        type="context",
                        key=key,
                        name=Path(str(ctx["sourcePath"])).name,
                        action="validated_only",
                        exists=False,
                        id=None,
                        notes=(
                            "resources.context is deprecated and never deploys. "
                            "Next: move this file to resources.guides"
                        ),
                    )
                )
            for key, guide in blueprint.guides.items():
                reference_error = self._guide_reference_plan_error(
                    blueprint,
                    guide,
                    selected_names,
                )
                if reference_error:
                    records.append(
                        PlanRecord(
                            blueprint.name,
                            "guide",
                            key,
                            str(guide.get("title") or Path(str(guide["sourcePath"])).name),
                            "error",
                            None,
                            str(guide.get("id")) if guide.get("id") else None,
                            reference_error,
                        )
                    )
                else:
                    record = self._guide_plan_record(blueprint, key, guide)
                    self._plan_object_grants(
                        record, guide.get("grants"), "guide", live_role_names | managed_role_names, org_users,
                    )
                    records.append(record)
        return records

    def _build_cleanup_plan(
        self,
        rendered: list[RenderedBlueprint],
        rendered_branch_slug: str,
        *,
        branch: str | None = None,
        production: dict[str, RenderedBlueprint] | None = None,
        stable_target: str = "prod",
        stable_renders: dict[str, dict[str, RenderedBlueprint]] | None = None,
    ) -> list[PlanRecord]:
        with self._catalog_snapshot():
            return self._cleanup_plan_records(
                rendered, rendered_branch_slug, branch=branch, production=production,
                stable_target=stable_target, stable_renders=stable_renders,
            )

    def _cleanup_plan_records(
        self,
        rendered: list[RenderedBlueprint],
        rendered_branch_slug: str,
        *,
        branch: str | None,
        production: dict[str, RenderedBlueprint] | None,
        stable_target: str,
        stable_renders: dict[str, dict[str, RenderedBlueprint]] | None,
    ) -> list[PlanRecord]:
        if stable_renders is None:
            stable_renders = {stable_target: production} if production else {}

        def stable_names(blueprint_name: str, group: str, key: str, field: str) -> list[tuple[str, str]]:
            names: list[tuple[str, str]] = []
            for target_name, blueprints in stable_renders.items():
                stable_blueprint = blueprints.get(blueprint_name)
                resources = getattr(stable_blueprint, group) if stable_blueprint else {}
                value = resources.get(key, {}).get(field) if isinstance(resources, dict) else None
                if value is not None:
                    names.append((target_name, str(value)))
            return names

        def scope_error(resource_type: str, name: str, blueprint_name: str, group: str, key: str, field: str) -> str | None:
            return self._preview_scope_error(
                resource_type,
                name,
                branch,
                rendered_branch_slug,
                None,
                stable_target,
                stable_names=stable_names(blueprint_name, group, key, field),
            )

        records: list[PlanRecord] = []
        dependency_safe = list(reversed(rendered))
        for blueprint in dependency_safe:
            for key in reversed(self._guide_deployment_order(blueprint)):
                guide = blueprint.guides[key]
                if not guide.get("deploy") or not guide.get("cleanup", True):
                    continue
                title = str(guide["title"])
                topic = str(guide.get("topic", ""))
                # Guides are found by title and topic, and validation accepts the branch slug in either.
                safety_error = scope_error("Guide", title, blueprint.name, "guides", key, "title")
                if safety_error and topic and scope_error("Guide", topic, blueprint.name, "guides", key, "topic") is None:
                    safety_error = None
                if safety_error:
                    records.append(
                        self._cleanup_record(blueprint, "guide", key, title, "error", None, None, safety_error)
                    )
                    continue
                ids = self._list_guide_ids(title, topic)
                if not ids:
                    records.append(self._cleanup_record(blueprint, "guide", key, title, "missing", False, None))
                else:
                    for resource_id in ids:
                        records.append(
                            self._cleanup_record(blueprint, "guide", key, title, "delete", True, resource_id)
                        )

        for blueprint in dependency_safe:
            for key, dive in blueprint.dives.items():
                if dive.get("deploy") is False:
                    continue
                title = str(dive["title"])
                safety_error = scope_error("Dive", title, blueprint.name, "dives", key, "title")
                if safety_error:
                    records.append(
                        self._cleanup_record(blueprint, "dive", key, title, "error", None, None, safety_error)
                    )
                    continue
                ids = self._list_dive_ids(title)
                if not ids:
                    records.append(self._cleanup_record(blueprint, "dive", key, title, "missing", False, None))
                else:
                    for resource_id in ids:
                        records.append(self._cleanup_record(blueprint, "dive", key, title, "delete", True, resource_id))

        for blueprint in dependency_safe:
            for key, flight in blueprint.flights.items():
                if flight.get("deploy") is False:
                    continue
                name = str(flight["name"])
                safety_error = scope_error("Flight", name, blueprint.name, "flights", key, "name")
                if safety_error:
                    records.append(
                        self._cleanup_record(blueprint, "flight", key, name, "error", None, None, safety_error)
                    )
                    continue
                ids = self._list_flight_ids(name)
                if not ids:
                    records.append(self._cleanup_record(blueprint, "flight", key, name, "missing", False, None))
                else:
                    github = flight.get("github")
                    if isinstance(github, dict) and len(ids) != 1:
                        records.append(self._cleanup_record(
                            blueprint, "flight", key, name, "error", True, None, "ambiguous GitHub Flight name",
                        ))
                        continue
                    for resource_id in ids:
                        record = self._cleanup_record(blueprint, "flight", key, name, "delete", True, resource_id)
                        if isinstance(github, dict):
                            self._check_github_origin(record, github, bound=False)
                        records.append(record)

        for blueprint in dependency_safe:
            for key, share in blueprint.shares.items():
                if not share.get("cleanup", True):
                    continue

                share_name = str(share["name"])
                database_name = str(share["database"])
                share_safety_error = scope_error("share", share_name, blueprint.name, "shares", key, "name")
                if share_safety_error:
                    records.append(
                        self._cleanup_record(
                            blueprint,
                            "share",
                            key,
                            share_name,
                            "error",
                            None,
                            None,
                            share_safety_error,
                        )
                    )
                    continue

                share_url = self._find_share_url(share_name)
                if share_url:
                    records.append(self._cleanup_record(blueprint, "share", key, share_name, "drop_share", True, share_url))
                else:
                    records.append(self._cleanup_record(blueprint, "share", key, share_name, "missing", False, None))

                if not share.get("dropDatabase", False):
                    continue

                database_safety_error = scope_error(
                    "database", database_name, blueprint.name, "shares", key, "database"
                )
                if database_safety_error:
                    records.append(
                        self._cleanup_record(
                            blueprint,
                            "database",
                            key,
                            database_name,
                            "error",
                            None,
                            None,
                            database_safety_error,
                        )
                    )
                    continue

                records.append(
                    self._cleanup_record(
                        blueprint,
                        "database",
                        key,
                        database_name,
                        "drop_database",
                        True,
                        None,
                        "database existence is not inspected; cleanup uses DROP DATABASE IF EXISTS",
                    )
                )
        return records

    @staticmethod
    def _preview_scope_error(
        resource_type: str,
        name: str,
        branch: str | None,
        rendered_branch_slug: str,
        production_name: str | None,
        stable_target: str = "prod",
        *,
        stable_names: list[tuple[str, str]] | None = None,
    ) -> str | None:
        candidates = list(stable_names or [])
        if production_name is not None:
            candidates.insert(0, (stable_target, production_name))
        for target_name, stable_name in candidates:
            if name == stable_name:
                if target_name == OTHER_BRANCH_PREVIEW:
                    return (
                        f"refusing to delete preview {resource_type} because its name does not change with the "
                        f"branch, so other previews share it: {name}."
                        + breaking_change("preview-cleanup-fixed-names")
                    )
                stable_label = "production" if target_name == "prod" else target_name
                return f"refusing to delete preview {resource_type} because it matches {stable_label}: {name}"
        branch_markers = {rendered_branch_slug}
        if branch:
            branch_markers.add(branch)
        # The marker must be a whole delimited token so e.g. branch "main" never
        # authorizes deleting "domain_data".
        if not any(contains_branch_marker(name, marker) for marker in branch_markers):
            action = "drop" if resource_type in {"share", "database"} else "delete"
            return f"refusing to {action} preview {resource_type} without branch slug {rendered_branch_slug}"
        return None

    def _existing_resource_record(
        self,
        *,
        blueprint: RenderedBlueprint,
        type_name: str,
        key: str,
        name: str,
        ids: list[str],
        duplicate_note: str,
    ) -> PlanRecord:
        if not ids:
            return PlanRecord(blueprint.name, type_name, key, name, "create", False, None)
        if len(ids) == 1:
            return PlanRecord(
                blueprint.name, type_name, key, name, "update", True, ids[0],
                self._name_match_note(type_name.title(), name),
            )
        return PlanRecord(blueprint.name, type_name, key, name, "error", True, ",".join(ids), duplicate_note)

    def _name_match_note(self, type_label: str, name: str, existing: str = "") -> str:
        """Explain name-based adoption on stable targets, where ``id`` binding is available."""
        if self.target == "preview":
            return existing
        note = (
            f"matched existing {type_label} '{name}' by name; bind it with `id` "
            "(see make export / md-blueprints import) so another tool cannot own it silently"
        )
        return f"{existing}; {note}" if existing else note

    def _bound_resource_record(
        self, blueprint: RenderedBlueprint, kind: str, key: str, resource: dict[str, object],
    ) -> PlanRecord:
        resource_id = str(resource["id"])
        name = str(resource.get("name", resource.get("title", key)))
        record = PlanRecord(blueprint.name, kind, key, name, "error", False, resource_id)
        id_column = "flight_id" if kind == "flight" else "id"
        status_column = ", status" if kind == "dive" else ""
        try:
            rows = self._query_rows(
                f"SELECT {id_column}, owner_name{status_column} FROM MD_GET_{kind.upper()}("
                f"{id_column} := {sql_string(resource_id)}::UUID)"
            )
        except CommandError:
            record.notes = f"configured {kind.title()} id is missing or inaccessible; refusing to create a replacement"
            return record
        if len(rows) != 1 or str(rows[0][0]) != resource_id:
            record.notes = f"configured {kind.title()} id does not exist; refusing to create a replacement"
            return record
        record.exists = True
        live_owner = str(rows[0][1]) if len(rows[0]) > 1 and rows[0][1] is not None else ""
        if resource.get("owner") and str(resource["owner"]) != live_owner:
            record.notes = "live owner differs from the imported owner; review identity before deployment"
            return record
        if kind == "flight":
            current = self._sql("SELECT current_user").strip()
            if not live_owner or current != live_owner:
                record.notes = "only the Flight creator can update it; use its owner's deployment identity"
                return record
        record.action = "update"
        record.notes = "bound to existing id; no name-based fallback"
        if kind == "dive":
            record.current_status = str(rows[0][2]).lower() if rows[0][2] is not None else None
            record.desired_status = str(resource["status"]) if resource.get("status") else None
        return record

    def _dive_plan_record(
        self,
        blueprint: RenderedBlueprint,
        key: str,
        dive: dict[str, object],
    ) -> PlanRecord:
        title = str(dive["title"])
        if dive.get("deploy") is False:
            return PlanRecord(
                blueprint.name, "dive", key, title, "validated_only", None,
                str(dive["id"]) if dive.get("id") else None,
                "set deploy: true in the intended target after reviewing the import",
            )
        if dive.get("id"):
            return self._bound_resource_record(blueprint, "dive", key, dive)
        desired_status_value = dive.get("status")
        desired_status = str(desired_status_value) if desired_status_value is not None else None
        states = self._list_dive_states(title)
        if not states:
            notes = "endorsing requires an organization admin" if desired_status == "endorsed" else ""
            return PlanRecord(
                blueprint.name,
                "dive",
                key,
                title,
                "create",
                False,
                None,
                notes,
                desired_status=desired_status,
            )
        if len(states) == 1:
            dive_id, current_status = states[0]
            notes = ""
            if current_status == "endorsed" and desired_status not in {None, "endorsed"}:
                notes = "moving off endorsed may be one-way unless the deployer is an organization admin"
            elif desired_status == "endorsed" and current_status != "endorsed":
                notes = "endorsing requires an organization admin"
            elif current_status == "endorsed":
                notes = "content update remains endorsed"
            notes = self._name_match_note("Dive", title, notes)
            return PlanRecord(
                blueprint.name,
                "dive",
                key,
                title,
                "update",
                True,
                dive_id,
                notes,
                current_status=current_status,
                desired_status=desired_status,
            )
        return PlanRecord(
            blueprint.name,
            "dive",
            key,
            title,
            "error",
            True,
            ",".join(state[0] for state in states),
            "duplicate Dive title; expected 0 or 1",
            desired_status=desired_status,
        )

    def _guide_plan_record(
        self,
        blueprint: RenderedBlueprint,
        key: str,
        guide: dict[str, object],
    ) -> PlanRecord:
        if not guide.get("deploy"):
            name = str(guide.get("title") or Path(str(guide["sourcePath"])).name)
            return PlanRecord(
                blueprint.name,
                "guide",
                key,
                name,
                "validated_only",
                False,
                None,
                "set deploy: true to publish this Guide",
            )

        title = str(guide["title"])
        if guide.get("id"):
            return self._plan_guide_access(self._bound_resource_record(blueprint, "guide", key, guide), guide)
        ids = self._list_guide_ids(title, str(guide.get("topic", "")))
        if not ids:
            return PlanRecord(blueprint.name, "guide", key, title, "create", False, None)
        if len(ids) == 1:
            return self._plan_guide_access(PlanRecord(
                blueprint.name, "guide", key, title, "update", True, ids[0], self._name_match_note("Guide", title),
            ), guide)
        return PlanRecord(
            blueprint.name,
            "guide",
            key,
            title,
            "error",
            True,
            ",".join(ids),
            "duplicate Guide topic/title; set id explicitly",
        )

    def _plan_guide_access(self, record: PlanRecord, guide: dict[str, object]) -> PlanRecord:
        """Check Builder ownership and distinguish organization access from named grants."""
        if record.action != "update" or not record.id:
            return record
        owner = self._guide_sharing_owner if self._shares_guide(guide) else None
        try:
            rows = self._query_rows(f"SELECT access, owner_name FROM MD_GET_GUIDE(id := {sql_string(record.id)}::UUID)")
        except CommandError:
            if owner is not None:
                raise
            rows = []
        if owner is not None and (len(rows) != 1 or len(rows[0]) < 2 or rows[0][1] != owner):
            record.action = "error"
            record.notes = "Builders can share only Guides they own. Use the Guide owner's deployment identity"
            return record
        desired = guide.get("access", "user")
        live = rows[0][0] if len(rows) == 1 and rows[0] else None
        if live != desired:
            record.access_issues.append(f"access is {live or 'unknown'}, expected {desired}")
            if live == "organization":
                note = (
                    "deploy removes organization access. Named grants are separate. "
                    "Set access: organization to keep it shared"
                )
            elif live == "user":
                note = "deploy shares this Guide with the organization"
            else:
                note = "could not read live Guide access"
            record.notes = "; ".join(part for part in (record.notes, note) if part)
        return record

    def _guide_reference_plan_error(
        self,
        blueprint: RenderedBlueprint,
        guide: dict[str, object],
        selected_names: set[str],
    ) -> str | None:
        if not guide.get("deploy"):
            return None
        references = guide.get("references", [])
        if not isinstance(references, list):
            return "Guide references must be an array"

        for reference in references:
            if not isinstance(reference, dict) or reference.get("type") == "catalog":
                continue
            reference_type = str(reference["type"])
            if reference.get("uuid"):
                uuid_value = str(reference["uuid"])
                ids = self._resource_ids_by_uuid(reference_type, uuid_value)
                if len(ids) != 1:
                    return (
                        f"Guide {reference_type} reference {uuid_value} does not resolve "
                        "to exactly one live resource"
                    )
                continue

            producer_name = str(reference.get("blueprint", blueprint.name))
            producer = self.rendered_by_name.get(producer_name)
            if producer is None:
                return f"Guide reference blueprint {producer_name!r} is not available"
            resource_key = str(reference["resource"])
            selected_resource_will_deploy = producer_name in selected_names
            group = {"flight": producer.flights, "dive": producer.dives, "guide": producer.guides}[reference_type]
            selected_resource_will_deploy = selected_resource_will_deploy and bool(
                group[resource_key].get("deploy", reference_type != "guide")
            )
            if selected_resource_will_deploy:
                continue

            ids = self._resource_ids_for_reference(reference_type, producer, resource_key)
            if len(ids) != 1:
                return (
                    f"Guide reference {producer_name}.{reference_type}.{resource_key} "
                    f"resolved to {len(ids)} live resources; expected exactly one"
                )
        return None

    def _resource_ids_by_uuid(self, reference_type: str, uuid_value: str) -> list[str]:
        uuid_sql = f"{sql_string(uuid_value)}::UUID"
        try:
            if reference_type == "dive":
                rows = self._query_rows(f"SELECT id FROM MD_GET_DIVE(id := {uuid_sql})")
            elif reference_type == "flight":
                rows = self._query_rows(
                    f"SELECT flight_id FROM MD_GET_FLIGHT(flight_id := {uuid_sql})"
                )
            else:
                rows = self._get_guide_rows_by_id(uuid_value)
        except CommandError as exc:
            # A deleted resource becomes a plan error for the reference, like a missing Guide.
            message = str(exc).lower()
            if "does not exist" in message or "not found" in message:
                return []
            raise
        return [str(row[0]) for row in rows]

    def _resource_ids_for_reference(
        self,
        reference_type: str,
        producer: RenderedBlueprint,
        resource_key: str,
    ) -> list[str]:
        group = {"flight": producer.flights, "dive": producer.dives, "guide": producer.guides}[reference_type]
        if group[resource_key].get("id"):
            return self._resource_ids_by_uuid(reference_type, str(group[resource_key]["id"]))
        if reference_type == "dive":
            return [
                state[0]
                for state in self._list_dive_states(str(producer.dives[resource_key]["title"]))
            ]
        if reference_type == "flight":
            return self._list_flight_ids(str(producer.flights[resource_key]["name"]))

        referenced_guide = producer.guides[resource_key]
        return self._list_guide_ids(
            str(referenced_guide["title"]),
            str(referenced_guide.get("topic", "")),
        )

    def _get_guide_rows_by_id(self, guide_id: str) -> list[tuple[object, ...]]:
        try:
            return self._query_rows(
                f"SELECT id FROM MD_GET_GUIDE(id := {sql_string(guide_id)}::UUID)"
            )
        except CommandError as exc:
            message = str(exc).lower()
            if "does not exist" in message or "not found" in message:
                return []
            raise

    def _cleanup_record(
        self,
        blueprint: RenderedBlueprint,
        type_name: str,
        key: str,
        name: str,
        action: str,
        exists: bool | None,
        record_id: str | None,
        notes: str = "",
    ) -> PlanRecord:
        return PlanRecord(blueprint.name, type_name, key, name, action, exists, record_id, notes)

    def _index_by_resource(self, records: list[PlanRecord]) -> dict[tuple[str, str, str], PlanRecord]:
        index: dict[tuple[str, str, str], PlanRecord] = {}
        for record in records:
            index.setdefault((record.blueprint, record.type, record.key), record)
        return index

    def _deploy_blueprint(
        self,
        blueprint: RenderedBlueprint,
        target: str,
        plan_index: dict[tuple[str, str, str], PlanRecord],
    ) -> str | None:
        """Deploy one package and return its preview links as Markdown."""
        print(f"Deploying blueprint '{blueprint.name}' to {target}...", file=sys.stderr)
        flight_rows: list[str] = []
        share_rows: list[str] = []
        dive_rows: list[str] = []
        guide_rows: list[str] = []

        for key, flight in blueprint.flights.items():
            if flight.get("deploy") is False:
                continue
            print(f"Deploying Flight {blueprint.name}.{key}...", file=sys.stderr)
            row = self._deploy_flight(flight, target, plan_index[(blueprint.name, "flight", key)])
            if row:
                flight_rows.append(row)

        for share in blueprint.shares.values():
            url = self._wait_for_share(str(share["name"]))
            self._reconcile_share(share)
            if target == "preview":
                # GitHub drops links with an md: scheme, so show the share URL as copyable code.
                share_rows.append(f"| {PlanFormatter._escape_cell(share['name'])} | `{url}` |")

        for key, dive in blueprint.dives.items():
            if dive.get("deploy") is False:
                continue
            print(f"Deploying Dive {blueprint.name}.{key}...", file=sys.stderr)
            row = self._deploy_dive(
                dive,
                blueprint.shares,
                blueprint.inputs,
                target,
                plan_index[(blueprint.name, "dive", key)],
            )
            if row:
                dive_rows.append(row)

        for key in self._guide_deployment_order(blueprint):
            guide = blueprint.guides[key]
            if not guide.get("deploy"):
                continue
            print(f"Deploying Guide {blueprint.name}.{key}...", file=sys.stderr)
            row = self._deploy_guide(
                blueprint,
                guide,
                target,
                plan_index[(blueprint.name, "guide", key)],
            )
            if row:
                guide_rows.append(row)

        if target != "preview":
            return None

        sections = [
            self._format_section("Flights", "| Flight | ID | Run started |", "|--------|----|-------------|", flight_rows),
            self._format_section("Shares", "| Share | URL |", "|-------|-----|", share_rows),
            self._format_section("Dives", "| Dive | Status | Link |", "|------|--------|------|", dive_rows),
            self._format_section("Guides", "| Guide | ID |", "|-------|----|", guide_rows),
        ]
        body = [section for section in sections if section]
        return "\n\n".join([f"#### {blueprint.title}", *body]) if body else None

    @staticmethod
    def _format_section(title: str, header: str, separator: str, rows: list[str]) -> str:
        if not rows:
            return ""
        return "\n".join([f"##### {title}", "", header, separator, *rows])

    def _preflight_github_flights(self, rendered: list[RenderedBlueprint]) -> None:
        requested = {
            str(github["repository"]).lower()
            for blueprint in rendered for flight in blueprint.flights.values()
            if flight.get("deploy") is not False and isinstance(github := flight.get("github"), dict)
        }
        if not requested:
            return
        try:
            rows = self._query_rows(
                "SELECT repo.repo_full_name FROM (SELECT unnest(repositories) AS repo "
                "FROM MD_LIST_GITHUB_INSTALLATIONS() WHERE status = 'active')"
            )
        except CommandError as exc:
            raise CommandError(
                "Cannot check GitHub access. Use make install-deploy or a current MotherDuck extension "
                f"for DuckDB 2.0.1 and check permission to list GitHub installations. {exc}"
            ) from exc
        missing = requested - {str(row[0]).lower() for row in rows}
        if missing:
            raise ValidationError(
                "No active MotherDuck GitHub App installation lists: " + ", ".join(sorted(missing))
                + ". Check the organization's installation and repository access before deploying."
            )

    def _plan_github_flight(self, record: PlanRecord, github: dict[str, object], *, bound: bool) -> None:
        source = github_flight_source(github)
        parts = ["source, requirements and chart"]
        if github.get("includeConfig"):
            parts.append("config and secrets, token, timeout and size")
        if github.get("includeSchedule"):
            parts.append("schedule")
        note = f"read {', '.join(parts)} from GitHub {source} at deploy time (folder contents not checked by plan)"
        record.notes = "; ".join(filter(None, (record.notes, note)))
        if record.id:
            self._check_github_origin(record, github, bound=bound)

    def _check_github_origin(self, record: PlanRecord, github: dict[str, object], *, bound: bool) -> None:
        # Cleanup can remove a previous commit of the same preview, never an unrelated Flight.
        flight_id = sql_string(record.id)
        rows = self._query_rows(
            "SELECT flight_id, flight_name, owner_name, current_version, schedule_cron "
            f"FROM MD_GET_FLIGHT(flight_id := {flight_id}::UUID)"
        )
        if (
            len(rows) != 1 or str(rows[0][0]) != record.id
            or not rows[0][2] or rows[0][2] != self._sql("SELECT current_user")
        ):
            record.action = "error"
            record.notes = "cannot confirm the GitHub Flight identity and owner"
            return
        _, name, _, version, cron = rows[0]
        if self.target == "preview" and cron:
            record.action = "error"
            record.notes = "remove the existing preview Flight schedule before using a GitHub source"
            return
        if not str(version).isdecimal() or int(str(version)) < 1:
            raise CommandError(f"Cannot determine the current version of Flight {record.id}")
        origins = self._query_rows(
            "SELECT flight_id, flight_version, origin.github.repo_full_name, origin.github.path, origin.github.commit_sha "
            f"FROM MD_GET_FLIGHT_VERSION(flight_id := {flight_id}::UUID, version_number := {version}::UINTEGER)"
        )
        if len(origins) != 1 or str(origins[0][0]) != record.id or str(origins[0][1]) != str(version):
            raise CommandError(f"Cannot confirm the origin of Flight {record.id} version {version}")
        _, _, repo, path, sha = origins[0]
        same_folder = str(repo).lower() == str(github["repository"]).lower() and path == github.get("path", "")
        if not bound and (not same_folder or name != record.name):
            record.action = "error"
            record.notes = "name matches a different source or changed during lookup. Check the Flight before proceeding"
        elif record.action != "delete" and (
            not same_folder or str(sha).lower() != str(github["commit"]).lower() or name != record.name
        ):
            record.source_issue = f"live Flight name or origin differs from {github_flight_source(github)}"
            record.notes += "; " + record.source_issue

    def _check_github_link(self, record: PlanRecord) -> None:
        """Stop before any write when a push to GitHub also updates the Flight.

        MotherDuck refuses to change what a link syncs unless the link is paused, and refuses a named folder
        outright, so the deploy would otherwise fail after earlier resources changed.
        """
        try:
            rows = self._query_rows(
                "SELECT github_link.state, github_link.repo_full_name, github_link.ref, github_link.path "
                f"FROM MD_GET_FLIGHT(flight_id := {sql_string(record.id)}::UUID)"
            )
        except CommandError as exc:
            if GITHUB_LINK_UNAVAILABLE.search(str(exc)):
                return  # MotherDuck still refuses the edit itself, and names the link.
            raise
        if len(rows) != 1:
            raise CommandError(f"Cannot read the GitHub link of Flight {record.id}")
        state, repo, ref, path = rows[0]
        if state is None:
            return
        folder = f"{repo}@{re.sub('^refs/(?:heads|tags)/', '', str(ref))}" + (f":{path}" if path else "")
        if state == "paused":
            note = f"paused GitHub link to {folder}: resuming it replaces what this deploy writes"
        else:
            record.action = "error"
            note = (
                f"linked to GitHub folder {folder} (state: {state}), so pushes there update this Flight and MotherDuck "
                "refuses other changes to what the link syncs. Next: to keep GitHub as the source, set "
                f"targets.{self.target}.deploy: false on this Flight, which leaves its other targets enabled, or "
                f"run `motherduck github flight unlink {record.id}` to deploy it from Blueprints"
                + breaking_change("flight-github-link")
            )
        record.notes = "; ".join(filter(None, (record.notes, note)))

    def _sync_github_flight(self, name: str, github: dict[str, object], plan: PlanRecord) -> str:
        # The service reads the immutable commit, writes the version and may post a check.
        # Never retry this operation or follow it with an inline update (which drops origin).
        args = [
            f"github := {sql_string(github_flight_source(github))}",
            f"name := {sql_string(name)}",
            f"include_config := {str(bool(github.get('includeConfig'))).lower()}",
            f"include_schedule := {str(bool(github.get('includeSchedule'))).lower()}",
        ]
        if plan.action == "update" and plan.id:
            args.append(f"flight_id := {sql_string(plan.id)}::UUID")
            function = "MD_UPDATE_FLIGHT_FROM_GITHUB"
        elif plan.action == "create":
            function = "MD_CREATE_FLIGHT_FROM_GITHUB"
        else:
            raise ValidationError(f"Cannot deploy GitHub Flight {name} with plan action {plan.action}")
        rows = self._query_rows(
            "SELECT flight_id, flight_name, github.repo_full_name, github.path, github.commit_sha, schedule_cron "
            f"FROM {function}({', '.join(args)})"
        )
        if len(rows) == 1 and len(rows[0]) == 6:
            flight_id, returned_name, repo, path, sha, cron = rows[0]
            if (
                returned_name == name and (not plan.id or str(flight_id) == plan.id)
                and str(repo).lower() == str(github["repository"]).lower()
                and path == github.get("path", "") and str(sha).lower() == str(github["commit"]).lower()
                and (self.target != "preview" or not cron)
            ):
                try:
                    return str(UUID(str(flight_id)))
                except ValueError:
                    pass
        raise CommandError(
            f"Could not confirm GitHub sync for Flight {name}. A write may have succeeded. "
            "No grants or run attempted for this Flight. Inspect its version before retrying."
        )

    def _sync_local_flight(self, flight: dict[str, object], plan: PlanRecord, config_sql: str) -> str:
        name = str(flight["name"])
        name_sql = sql_string(name)
        raw_secrets = flight.get("secrets", [])
        secrets = list(raw_secrets) if isinstance(raw_secrets, list) else []
        source_sql = f"(SELECT content FROM read_text({sql_string(flight['sourcePath'])}))"
        requirements_sql = f"(SELECT content FROM read_text({sql_string(flight['requirementsPath'])}))"
        schedule_cron = str(flight.get("scheduleCron", ""))
        schedule_arg = f'"schedule_cron" => {sql_string(schedule_cron)}'
        common_args = [
            schedule_arg,
            f'"flight_secret_names" => {sql_array(secrets)}',
            f'"config" => {config_sql}',
            f'"name" => {name_sql}',
            '"source_code" => getvariable(\'source_code\')',
            '"requirements_txt" => getvariable(\'requirements_txt\')',
        ]
        if flight.get("manageSchedule") is False and plan.action == "update":
            common_args.remove(schedule_arg)
        access_token_name = str(flight.get("accessTokenName", ""))
        if access_token_name:
            common_args.insert(3, f'"access_token_name" => {sql_string(access_token_name)}')
        if "maxRuntimeSec" in flight:
            common_args.insert(3, f'"max_runtime_sec" => {int(str(flight["maxRuntimeSec"]))}::UINTEGER')
        # Omitted means the plan default on create and the current size on update.
        if instance_type := str(flight.get("instanceType", "")):
            common_args.insert(3, f'"instance_type" => {sql_string(instance_type)}')
        # Without a chart file the live chart stays as it is; an empty file clears it, as the CLI does.
        variables_sql = (
            f"SET VARIABLE source_code = {source_sql}; "
            f"SET VARIABLE requirements_txt = {requirements_sql}; "
        )
        if chart_path := str(flight.get("chartPath", "")):
            variables_sql += f"SET VARIABLE flight_chart = (SELECT content FROM read_text({sql_string(chart_path)})); "
            common_args.append("\"metadata\" => MAP {'chart': getvariable('flight_chart')}")
        common_args_sql = ", ".join(common_args)

        if plan.action == "create":
            print(f"  Creating new flight '{name}'...", file=sys.stderr)
            try:
                self._sql(f"{variables_sql}FROM MD_CREATE_FLIGHT({common_args_sql});")
            except CommandError as exc:
                if "already exists" not in str(exc) or "Flight with name" not in str(exc):
                    raise
                # The plan found no such Flight, so an earlier attempt of this statement probably reached
                # MotherDuck before its connection was retried.
                flight_id = self._wait_for_created_flight(name, exc)
                print(f"  Flight '{name}' already exists ({flight_id}). Updating it...", file=sys.stderr)
                self._update_local_flight(flight_id, variables_sql, common_args, schedule_arg, schedule_cron)
                return flight_id
            ids = self._list_owned_flight_ids(name)
            if len(ids) != 1:
                raise CommandError(f"Expected one Flight named {name} after create, found {len(ids)}")
            flight_id = ids[0]
        elif plan.action == "update":
            print(f"  Updating existing flight '{name}' ({plan.id})...", file=sys.stderr)
            flight_id = str(plan.id)
            self._update_local_flight(flight_id, variables_sql, common_args, schedule_arg, schedule_cron)
        else:
            raise ValidationError(f"Cannot deploy Flight {name} with plan action {plan.action}")

        return flight_id

    def _update_local_flight(
        self, flight_id: str, variables_sql: str, args: list[str], schedule_arg: str, schedule_cron: str,
    ) -> None:
        update = f"{variables_sql}FROM MD_UPDATE_FLIGHT(\"flight_id\" => '{flight_id}'::UUID, "
        try:
            self._sql(f"{update}{', '.join(args)});")
        except CommandError as exc:
            if schedule_cron or "Cannot clear schedule: Flight has no schedule" not in str(exc):
                raise
            self._sql(f"{update}{', '.join(arg for arg in args if arg != schedule_arg)});")

    def _wait_for_created_flight(self, name: str, error: CommandError) -> str:
        """Find the Flight that blocks a create. MotherDuck lists a new Flight only once it is ready."""
        for index in range(FLIGHT_CREATE_LOOKUP_ATTEMPTS):
            if index:
                time.sleep(FLIGHT_CREATE_LOOKUP_SLEEP_SECONDS)
            # Names are unique per owner, so an owned match is the Flight that MotherDuck reported.
            if ids := self._list_owned_flight_ids(name):
                return ids[0]
        raise CommandError(
            f"{error}. No Flight named {name!r} is listed for this identity, so its creation may still be in "
            "progress. Next: wait a minute, then rerun the deployment."
        ) from error

    def _deploy_flight(self, flight: dict[str, object], target: str, plan: PlanRecord) -> str | None:
        name = str(flight["name"])
        github = flight.get("github")
        if isinstance(github, dict):
            flight_id = self._sync_github_flight(name, github, plan)
            run_config = ""  # Run with the deployed version's config.
        else:
            raw_config = flight.get("config", {})
            config = {str(key): value for key, value in raw_config.items()} if isinstance(raw_config, dict) else {}
            config_sql = sql_map(config)
            flight_id = self._sync_local_flight(flight, plan, config_sql)
            run_config = f'"config" => {config_sql}, '
        plan.id = flight_id
        grants = flight.get("grants")
        if isinstance(grants, dict):
            self._reconcile_object_grants("flight", flight_id, grants)
        run_started = False
        if flight.get("runOnDeploy", False):
            print(f"  Starting flight run for '{name}'...", file=sys.stderr)
            submitted_run = self._sql(
                f"SELECT run_number FROM MD_RUN_FLIGHT({run_config}\"flight_id\" => '{flight_id}'::UUID);"
            ).strip()
            if not submitted_run.isdecimal() or int(submitted_run) < 1:
                raise CommandError("Flight run was submitted but returned no valid run number. No retry was attempted.")
            run_number = int(submitted_run)
            run_started = True
            if flight.get("waitForRun", False) == "success":
                max_runtime = flight.get("maxRuntimeSec")
                self._wait_for_flight_run_success(
                    flight_id,
                    run_number,
                    max_runtime_sec=max_runtime if isinstance(max_runtime, int) else None,
                    name=name,
                )

        return (
            f"| {PlanFormatter._escape_cell(name)} | {flight_id} | {str(run_started).lower()} |"
            if target == "preview" else None
        )

    def _flight_run_status(self, flight_id: str, run_number: int) -> str:
        # MD_GET_FLIGHT_RUN is unavailable before DuckDB 1.5.5. The paginated
        # listing works on both runtimes and must match the submitted run exactly.
        offset = 0
        previous_last: int | None = None
        while True:
            rows = self._query_rows(
                "SELECT run_number, status FROM MD_LIST_FLIGHT_RUNS("
                f"flight_id := '{flight_id}'::UUID, \"limit\" := 100, \"offset\" := {offset})"
            )
            for number, status in rows:
                if int(str(number)) == run_number:
                    return str(status).removeprefix("RUN_STATUS_")
            if len(rows) < 100:
                return ""
            last = int(str(rows[-1][0]))
            if previous_last is not None and last >= previous_last:
                raise CommandError("Flight run pagination did not advance. No new run was submitted.")
            previous_last = last
            offset += len(rows)

    @staticmethod
    def _flight_run_poll_attempts(sleep_seconds: int, max_runtime_sec: int | None) -> int:
        if os.environ.get("FLIGHT_RUN_POLL_ATTEMPTS") is not None:
            return max(1, env_int("FLIGHT_RUN_POLL_ATTEMPTS", 1))
        attempts = FLIGHT_RUN_DEFAULT_POLL_ATTEMPTS
        if max_runtime_sec and max_runtime_sec > 0:
            # Allow the Flight's own runtime cap plus time to queue and start.
            derived = math.ceil((max_runtime_sec + FLIGHT_RUN_START_GRACE_SECONDS) / max(1, sleep_seconds))
            attempts = max(attempts, derived)
        return attempts

    def _wait_for_flight_run_success(
        self,
        flight_id: str,
        run_number: int,
        *,
        max_runtime_sec: int | None = None,
        name: str | None = None,
    ) -> None:
        sleep_seconds = env_int("FLIGHT_RUN_POLL_SLEEP_SECONDS", 10, minimum=0)
        attempts = self._flight_run_poll_attempts(sleep_seconds, max_runtime_sec)
        label = f"Flight '{name}' ({flight_id})" if name else f"Flight {flight_id}"

        for index in range(attempts):
            status = self._flight_run_status(flight_id, run_number)
            if status == "SUCCEEDED":
                return
            if status in {"FAILED", "CANCELLED"}:
                try:
                    records = [
                        json.loads(str(row[0])) for row in self._query_rows(
                            "SELECT to_json(entry) FROM MD_GET_FLIGHT_LOGS("
                            f"flight_id := '{flight_id}'::UUID, run_number := {run_number}) entry"
                        )
                    ]
                    records.sort(key=lambda entry: entry.get("line_number") or 0)
                    # DuckDB <1.5.5 returns one `logs` field. Newer runtimes return
                    # one `line` per row. Keep the failure message bounded in both.
                    logs = "\n".join(str(entry.get("line", entry.get("logs")) or "") for entry in records)[-4000:]
                except (CommandError, ValueError, TypeError, AttributeError) as exc:
                    logs = f"Logs unavailable: {exc}"
                raise CommandError(
                    f"{label} run {run_number} ended with {status}. Log tail:\n{logs}\n"
                    f"Next: read the full log with `motherduck flight logs --flight {flight_id} --run {run_number} "
                    "--tail 1000`, fix the Flight, and deploy again."
                )
            if index < attempts - 1:
                time.sleep(sleep_seconds)

        # The loop sleeps between polls only, not after the last one.
        waited = (attempts - 1) * sleep_seconds
        raise CommandError(
            f"Timed out after about {waited}s waiting for {label} run {run_number} to succeed "
            "(waitForRun: success). Already applied: roles, earlier blueprints and resources in this "
            f"deployment, and this Flight's source and settings; run {run_number} was started and was not "
            "cancelled. Not applied: the shares, Dives, and Guides that follow this Flight, and the postcheck. "
            f"Next: check run {run_number} in MotherDuck and rerun the deployment once it succeeds. If the "
            "run legitimately takes longer, set maxRuntimeSec on the Flight (the wait follows it) or raise "
            "FLIGHT_RUN_POLL_ATTEMPTS / FLIGHT_RUN_POLL_SLEEP_SECONDS."
        )

    def _wait_for_share(self, share_name: str) -> str:
        attempts = max(1, env_int("SHARE_RESOLVE_ATTEMPTS", 18))
        sleep_seconds = env_int("SHARE_RESOLVE_SLEEP_SECONDS", 10, minimum=0)

        for index in range(attempts):
            url = self._sql(f"SELECT url FROM MD_LIST_DATABASE_SHARES() WHERE name = {sql_string(share_name)}").strip()
            if url:
                return url
            if index < attempts - 1:
                print(f"  Waiting for share '{share_name}' ({index + 1}/{attempts})...", file=sys.stderr)
                time.sleep(sleep_seconds)

        waited = (attempts - 1) * sleep_seconds
        raise CommandError(
            f"Timed out after about {waited}s waiting for share '{share_name}'. Resources deployed before "
            "this point stay applied. Next: check that the Flight that creates the share ran and succeeded "
            "(set waitForRun: success on it so the deploy waits for the run), then rerun the deployment. "
            "To wait longer, raise SHARE_RESOLVE_ATTEMPTS or SHARE_RESOLVE_SLEEP_SECONDS."
        )

    def _deploy_dive(
        self,
        dive: dict[str, object],
        shares: dict[str, dict[str, object]],
        inputs: dict[str, dict[str, object]],
        target: str,
        plan: PlanRecord,
    ) -> str | None:
        title = str(dive["title"])
        mounts = self._resolve_required_resources(dive["requiredResources"], shares, inputs)
        required_resources_sql = self._mounts_sql(mounts)
        content_sql = self._dive_content_sql(str(dive["sourcePath"]), mounts)
        title_sql = sql_string(title)
        description_sql = sql_string(dive.get("description", ""))

        if plan.action == "create":
            print(f"  Creating new dive '{title}'...", file=sys.stderr)
            dive_id = self._sql(
                f"SET VARIABLE content = {content_sql}; "
                "SELECT id FROM MD_CREATE_DIVE("
                f"title = {title_sql}, content = getvariable('content'), "
                f"description = {description_sql}, api_version = 1, "
                f"required_resources = {required_resources_sql})"
            ).strip()
        elif plan.action == "update":
            content_matches, metadata_matches = self._live_dive_matches(dive, content_sql, mounts, str(plan.id))
            statements = []
            if not content_matches:
                statements += [
                    f"SET VARIABLE content = {content_sql};",
                    f"FROM MD_UPDATE_DIVE_CONTENT(id = '{plan.id}'::UUID, content = getvariable('content'), "
                    f"api_version = 1, required_resources = {required_resources_sql});",
                ]
            if not metadata_matches:
                statements.append(
                    f"FROM MD_UPDATE_DIVE_METADATA(id = '{plan.id}'::UUID, title = {title_sql}, "
                    f"description = {description_sql});"
                )
            if content_matches:
                print(f"  Dive '{title}' ({plan.id}) has the same source and mounts; no new version.", file=sys.stderr)
            else:
                print(f"  Updating existing dive '{title}' ({plan.id})...", file=sys.stderr)
            if statements:
                self._sql(" ".join(statements))
            dive_id = str(plan.id)
        else:
            raise ValidationError(f"Cannot deploy Dive {title} with plan action {plan.action}")

        plan.id = dive_id
        grants = dive.get("grants")
        if isinstance(grants, dict):
            self._reconcile_object_grants("dive", dive_id, grants)
        desired_status_value = dive.get("status")
        desired_status = str(desired_status_value) if desired_status_value is not None else None
        if (
            desired_status is not None
            and desired_status != plan.current_status
            and not (plan.action == "create" and desired_status == "draft")
        ):
            print(f"  Setting Dive status to {desired_status}...", file=sys.stderr)
            self._sql(
                f"FROM MD_UPDATE_DIVE_STATUS(id = '{dive_id}'::UUID, status = {sql_string(desired_status)});"
            )

        print(f"  Deployed: https://app.motherduck.com/dives/{dive_id}", file=sys.stderr)
        effective_status = desired_status or plan.current_status or "draft"
        return (
            f"| {PlanFormatter._escape_cell(title)} | {effective_status} | "
            f"[Open Dive](https://app.motherduck.com/dives/{dive_id}) |"
            if target == "preview"
            else None
        )

    def _live_dive_matches(
        self, dive: dict[str, object], content_sql: str, mounts: list[tuple[str, str]], dive_id: str,
    ) -> tuple[bool, bool]:
        """Whether the live Dive already has this source with these mounts, and this title with this description.

        MD_UPDATE_DIVE_CONTENT adds a version even when nothing changed. Anything that cannot be read or
        recognized counts as different, so the deployment writes it.
        """
        id_sql = f"{sql_string(dive_id)}::UUID"
        try:
            # SQL compares the exact text that would be uploaded.
            rows = self._query_rows(
                f"SET VARIABLE content = {content_sql}; "
                "SELECT title, description, current_version, content = getvariable('content') "
                f"FROM MD_GET_DIVE(id := {id_sql})"
            )
            if len(rows) != 1 or len(rows[0]) != 4:
                return False, False
            title, description, version, same_content = rows[0]
            metadata_matches = title == str(dive["title"]) and (description or "") == str(dive.get("description") or "")
            if same_content is not True:
                return False, metadata_matches
            rows = self._query_rows(
                "SELECT api_version, to_json(required_resources)::VARCHAR "
                f"FROM MD_GET_DIVE_VERSION(id := {id_sql}, version := {int(str(version))}::UINTEGER)"
            )
            if len(rows) != 1 or len(rows[0]) != 2 or str(rows[0][0]) != "1":
                return False, metadata_matches
            live_mounts = [(item["url"], item["alias"]) for item in json.loads(str(rows[0][1] or "[]")) or []]
        except (CommandError, ValueError, TypeError, KeyError):
            return False, False
        return sorted(live_mounts) == sorted(mounts), metadata_matches

    @staticmethod
    def _dive_content_sql(source_path: str, mounts: list[tuple[str, str]] | None = None) -> str:
        """The Dive source to upload: the local-preview export removed, the deployed mounts written in its place."""
        legacy_strip = (
            "regexp_replace(content, 'export const REQUIRED_DATABASES\\b[^\\n]*(\\n|$)', '', 'g') "
            f"FROM read_text({sql_string(source_path)})"
        )
        declaration = required_databases_declaration(mounts) if mounts else ""
        legacy_sql = (
            f"(SELECT {sql_string(declaration)} || {legacy_strip})" if declaration else f"(SELECT {legacy_strip})"
        )
        try:
            source = Path(source_path).read_text(encoding="utf-8")
        except OSError:
            return legacy_sql
        stripped = strip_required_databases_export(source)
        if declaration:
            return f"({sql_string(declaration + stripped)})"
        if stripped == _LEGACY_REQUIRED_DATABASES_LINE.sub("", source):
            # Single-line exports keep the exact server-side stripping used before.
            return legacy_sql
        return f"({sql_string(stripped)})"

    def _required_resources_sql(
        self,
        resources_value: object,
        shares: dict[str, dict[str, object]],
        inputs: dict[str, dict[str, object]] | None = None,
    ) -> str:
        return self._mounts_sql(self._resolve_required_resources(resources_value, shares, inputs))

    @staticmethod
    def _mounts_sql(mounts: list[tuple[str, str]]) -> str:
        expressions = [f"{{'url': {sql_string(url)}, 'alias': {sql_string(alias)}}}" for url, alias in mounts]
        return f"[{', '.join(expressions)}]"

    def _resolve_required_resources(
        self,
        resources_value: object,
        shares: dict[str, dict[str, object]],
        inputs: dict[str, dict[str, object]] | None = None,
    ) -> list[tuple[str, str]]:
        """Each mount as ``(url, alias)``, with share and input mounts resolved to their live share URL."""
        if not isinstance(resources_value, list):
            raise ValidationError("requiredResources must be a list")

        mounts: list[tuple[str, str]] = []
        for resource in resources_value:
            if not isinstance(resource, dict):
                raise ValidationError("requiredResources entries must be objects")
            if resource.get("share"):
                url = self._wait_for_share(str(shares[str(resource["share"])]["name"]))
            elif resource.get("input"):
                input_values = inputs or {}
                url = self._wait_for_share(str(input_values[str(resource["input"])]["name"]))
            else:
                url = str(resource["url"])
            mounts.append((url, str(resource["alias"])))
        return mounts

    @staticmethod
    def _preflight_dive_sources(rendered: list[RenderedBlueprint]) -> None:
        """Fail before any write when a Dive's REQUIRED_DATABASES cannot be replaced by its rendered mounts."""
        for blueprint in rendered:
            for key, dive in blueprint.dives.items():
                if dive.get("deploy") is False:
                    continue
                try:
                    source = Path(str(dive["sourcePath"])).read_text(encoding="utf-8")
                except OSError:
                    continue
                try:
                    stripped = strip_required_databases_export(source)
                except ValidationError as exc:
                    raise ValidationError(
                        f"Dive {blueprint.name}.{key}: {exc}." + breaking_change("dive-required-databases-static")
                    ) from exc
                resources = dive.get("requiredResources")
                if not isinstance(resources, list) or not resources:
                    # Nothing is written into the source, so it is deployed as before.
                    continue
                binding = other_required_databases_binding(stripped)
                if binding:
                    # Deploy writes its own export, and a second binding of the name is a syntax error.
                    raise ValidationError(
                        f"Dive {blueprint.name}.{key}: the source binds REQUIRED_DATABASES with `{binding}`, a form "
                        "deploy cannot replace. Next: write it as `export const REQUIRED_DATABASES = [...]`, or remove "
                        "it and keep the mounts in blueprint.yml under requiredResources."
                        + breaking_change("dive-source-mounts-from-manifest")
                    )
                try:
                    found = required_databases_export(source, statement_may_follow=True)
                except ValidationError:
                    # A single-line export that is not a static array is removed by the line pattern and
                    # deploys as before. Its aliases cannot be read, so there is nothing to compare.
                    found = None
                exported = found[2] if found else None
                declared = {str(item.get("alias")) for item in resources if isinstance(item, dict)}
                missing = sorted({
                    str(item["alias"]) for item in exported if isinstance(item, dict) and item.get("alias")
                } - declared) if isinstance(exported, list) else []
                if missing:
                    # The deployed Dive attaches only what requiredResources declares.
                    raise ValidationError(
                        f"Dive {blueprint.name}.{key}: the source's REQUIRED_DATABASES mounts "
                        f"{', '.join(missing)}, which requiredResources does not declare, so the deployed Dive could "
                        "not query it. Next: add it to requiredResources in blueprint.yml, or remove it from the source."
                        + breaking_change("dive-source-mounts-from-manifest")
                    )

    def _preflight_flight_instance_types(self, rendered: list[RenderedBlueprint]) -> None:
        """Fail before any write when the SQL backend cannot send a Flight instance size."""
        sized = [
            f"{blueprint.name}.{key}"
            for blueprint in rendered
            for key, flight in blueprint.flights.items()
            if flight.get("instanceType") and flight.get("deploy") is not False
        ]
        if not sized:
            return
        version = self._sql("SELECT library_version FROM pragma_version()")
        match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version)
        if match and tuple(int(part) for part in match.groups()) >= FLIGHT_INSTANCE_TYPE_MIN_DUCKDB:
            return
        minimum = ".".join(str(part) for part in FLIGHT_INSTANCE_TYPE_MIN_DUCKDB)
        raise ValidationError(
            f"instanceType on {', '.join(sized)} needs DuckDB {minimum} or newer, but the "
            f"{sql_backend()} SQL backend runs {version or 'an unknown version'}. Run make install-deploy for the "
            "pinned MotherDuck CLI, or install md-blueprints[deploy] and set MD_BLUEPRINTS_SQL_BACKEND=duckdb, "
            "or remove instanceType to keep the current size."
        )

    @staticmethod
    def _shares_guide(guide: dict[str, object]) -> bool:
        grants = guide.get("grants")
        return guide.get("access") == "organization" or (
            isinstance(grants, dict) and bool(grants.get("roles") or grants.get("users"))
        )

    def _preflight_rbac(self, rendered: list[RenderedBlueprint]) -> None:
        self._guide_sharing_owner = None
        admin_reasons = [
            f"{bp.name} manages roles" for bp in rendered if any(role.get("deploy") for role in bp.roles.values())
        ]
        if admin_reasons:
            self._require_admin(admin_reasons)
            return
        shared = [
            f"{bp.name}.{key}" for bp in rendered for key, guide in bp.guides.items()
            if guide.get("deploy") and self._shares_guide(guide)
        ]
        if shared:
            user, roles = self._deployment_roles()
            if "admin" in roles:
                return
            if "builder" not in roles:
                raise ValidationError(
                    f"RBAC preflight failed: sharing Guides ({', '.join(shared)}) requires builder or admin. "
                    "Next: deploy as the Guide owner with the builder role or use an admin."
                )
            self._guide_sharing_owner = user

    def _preflight_endorsements(self, records: list[PlanRecord]) -> None:
        """Endorsing a Dive needs an admin; check before any write instead of failing after other changes."""
        self._require_admin([
            f"{record.blueprint} endorses Dive {record.name}"
            for record in records
            if record.type == "dive" and record.action in {"create", "update"}
            and record.desired_status == "endorsed" and record.current_status != "endorsed"
        ], hint=breaking_change("endorse-requires-admin"))

    def _deployment_roles(self) -> tuple[str, set[str]]:
        # SHOW ROLES TO USER needs a literal name and lists inherited roles too.
        user = self._sql("SELECT current_user").strip()
        rows = self._query_rows(f"SHOW ROLES TO USER {quote_name(user)}")
        return user, {str(row[0]).lower() for row in rows}

    def _require_admin(self, admin_reasons: list[str], *, hint: str = "") -> None:
        if not admin_reasons:
            return
        _, roles = self._deployment_roles()
        if "admin" not in roles:
            reasons = "; ".join(admin_reasons)
            raise ValidationError(
                f"RBAC preflight failed: target requires the admin role ({reasons}); "
                f"the deployment identity has: {', '.join(sorted(roles)) or 'no roles'}. "
                "Next: use a service account with the admin role, or disable the resources "
                "that require organization administration." + hint
            )

    def _current_role_grants(self, name: str) -> tuple[set[str], set[str]]:
        name_sql = quote_name(name)
        current_roles = {
            str(row[0])
            for row in self._query_rows(f"SHOW ROLES TO ROLE {name_sql}")
            if len(row) >= 3 and bool(row[2])
        }
        current_users = {str(row[0]) for row in self._query_rows(f"SHOW USERS OF ROLE {name_sql}")}
        return current_roles, current_users

    def _current_share_grantees(self, name: str) -> tuple[set[str], set[str]]:
        rows = self._query_rows(
            "SELECT grantee_name, grantee_type "
            f"FROM md_list_share_grantees({sql_string(name)})"
        )
        roles = {str(row[0]) for row in rows if str(row[1]).lower() == "role"}
        users = {str(row[0]) for row in rows if str(row[1]).lower() == "user"}
        return roles, users

    def _plan_object_grants(
        self,
        record: PlanRecord,
        grants: object,
        kind: str,
        known_roles: set[str],
        org_users: dict[str, bool] | None,
    ) -> None:
        """Check declared grantees and add the proposed changes to the plan record."""
        if not isinstance(grants, dict):
            if kind == "dive" and record.action == "create":
                record.notes = "; ".join(note for note in (record.notes, NEW_DIVE_WITHOUT_GRANTS_NOTE) if note)
            return
        if record.action not in {"create", "update"}:
            return
        privilege = OBJECT_GRANT_PRIVILEGES[kind]
        missing_roles = sorted(users_missing_from({str(value) for value in grants.get("roles", [])}, known_roles))
        unknown_users = self._unknown_users({str(value) for value in grants.get("users", [])}, org_users)
        problems = []
        if missing_roles:
            problems.append(
                f"{privilege} grant role(s) do not exist and are not selected for deployment: "
                f"{', '.join(missing_roles)}"
            )
        if unknown_users:
            problems.append(
                f"{privilege} grant user(s) are not users in this organization: {', '.join(unknown_users)}"
            )
        if problems:
            record.action = "error"
            record.notes = "; ".join(problems)
            return
        try:
            additions, revocations = self._object_grant_changes(kind, grants, record.id)
        except CommandError as exc:
            if kind == "guide":
                record.action = "error"
                record.notes = (
                    f"Cannot read Guide grants: {exc}. Next: check the deployment identity and "
                    "use MotherDuck release v2.0.1-2026-12-238 or newer."
                )
                return
            grant_note = f"{privilege} grants will be reconciled; current grants could not be read at plan time"
            record.access_issues.append(f"could not list {privilege} grants. Check the deployment identity and client version")
            if grants.get("mode") == "authoritative":
                grant_note += f"; {AUTHORITATIVE_NOTE}"
        else:
            grant_note = self._object_grant_plan_note(kind, grants, record.id, additions, revocations)
            if additions or revocations:
                record.access_issues.append(f"grants differ from the manifest: {grant_note}")
        record.notes = "; ".join(note for note in (record.notes, grant_note) if note)

    def _current_object_grantees(self, kind: str, object_id: str) -> tuple[set[str], set[str], bool]:
        """Read only grants for the privilege managed on this object."""
        privilege = OBJECT_GRANT_PRIVILEGES[kind]
        rows = self._query_rows(
            "SELECT grantee_name, grantee_type, privilege "
            f"FROM md_list_{kind}_grantees({sql_string(object_id)}::UUID)"
        )
        held = [(str(row[0]), str(row[1]).lower()) for row in rows if str(row[2]).lower() == privilege]
        roles = {name for name, grantee_type in held if grantee_type == "role"}
        users = {name for name, grantee_type in held if grantee_type == "user"}
        return roles, users, any(grantee_type == "organization" for _, grantee_type in held)

    def _object_grant_changes(
        self, kind: str, grants: dict[str, object], object_id: str | None,
    ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        """Grantees to add and to revoke, as (``role``/``user``/``organization``, name) pairs.

        MotherDuck matches grantee names without regard to case. Guide organization access
        is managed separately by MD_SET_GUIDE_ACCESS, even in authoritative mode.
        """
        raw_roles, raw_users = grants.get("roles"), grants.get("users")
        roles = {str(value) for value in raw_roles} if isinstance(raw_roles, list) else set()
        users = {str(value) for value in raw_users} if isinstance(raw_users, list) else set()
        organization = grants.get("organization") is True
        current_roles, current_users, current_organization = (
            self._current_object_grantees(kind, object_id) if object_id else (set(), set(), False)
        )
        additions = [("role", value) for value in sorted(users_missing_from(roles, current_roles))]
        additions += [("user", value) for value in sorted(users_missing_from(users, current_users))]
        if kind != "guide" and organization and not current_organization:
            additions.append(("organization", ""))
        revocations: list[tuple[str, str]] = []
        if grants.get("mode") == "authoritative":
            revocations += [("role", value) for value in sorted(users_missing_from(current_roles, roles))]
            revocations += [("user", value) for value in sorted(users_missing_from(current_users, users))]
            if kind != "guide" and current_organization and not organization:
                revocations.append(("organization", ""))
        return additions, revocations

    @staticmethod
    def _object_grantee_sql(grantees: list[tuple[str, str]]) -> str:
        return ", ".join(
            grantee_type.upper() + (f" {quote_name(name)}" if name else "") for grantee_type, name in grantees
        )

    @staticmethod
    def _object_grant_plan_note(
        kind: str, grants: dict[str, object], object_id: str | None,
        additions: list[tuple[str, str]], revocations: list[tuple[str, str]],
    ) -> str:
        privilege = OBJECT_GRANT_PRIVILEGES[kind]
        authoritative = grants.get("mode") == "authoritative"
        tail = [AUTHORITATIVE_NOTE] if authoritative else []
        if kind == "guide" and authoritative:
            tail = ["mode: authoritative revokes undeclared user and role grants, including those made outside Blueprints"]

        def readable(grantees: list[tuple[str, str]]) -> str:
            return ", ".join(f"{grantee_type} {name}".strip() for grantee_type, name in grantees)

        notes = []
        if additions:
            notes.append(f"will grant {privilege} to: {readable(additions)}")
        if revocations:
            notes.append(f"will revoke {privilege} from: {readable(revocations)}")
        if not notes and object_id is None:
            return "; ".join(tail)
        return "; ".join([*(notes or [f"{privilege} grants already match"]), *tail])

    def _apply_object_grants(
        self, kind: str, object_id: str, additions: list[tuple[str, str]], revocations: list[tuple[str, str]],
    ) -> None:
        privilege = OBJECT_GRANT_PRIVILEGES[kind].upper()
        target = f"{privilege} ON {kind.upper()} {sql_string(object_id)}"
        # One statement per direction: MotherDuck applies a grantee list all or nothing.
        if additions:
            self._sql(f"GRANT {target} TO {self._object_grantee_sql(additions)};")
        if revocations:
            self._sql(f"REVOKE {target} FROM {self._object_grantee_sql(revocations)};")

    def _reconcile_object_grants(self, kind: str, object_id: str, grants: dict[str, object]) -> None:
        self._apply_object_grants(kind, object_id, *self._object_grant_changes(kind, grants, object_id))

    @staticmethod
    def _revocation_summary(roles: set[str], users: set[str]) -> str:
        revocations = [f"role {value}" for value in sorted(roles)] + [f"user {value}" for value in sorted(users)]
        return f"will revoke: {', '.join(revocations)}" if revocations else "nothing to revoke today"

    def _authoritative_role_note(self, role: dict[str, object], exists: bool) -> str:
        if not exists:
            return f"{AUTHORITATIVE_NOTE}; nothing to revoke today (new role)"
        included = role.get("includedRoles", [])
        members = role.get("members", [])
        desired_roles = {str(value) for value in included} if isinstance(included, list) else set()
        desired_users = {str(value) for value in members} if isinstance(members, list) else set()
        try:
            current_roles, current_users = self._current_role_grants(str(role["name"]))
        except CommandError:
            return f"{AUTHORITATIVE_NOTE}; current grants could not be read at plan time"
        return (
            f"{AUTHORITATIVE_NOTE}; "
            f"{self._revocation_summary(users_missing_from(current_roles, desired_roles), users_missing_from(current_users, desired_users))}"
        )

    def _managed_share_plan(self, share: dict[str, object]) -> tuple[str, str]:
        """Plan action and notes for a share whose include pattern or grants Blueprints manages."""
        name = str(share["name"])
        changes: list[str] = []
        notes: list[str] = []
        try:
            if "includePattern" in share:
                desired = self._desired_include_pattern(share)
                live = self._live_include_pattern(name)
                if desired != live:
                    changes.append(
                        f"include pattern changes from {format_include_pattern(live)} "
                        f"to {format_include_pattern(desired)}"
                    )
            grants = share.get("grants")
            if isinstance(grants, dict):
                desired_roles = {str(value) for value in grants.get("roles", [])}
                desired_users = {str(value) for value in grants.get("users", [])}
                current_roles, current_users = self._current_share_grantees(name)
                additions = [f"role {value}" for value in sorted(users_missing_from(desired_roles, current_roles))] + [
                    f"user {value}" for value in sorted(users_missing_from(desired_users, current_users))
                ]
                if additions:
                    changes.append(f"will grant: {', '.join(additions)}")
                if grants.get("mode") == "authoritative":
                    revoked_roles = users_missing_from(current_roles, desired_roles)
                    revoked_users = users_missing_from(current_users, desired_users)
                    if revoked_roles or revoked_users:
                        changes.append(self._revocation_summary(revoked_roles, revoked_users))
                    notes.append(AUTHORITATIVE_NOTE)
        except CommandError as exc:
            fallback = [
                "share is available", "include pattern and grants will be reconciled",
                "current state could not be read at plan time",
            ]
            if isinstance(exc, ShareFilterLookupError):
                fallback.append(str(exc))
            grants = share.get("grants")
            if isinstance(grants, dict) and grants.get("mode") == "authoritative":
                fallback.append(AUTHORITATIVE_NOTE)
            return "update", "; ".join(fallback)
        return (
            "update" if changes else "present",
            "; ".join(["share is available", *(changes or ["include pattern and grants already match"]), *notes]),
        )

    @staticmethod
    def _desired_include_pattern(share: dict[str, object]) -> list[str] | None:
        value = share.get("includePattern")
        if value is None:
            return None
        assert isinstance(value, list)
        return split_include_pattern(", ".join(str(item) for item in value))

    def _live_include_pattern(self, name: str) -> list[str] | None:
        """The share's stored include pattern: None when unfiltered, [] when it includes nothing."""
        rows = self._query_rows(
            f"SELECT include_pattern FROM MD_LIST_DATABASE_SHARES() WHERE name = {sql_string(name)}"
        )
        if len(rows) != 1:
            raise ShareFilterLookupError(
                f"Expected one owned share named {name} when reading include_pattern, found {len(rows)}."
                + breaking_change("missing-share-filter-row")
            )
        if rows[0][0] is None:
            return None
        value = rows[0][0]
        if not isinstance(value, (list, tuple)):
            raise CommandError(f"Unexpected include_pattern for share {name}: {value!r}")
        return [str(item) for item in value]

    def _access_token_problem(self, token_name: str, label: str) -> str | None:
        """Why MotherDuck would refuse a Flight's accessTokenName, or None. Warns when it expires soon."""
        # A Flight is created and updated by its owner, the deployment identity, so its token is one of
        # this identity's tokens. MotherDuck uses the newest token with the name and refuses an expired one.
        if self._access_tokens is None:
            try:
                rows = self._query_rows(
                    "SELECT token_name, CASE WHEN expire_at IS NULL THEN 'never' "
                    "WHEN expire_at < now() THEN 'expired' "
                    f"WHEN expire_at < now() + INTERVAL {ACCESS_TOKEN_WARNING_DAYS} DAY THEN 'soon' ELSE 'later' END, "
                    "CAST(expire_at AS VARCHAR) FROM md_access_tokens() "
                    "QUALIFY row_number() OVER (PARTITION BY token_name ORDER BY created_ts DESC) = 1"
                )
            except CommandError as exc:
                print(
                    f"warning: could not list access tokens ({exc}); skipping the accessTokenName check, "
                    "so a missing or expired token fails when its Flight is created or updated.",
                    file=sys.stderr,
                )
                self._access_tokens = False
                return None
            self._access_tokens = {str(row[0]): (str(row[1]), str(row[2] or "")) for row in rows}
        if not isinstance(self._access_tokens, dict):
            return None
        if token_name not in self._access_tokens:
            return (
                f"accessTokenName {token_name!r} is not an access token of the deployment identity. "
                "Next: create it for the identity that deploys this target, or fix the name"
            )
        state, expire_at = self._access_tokens[token_name]
        if state == "expired":
            return (
                f"access token {token_name!r} expired at {expire_at}, so MotherDuck refuses this Flight. "
                "Next: create a new token with the same name for the deployment identity"
            )
        if state == "soon" and token_name not in self._warned_tokens:
            self._warned_tokens.add(token_name)
            print(
                f"warning: access token {token_name!r} used by Flight {label} expires at {expire_at}; "
                "runs fail after that. Create a new token with the same name before then.",
                file=sys.stderr,
            )
        return None

    def _org_users(self) -> dict[str, bool] | None:
        """Lowercased username -> deprovisioned, or None when the organization's users cannot be listed."""
        token = (self.sql_env or {}).get("motherduck_token")
        if not token:
            return None
        try:
            users = list_org_users(str(token))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(
                f"warning: could not list organization users ({exc}); skipping the username check, "
                "so an unknown member or grantee fails at its GRANT instead of at plan time.",
                file=sys.stderr,
            )
            return None
        return {name.lower(): deprovisioned for name, deprovisioned in users.items()}

    @staticmethod
    def _unknown_users(users: set[str], org_users: dict[str, bool] | None) -> list[str]:
        # Usernames are matched case-insensitively so the check never blocks a grant MotherDuck accepts.
        if org_users is None:
            return []
        return sorted(user for user in users if user.lower() not in org_users)

    def _live_role_names(self) -> set[str]:
        return {
            str(row[0])
            for row in self._query_rows("SELECT role_name FROM md_list_roles()")
        }

    def _deploy_role(self, role: dict[str, object], plan: PlanRecord) -> None:
        name = str(role["name"])
        name_sql = quote_name(name)
        print(f"Reconciling role '{name}'...", file=sys.stderr)
        self._sql(f"CREATE ROLE IF NOT EXISTS {name_sql};")

        included_roles = role.get("includedRoles", [])
        members = role.get("members", [])
        if not isinstance(included_roles, list) or not isinstance(members, list):
            raise ValidationError("Role includedRoles and members must be arrays")
        desired_roles = {str(value) for value in included_roles}
        desired_users = {str(value) for value in members}
        current_roles: set[str] = set()
        current_users: set[str] = set()
        if role.get("mode") == "authoritative" or plan.action == "update":
            current_roles, current_users = self._current_role_grants(name)

        for included in sorted(users_missing_from(desired_roles, current_roles)):
            self._sql(f"GRANT ROLE {quote_name(included)} TO ROLE {name_sql};")
        for member in sorted(users_missing_from(desired_users, current_users)):
            self._sql(f"GRANT ROLE {name_sql} TO USER {quote_name(member)};")
        if role.get("mode") == "authoritative":
            for included in sorted(users_missing_from(current_roles, desired_roles)):
                self._sql(f"REVOKE ROLE {quote_name(included)} FROM ROLE {name_sql};")
            for member in sorted(users_missing_from(current_users, desired_users)):
                self._sql(f"REVOKE ROLE {name_sql} FROM USER {quote_name(member)};")

    def _role_deployment_order(
        self,
        rendered: list[RenderedBlueprint],
    ) -> list[tuple[RenderedBlueprint, str, dict[str, object]]]:
        # Role names are keyed in lowercase, as MotherDuck stores them.
        resources = {
            str(role["name"]).lower(): (blueprint, key, role)
            for blueprint in rendered
            for key, role in blueprint.roles.items()
            if role.get("deploy")
        }
        dependencies: dict[str, set[str]] = {name: set() for name in resources}
        for name, (_, _, role) in resources.items():
            included = role.get("includedRoles", [])
            if isinstance(included, list):
                dependencies[name] = {str(value).lower() for value in included if str(value).lower() in resources}

        ordered: list[tuple[RenderedBlueprint, str, dict[str, object]]] = []
        remaining = {name: set(values) for name, values in dependencies.items()}
        while remaining:
            ready = sorted(name for name, values in remaining.items() if not values)
            if not ready:
                raise ValidationError(f"Role dependency cycle: {', '.join(sorted(remaining))}")
            for name in ready:
                ordered.append(resources[name])
                remaining.pop(name)
            for values in remaining.values():
                values.difference_update(ready)
        return ordered

    def _reconcile_share(self, share: dict[str, object]) -> None:
        name = str(share["name"])
        if "includePattern" in share:
            desired = self._desired_include_pattern(share)
            if desired is None:
                # Clients that predate filtered shares also read NULL, so always reset.
                self._sql(f"ALTER SHARE {quote_name(name)} RESET INCLUDE_PATTERN;")
            else:
                try:
                    unchanged = self._live_include_pattern(name) == desired
                except CommandError:
                    unchanged = False
                if not unchanged:
                    pattern = sql_string(", ".join(desired))
                    self._sql(f"ALTER SHARE {quote_name(name)} SET INCLUDE_PATTERN {pattern};")

        grants = share.get("grants")
        if not isinstance(grants, dict):
            return
        desired_roles = {str(value) for value in grants.get("roles", [])}
        desired_users = {str(value) for value in grants.get("users", [])}
        current_roles, current_users = self._current_share_grantees(name)

        for role in sorted(users_missing_from(desired_roles, current_roles)):
            self._sql(f"GRANT READ ON SHARE {quote_name(name)} TO ROLE {quote_name(role)};")
        for user in sorted(users_missing_from(desired_users, current_users)):
            self._sql(f"GRANT READ ON SHARE {quote_name(name)} TO USER {quote_name(user)};")
        if grants.get("mode") == "authoritative":
            for role in sorted(users_missing_from(current_roles, desired_roles)):
                self._sql(f"REVOKE READ ON SHARE {quote_name(name)} FROM ROLE {quote_name(role)};")
            for user in sorted(users_missing_from(current_users, desired_users)):
                self._sql(f"REVOKE READ ON SHARE {quote_name(name)} FROM USER {quote_name(user)};")

    def _guide_deployment_order(self, blueprint: RenderedBlueprint) -> list[str]:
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

        ordered: list[str] = []
        remaining = {key: set(values) for key, values in dependencies.items()}
        while remaining:
            ready = sorted(key for key, values in remaining.items() if not values)
            if not ready:
                cycle = ", ".join(sorted(remaining))
                raise ValidationError(f"Guide reference cycle in blueprint {blueprint.name}: {cycle}")
            for key in ready:
                ordered.append(key)
                remaining.pop(key)
            for values in remaining.values():
                values.difference_update(ready)
        return ordered

    def _deploy_guide(
        self,
        blueprint: RenderedBlueprint,
        guide: dict[str, object],
        target: str,
        plan: PlanRecord,
    ) -> str | None:
        title = str(guide["title"])
        content_sql = f"(SELECT content FROM read_text({sql_string(guide['sourcePath'])}))"
        references_sql = self._guide_references_sql(blueprint, guide.get("references", []))
        change_comment = str(guide.get("changeComment", "deployed by md-blueprints"))
        # The commit labels a version that is appended anyway. Only an explicit externalId appends one
        # for unchanged content, so redeploying a Guide from a newer commit adds no identical version.
        explicit_external_id = str(guide.get("externalId") or "")
        external_id = explicit_external_id or os.environ.get("GITHUB_SHA", "")
        version_args = [
            '"content" := getvariable(\'guide_content\')',
            f'"change_comment" := {sql_string(change_comment)}',
            f'"references" := {references_sql}',
        ]
        if external_id:
            version_args.append(f'"external_id" := {sql_string(external_id)}')

        grants = guide.get("grants")
        additions: list[tuple[str, str]] = []
        if isinstance(grants, dict):
            # Refresh after planning. A new Guide starts without any named grants.
            additions, revocations = self._object_grant_changes("guide", grants, plan.id)
            if plan.action == "update" and plan.id and revocations:
                # Do not expose new content to readers who are losing access.
                self._apply_object_grants("guide", plan.id, [], revocations)

        if plan.action == "create":
            create_args = [
                f'"title" := {sql_string(title)}',
                *version_args,
                f'"description" := {sql_string(guide.get("description", ""))}',
                f'"access" := {sql_string(guide.get("access", "user"))}',
            ]
            topic = str(guide.get("topic", ""))
            if topic:
                create_args.append(f'"topic" := {sql_string(topic)}')
            guide_id = self._sql(
                f"SET VARIABLE guide_content = {content_sql}; "
                f"SELECT id FROM MD_CREATE_GUIDE({', '.join(create_args)});"
            ).strip()
        elif plan.action == "update":
            guide_id = str(plan.id)
            existing = self._query_rows(
                f"SET VARIABLE desired_guide_references = {references_sql}; "
                "SELECT content, version_external_id, "
                'to_json("references")::VARCHAR, '
                "to_json(getvariable('desired_guide_references'))::VARCHAR, "
                "title, topic, description, access "
                f"FROM MD_GET_GUIDE(id := '{guide_id}'::UUID)"
            )
            current_content = str(existing[0][0]) if existing else ""
            current_external_id = (
                str(existing[0][1]) if existing and existing[0][1] is not None else ""
            )
            references_match = bool(
                existing
                and len(existing[0]) >= 4
                and guide_references_equal(existing[0][2], existing[0][3])
            )
            # Compare the bytes read_text uploads; Path.read_text would turn \r\n into \n and never match.
            source_content = Path(str(guide["sourcePath"])).read_bytes().decode("utf-8")
            append_version = not (
                current_content == source_content
                and (not explicit_external_id or current_external_id == explicit_external_id)
                and references_match
            )
            desired_access = str(guide.get("access", "user"))
            current_access = (
                str(existing[0][7]) if existing and existing[0][7] is not None else ""
            )
            # Like `motherduck guide push`: narrow access before saving content, and widen it only after
            # everything else is saved, so a failed deploy never shares content the manifest keeps private.
            statements = [f"SET VARIABLE guide_content = {content_sql};"]
            set_access = (
                "FROM MD_SET_GUIDE_ACCESS("
                f"\"id\" := '{guide_id}'::UUID, "
                f"\"access\" := {sql_string(desired_access)});"
            )
            if current_access != desired_access and desired_access == "user":
                statements.append(set_access)
            if append_version:
                statements.append(
                    f"FROM MD_UPDATE_GUIDE(\"id\" := '{guide_id}'::UUID, {', '.join(version_args)});"
                )

            desired_metadata = {
                "title": title,
                "description": str(guide.get("description", "")),
                "topic": str(guide.get("topic", "")),
            }
            current_metadata = {
                "title": str(existing[0][4]) if existing and existing[0][4] is not None else "",
                "topic": str(existing[0][5]) if existing and existing[0][5] is not None else "",
                "description": str(existing[0][6]) if existing and existing[0][6] is not None else "",
            }
            changed_metadata = [
                f'"{field}" := {sql_string(value)}'
                for field, value in desired_metadata.items()
                if current_metadata[field] != value
            ]
            if changed_metadata:
                statements.append(
                    "FROM MD_UPDATE_GUIDE_METADATA("
                    f"\"id\" := '{guide_id}'::UUID, {', '.join(changed_metadata)});"
                )

            if current_access != desired_access and desired_access != "user":
                statements.append(set_access)

            if len(statements) > 1:
                self._sql(" ".join(statements))
        else:
            raise ValidationError(f"Cannot deploy Guide {title} with plan action {plan.action}")

        plan.id = guide_id
        if additions:
            self._apply_object_grants("guide", guide_id, additions, [])
        return f"| {PlanFormatter._escape_cell(title)} | {guide_id} |" if target == "preview" else None

    def _guide_references_sql(
        self,
        blueprint: RenderedBlueprint,
        references_value: object,
    ) -> str:
        if not isinstance(references_value, list):
            raise ValidationError("Guide references must be an array")
        rendered: list[str] = []
        for reference_value in references_value:
            if not isinstance(reference_value, dict):
                raise ValidationError("Guide references entries must be objects")
            reference = reference_value
            reference_type = str(reference["type"])
            url: str | None = None
            uuid_value: str | None = None
            if reference_type == "catalog":
                if reference.get("share"):
                    url = self._wait_for_share(str(blueprint.shares[str(reference["share"])]["name"]))
                elif reference.get("input"):
                    url = self._wait_for_share(str(blueprint.inputs[str(reference["input"])]["name"]))
                else:
                    url = str(reference["url"])
            elif reference.get("uuid"):
                uuid_value = str(reference["uuid"])
            else:
                producer_name = str(reference.get("blueprint", blueprint.name))
                producer = self.rendered_by_name.get(producer_name)
                if producer is None:
                    raise ValidationError(f"Guide reference blueprint {producer_name!r} was not selected")
                resource_key = str(reference["resource"])
                ids = self._resource_ids_for_reference(reference_type, producer, resource_key)
                if len(ids) != 1:
                    raise CommandError(
                        f"Expected one {reference_type} for Guide reference "
                        f"{producer_name}.{resource_key}, found {len(ids)}"
                    )
                uuid_value = ids[0]

            def nullable_string(field: str, value: str | None = None) -> str:
                raw = value if value is not None else reference.get(field)
                return "NULL::VARCHAR" if raw in {None, ""} else sql_string(raw)

            uuid_sql = "NULL::UUID" if uuid_value is None else f"{sql_string(uuid_value)}::UUID"
            rendered.append(
                "{"
                f"'type': {sql_string(reference_type)}, "
                f"'url': {nullable_string('url', url)}, "
                f"'schema': {nullable_string('schema')}, "
                f"'table': {nullable_string('table')}, "
                f"'column': {nullable_string('column')}, "
                f"'view': {nullable_string('view')}, "
                f"'macro': {nullable_string('macro')}, "
                f"'uuid': {uuid_sql}, "
                f"'description': {nullable_string('description')}"
                "}"
            )
        return f"[{', '.join(rendered)}]"

    def _apply_cleanup_plan(self, records: list[PlanRecord]) -> None:
        for record in records:
            if (record.type, record.action) == ("guide", "missing"):
                print(f"No preview Guide found for '{record.name}'")
            elif (record.type, record.action) == ("guide", "delete"):
                print(f"Deleting preview Guide {record.id} ({record.name})")
                self._delete_if_present(
                    f"FROM MD_DELETE_GUIDE(id := '{record.id}'::UUID)",
                    f"preview Guide {record.name}",
                )
            elif (record.type, record.action) == ("dive", "missing"):
                print(f"No preview Dive found for '{record.name}'")
            elif (record.type, record.action) == ("dive", "delete"):
                print(f"Deleting preview Dive {record.id} ({record.name})")
                self._delete_if_present(f"FROM MD_DELETE_DIVE(id='{record.id}'::UUID)", f"preview Dive {record.name}")
            elif (record.type, record.action) == ("flight", "missing"):
                print(f"No preview Flight found for '{record.name}'")
            elif (record.type, record.action) == ("flight", "delete"):
                print(f"Deleting preview Flight {record.id} ({record.name})")
                self._delete_if_present(
                    f"FROM MD_DELETE_FLIGHT(\"flight_id\" => '{record.id}'::UUID);",
                    f"preview Flight {record.name}",
                )
            elif (record.type, record.action) == ("share", "missing"):
                print(f"No preview share found for '{record.name}'")
            elif (record.type, record.action) == ("share", "drop_share"):
                print(f"Dropping preview share {record.name}")
                self._delete_if_present(
                    f"FROM MD_DROP_DATABASE_SHARE({sql_string(record.name)});",
                    f"preview share {record.name}",
                )
            elif (record.type, record.action) == ("database", "drop_database"):
                print(f"Dropping preview database {record.name}")
                # Same quoting as shares and roles: any name the Flight could create can be dropped.
                self._sql(f"DROP DATABASE IF EXISTS {quote_name(record.name)};")

    def _delete_if_present(self, statement: str, label: str) -> None:
        try:
            self._sql(statement)
        except CommandError as exc:
            message = str(exc).lower()
            if "does not exist" not in message and "not found" not in message:
                raise
            print(f"Skipping {label}; it was already removed by another cleanup run")

    def _list_all(self, function: str, columns: str, extra_args: str = "") -> list[tuple[object, ...]]:
        """Read every page of an MD_LIST_* function; a single call returns only one page.

        MotherDuck orders these lists by last update, so a resource updated mid-scan moves to the
        first page and shifts the rest. A repeated ID means a resource may have been skipped, so
        the scan starts over.
        """
        cache_key = f"{function}({columns}{extra_args})"
        if self._catalog is not None and cache_key in self._catalog:
            return self._catalog[cache_key]
        rows = self._scan_all(function, columns, extra_args)
        if self._catalog is not None:
            self._catalog[cache_key] = rows
        return rows

    def _scan_all(self, function: str, columns: str, extra_args: str) -> list[tuple[object, ...]]:
        for _ in range(LIST_SCAN_ATTEMPTS):
            rows: list[tuple[object, ...]] = []
            seen: set[str] = set()
            offset = 0
            while True:
                page = self._query_rows(
                    f'SELECT {columns} FROM {function}("limit" := {LIST_PAGE_SIZE}::UINTEGER, '
                    f'"offset" := {offset}::UINTEGER{extra_args})'
                )
                if not page:
                    return rows
                ids = {str(row[0]) for row in page}
                if len(ids) != len(page) or seen.intersection(ids):
                    break
                seen.update(ids)
                rows.extend(page)
                offset += len(page)
        raise CommandError(f"{function} repeated an ID while paging; the catalog changed, so retry")

    def _list_flight_ids(self, name: str) -> list[str]:
        """Prefer the Flights of the current identity. An admin also sees everyone else's."""
        if owned := self._list_owned_flight_ids(name):
            return owned
        return [
            str(row[0])
            for row in self._list_all("MD_LIST_FLIGHTS", "flight_id, flight_name")
            if row[1] == name
        ]

    def _list_owned_flight_ids(self, name: str) -> list[str]:
        return [
            str(row[0])
            for row in self._list_all("MD_LIST_FLIGHTS", "flight_id, flight_name", ', "owner_only" := true')
            if row[1] == name
        ]

    def _list_dive_ids(self, title: str) -> list[str]:
        return [dive_id for dive_id, _ in self._list_dive_states(title)]

    def _list_dive_states(self, title: str) -> list[tuple[str, str | None]]:
        return [
            (str(row[0]), str(row[2]).lower() if row[2] is not None else None)
            for row in self._list_all("MD_LIST_DIVES", "id, title, status")
            if row[1] == title
        ]

    def _list_guide_ids(self, title: str, topic: str) -> list[str]:
        return [
            str(row[0])
            for row in self._list_all("MD_LIST_GUIDES", "id, title, topic")
            if row[1] == title and (row[2] or "") == topic
        ]

    def _find_share_url(self, name: str) -> str:
        lines = self._sql(f"SELECT url FROM MD_LIST_DATABASE_SHARES() WHERE name = {sql_string(name)}").splitlines()
        return lines[0].strip() if lines else ""

    def _sql(self, statement: str) -> str:
        return format_sql_rows(self._query_rows(statement)).strip()

    def _query_rows(self, statement: str) -> list[tuple[object, ...]]:
        if self.sql_env is None:
            raise ValidationError("MotherDuck token was not prepared for live command")
        if sql_backend() == "motherduck":
            token = self.sql_env.get("motherduck_token")
            try:
                return cli_query_rows(statement, token=str(token) if token is not None else None)
            except CommandError as exc:
                self._raise_if_rejected_token(str(exc))
                raise
        try:
            import duckdb
            # Timestamp decoding can otherwise fail after a mutating query ran.
            importlib.import_module("pytz")
        except ModuleNotFoundError as exc:
            raise CommandError(
                "Install the MotherDuck CLI with make install-deploy. "
                "For the legacy Python backend, install md-blueprints[deploy]."
            ) from exc

        try:
            if self._connection is None:
                self._connection = duckdb.connect("md:", config=self.sql_env)
            rows: list[tuple[object, ...]] = self._connection.execute(statement).fetchall()
            return rows
        except duckdb.Error as exc:
            # Reconnect for the next statement in case the failure left the connection unusable.
            self.close()
            self._raise_if_rejected_token(str(exc))
            raise CommandError(f"MotherDuck SQL failed: {exc}") from exc

    def _raise_if_rejected_token(self, message: str) -> None:
        """Replace MotherDuck's interactive-login advice with what to fix in CI or a secret manager."""
        if not REJECTED_TOKEN.search(message):
            return
        token_env_var, target, environment = self._token_source or ("MOTHERDUCK_TOKEN", "the selected target", "the target's environment")
        raise AuthenticationError(
            f"MotherDuck rejected {token_env_var} for target {target}: the token is invalid, expired, or revoked.\n"
            f"Next: create a new read/write token for the service account in MotherDuck, then replace the "
            f"{token_env_var} secret in GitHub Settings > Environments > {environment}. "
            f"For local commands, update {token_env_var} in your secret manager."
        )
