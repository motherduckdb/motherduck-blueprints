#!/usr/bin/env bash
#
# Verify that a commit is ready to be tagged as a release. Run from a full checkout of main.
#
set -euo pipefail

VERSION="${1:-}"
COMMIT="${2:-}"
REPOSITORY="${GITHUB_REPOSITORY:-motherduckdb/motherduck-blueprints}"
APPROVAL_ENVIRONMENT="release-approval"

fail() {
  echo "$1" >&2
  exit 1
}

[[ "$VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "Version must match vMAJOR.MINOR.PATCH."
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || fail "Commit must be a full 40-character SHA."

git fetch --quiet --no-tags origin main
git merge-base --is-ancestor "$COMMIT" FETCH_HEAD 2>/dev/null || fail "Commit ${COMMIT} is not on origin/main."

existing="$(git ls-remote origin "refs/tags/${VERSION}")"
[ -z "$existing" ] || fail "Tag ${VERSION} already exists. If its release did not start, run: gh workflow run release.yaml --ref ${VERSION}"

# Check the metadata and notes of the commit being released, which can be older than main.
tree="$(mktemp -d)"
trap 'rm -rf "$tree"' EXIT
git archive "$COMMIT" | tar -x -C "$tree"
(cd "$tree" && ./scripts/check-release-version.sh "$VERSION")

# release.yaml on main is the dry run that also checks the template credential.
for workflow in ci.yaml release.yaml; do
  conclusion="$(gh api "repos/${REPOSITORY}/actions/workflows/${workflow}/runs?head_sha=${COMMIT}&branch=main&per_page=100" \
    --jq '[.workflow_runs[] | select(.event == "push" or .event == "workflow_dispatch")] | sort_by(.run_number) | last | .conclusion // "missing or unfinished"')"
  [ "$conclusion" = "success" ] || fail "The latest ${workflow} run on main for ${COMMIT} must succeed first (found: ${conclusion})."
done

# GitHub creates a missing environment without protection, which would skip the approval.
reviewers="$(gh api "repos/${REPOSITORY}/environments/${APPROVAL_ENVIRONMENT}" \
  --jq '[.protection_rules[] | select(.type == "required_reviewers") | .reviewers[]] | length')"
[ "$reviewers" -gt 0 ] || fail "Environment ${APPROVAL_ENVIRONMENT} must have a required reviewer."

echo "Ready to release ${VERSION} from ${COMMIT}."
