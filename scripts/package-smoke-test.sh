#!/usr/bin/env bash
#
# Build the md-blueprints distribution and smoke test the installed wheel.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TMP_DIR="$(mktemp -d)"
DIST_DIR="${1:-${TMP_DIR}/dist}"
INSTALL_VENV="${TMP_DIR}/install"
PYTHON_BIN="${PYTHON:-python3}"

create_venv() {
  local path="$1"
  if "$PYTHON_BIN" -m venv "$path" 2>/dev/null; then
    return
  fi
  if command -v uv >/dev/null 2>&1; then
    rm -rf "$path"
    uv venv --seed --python "$PYTHON_BIN" "$path"
    return
  fi
  "$PYTHON_BIN" -m venv "$path"
}

cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

cd "$REPO_ROOT"

export PYTHONDONTWRITEBYTECODE=1
export PIP_CONSTRAINT="$REPO_ROOT/constraints/action.txt"

# Build in a fresh source tree. Setuptools writes build/ and egg-info beside its inputs.
"$PYTHON_BIN" "$SCRIPT_DIR/copy_smoke_source.py" "$REPO_ROOT" "$TMP_DIR/source"
create_venv "${TMP_DIR}/build"
"${TMP_DIR}/build/bin/python" -m pip install pip setuptools wheel build
"${TMP_DIR}/build/bin/python" -m build --outdir "$DIST_DIR" "$TMP_DIR/source"

WHEEL="$(find "$DIST_DIR" -maxdepth 1 -name 'md_blueprints-*.whl' | sort | tail -n 1)"
SDIST="$(find "$DIST_DIR" -maxdepth 1 -name 'md_blueprints-*.tar.gz' | sort | tail -n 1)"
test -n "$WHEEL" || { echo "md-blueprints wheel not found in $DIST_DIR" >&2; exit 1; }
test -n "$SDIST" || { echo "md-blueprints sdist not found in $DIST_DIR" >&2; exit 1; }

create_venv "$INSTALL_VENV"
"$INSTALL_VENV/bin/python" -m pip install "$WHEEL"

CLI_VERSION="$("$INSTALL_VENV/bin/md-blueprints" --version)"
echo "$CLI_VERSION"
if [ -n "${EXPECTED_VERSION:-}" ] && [ "$CLI_VERSION" != "$EXPECTED_VERSION" ]; then
  echo "md-blueprints --version mismatch: expected ${EXPECTED_VERSION}, got ${CLI_VERSION}" >&2
  exit 1
fi

"$INSTALL_VENV/bin/md-blueprints" validate --root "$REPO_ROOT"
"$INSTALL_VENV/bin/md-blueprints" doctor --root "$REPO_ROOT"
"$INSTALL_VENV/bin/md-blueprints" migrate --root "$REPO_ROOT" --to latest
"$INSTALL_VENV/bin/md-blueprints" init "$TMP_DIR/generated-template"
"$INSTALL_VENV/bin/md-blueprints" validate --root "$TMP_DIR/generated-template"

echo "==> Exercising installed scaffold commands"
"$INSTALL_VENV/bin/md-blueprints" new flight true --root "$TMP_DIR/generated-template"
"$INSTALL_VENV/bin/md-blueprints" new dive 1-wheel-dashboard \
  --root "$TMP_DIR/generated-template" \
  --input true.data
"$INSTALL_VENV/bin/md-blueprints" new dive external-wheel-dashboard \
  --root "$TMP_DIR/generated-template" \
  --url "  md:_share/example/00000000-0000-0000-0000-000000000000  " \
  --alias off
"$INSTALL_VENV/bin/md-blueprints" new guide null --root "$TMP_DIR/generated-template"
"$INSTALL_VENV/bin/md-blueprints" new role on --root "$TMP_DIR/generated-template"
"$INSTALL_VENV/bin/md-blueprints" new project 123 --root "$TMP_DIR/generated-template"
make -C "$TMP_DIR/generated-template" CLI="$INSTALL_VENV/bin/md-blueprints" init-guides
make -C "$TMP_DIR/generated-template" CLI="$INSTALL_VENV/bin/md-blueprints" update-guides
mkdir -p "$TMP_DIR/dbt-project/models"
cat > "$TMP_DIR/dbt-project/dbt_project.yml" <<'YAML'
name: guide_smoke
YAML
cat > "$TMP_DIR/dbt-project/models/schema.yaml" <<'YAML'
version: 2
models:
  - name: orders
    description: One row per completed order.
YAML
"$INSTALL_VENV/bin/md-blueprints" guides --root "$TMP_DIR/generated-template" \
  --dbt "$TMP_DIR/dbt-project" > "$TMP_DIR/guide-context.md"
grep -q "One row per completed order" "$TMP_DIR/guide-context.md"
grep -q "Claude, ChatGPT, or Codex" "$TMP_DIR/guide-context.md"
test ! -e "$TMP_DIR/generated-template/guides/repository-overview"
"$INSTALL_VENV/bin/md-blueprints" validate --root "$TMP_DIR/generated-template"
"$INSTALL_VENV/bin/md-blueprints" render \
  --root "$TMP_DIR/generated-template" \
  --target preview \
  --branch feature/package-smoke \
  --blueprints 123 > "$TMP_DIR/generated-project-render.json"
grep -q "_123_preview_feature_package_smoke" "$TMP_DIR/generated-project-render.json"
grep -q '"alias": "_123"' "$TMP_DIR/generated-project-render.json"
grep -q 'url: "md:_share/example/00000000-0000-0000-0000-000000000000"' \
  "$TMP_DIR/generated-template/dives/external-wheel-dashboard/blueprint.yml"

grep -q "CLI_VERSION := ${CLI_VERSION}" "$TMP_DIR/generated-template/Makefile"
# These assertions intentionally match literal Make variable expressions.
# shellcheck disable=SC2016
grep -Fq 'CLI_SOURCE := git+https://github.com/motherduckdb/motherduck-blueprints.git@v$(CLI_VERSION)' "$TMP_DIR/generated-template/Makefile"
# shellcheck disable=SC2016
grep -Fq 'installed_version="$$( [ -x "$(CLI)" ] && "$(CLI)" --version' "$TMP_DIR/generated-template/Makefile"
# shellcheck disable=SC2016
grep -Fq 'md-blueprints @ $(CLI_SOURCE)' "$TMP_DIR/generated-template/Makefile"
# shellcheck disable=SC2016
grep -Fq 'install-deploy: $(CLI)' "$TMP_DIR/generated-template/Makefile"
# shellcheck disable=SC2016
grep -Fq '$(CLI) install-cli' "$TMP_DIR/generated-template/Makefile"
grep -q "motherduckdb/motherduck-blueprints/.github/workflows/reusable_deploy_blueprints.yaml@v${CLI_VERSION}" "$TMP_DIR/generated-template/.github/workflows/deploy_blueprints.yaml"
test -f "$TMP_DIR/generated-template/.dive-preview/.env.example"
test -f "$TMP_DIR/generated-template/LICENSE"
test -f "$TMP_DIR/generated-template/AGENTS.md"
test ! -d "$TMP_DIR/generated-template/templates"
test ! -d "$TMP_DIR/generated-template/shared"
test ! -e "$TMP_DIR/generated-template/src"
test ! -e "$TMP_DIR/generated-template/pyproject.toml"
test ! -e "$TMP_DIR/generated-template/CHANGELOG.md"

"$INSTALL_VENV/bin/python" - "$CLI_VERSION" "$REPO_ROOT" <<'PY'
import importlib.metadata
import json
import sys
from importlib import resources
from pathlib import Path

cli_version = sys.argv[1]
version = importlib.metadata.version("md-blueprints")
if version != cli_version:
    raise SystemExit(f"installed metadata version {version} does not match md-blueprints --version {cli_version}")
package = resources.files("md_blueprints")
source_root = Path(sys.argv[2])
for destination, source in json.loads(package.joinpath("asset-map.json").read_text()).items():
    assert package.joinpath(destination).read_bytes() == (source_root / source).read_bytes(), destination
for schema in ["motherduck-root.schema.json", "blueprint.schema.json"]:
    payload = package.joinpath("schemas", "v1", schema).read_text(encoding="utf-8")
    json.loads(payload)
template = package.joinpath("template_repo", "Makefile").read_text(encoding="utf-8")
if "__MD_BLUEPRINTS_VERSION__" not in template:
    raise SystemExit("template package data did not include unstamped Makefile")
print(f"installed md-blueprints package OK: {version}")
PY

echo "Package smoke test passed."
