# Upgrade MotherDuck Blueprints

A project created from the template pins a version in its Makefile and GitHub workflows. New releases leave your repository unchanged until you update those pins. If you use the floating `@v0` reference, workflow changes arrive automatically. Check the version in your Makefile separately.

## Upgrade to 0.16.0

**Start on a branch in your generated project.** Read the [release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.16.0) and the [compatibility entries](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.16.0/docs/breaking-changes.md#v0160) newer than your current version. The copy of these docs in an older project can be out of date.

| Who is affected | What to do |
| --- | --- |
| Everyone | Run `make validate` on a branch first. It now rejects [Dive, requirements and chart files that are not UTF-8](breaking-changes.md#source-files-utf8). |
| Everyone upgrading from 0.14.0 | `make validate` also rejects [schedules that MotherDuck refuses or that never run](breaking-changes.md#schedule-cron-never-runs) and [a name shared by a resource with an `id` and one without](breaking-changes.md#name-shared-with-bound-resource). |
| Teams that deploy Flights with an organization admin's token | A Flight without an `id` [matches only Flights that the deployment identity owns](breaking-changes.md#flight-owned-by-someone-else). Run `plan` with that token before you merge. |
| Projects with Dives | [Refresh the local preview](#refresh-the-local-preview) to run it on DuckDB 2.0.1. |
| Teams that link Flights to GitHub in MotherDuck | `plan` and `deploy` now stop for a Flight with an active link. [Choose one deployment owner](breaking-changes.md#flight-github-link) for each Flight. |
| Everyone upgrading from 0.12.0 | Keep `schemaVersion: 1` and existing local Flights. Review [share filter verification](breaking-changes.md#missing-share-filter-row) and [plan and export notes](breaking-changes.md#flight-and-dive-reporting). |
| Teams opting into GitHub Flights or run usage | Use Python 3.11+ in Actions. Refresh the [editor schema](#compare-template-files) before adding [a GitHub source](blueprint-yml-reference.md#github-flight-sources). Usage requires query history permission only when requested. |
| Everyone upgrading from 0.11.4 | Keep `schemaVersion: 1`. No package rewrite is required. Review [stricter verification](breaking-changes.md#verify-managed-access). A deployment can now fail if the identity cannot read a managed grant or if the live settings still differ after a write. |
| Projects with Dives coming from before 0.12.0 | [Refresh the local preview](#refresh-the-local-preview) to pick up the [build change](breaking-changes.md#preview-build-without-credentials). Use the dev server to open a live dashboard. |
| Projects using the native CLI for export or live commands | Run `make install-deploy` after updating the pins. This installs the tested MotherDuck CLI, `v2.0.1-2026-12-537`. |
| Teams publishing Guides | Keep existing `access` settings. They control organization access. Omitting `grants` preserves named readers. [Add user or role grants](blueprint-yml-reference.md#guides) only if you want to manage them here. |
| Tooling contributors using Python 3.10 | [Run the dependency audit on Python 3.11+](breaking-changes.md#development-audit-python-version). The CLI and deployment runtime still support 3.10. |

### 1. Inspect the proposed changes

Run the following from the root of your project. The first command shows the current pin. The second prepares that CLI locally. The third prints a diff without editing the pins.

```bash
grep '^CLI_VERSION' Makefile
make cli
.venv/bin/md-blueprints upgrade --to 0.16.0
```

Check the proposed workflow changes, including any new forwarding of `MOTHERDUCK_TOKEN`. **Changing the generated deploy workflow selects every package** for the PR preview and the push to `main`. Review schedules, `runOnDeploy`, grants and live data references before opening the PR. With staging, the push deploys staging and a published release promotes production.

### 2. Update the pins and check the project

```bash
make upgrade VERSION=0.16.0
make validate
make doctor
.venv/bin/md-blueprints list
git diff -- Makefile .github/workflows
```

`make upgrade` writes the pins. The next `make validate` installs the new CLI. Look for `tooling pins: aligned at 0.16.0` in the Doctor report and review any warnings. The CLI's `list` command works even when an older Makefile has no `make list` shortcut.

If your project predates `make upgrade`, update `CLI_VERSION` and every Blueprints `uses:` reference to the same published version, preserving custom workflow settings. [Compare your files](#compare-template-files) before adding newer targets.

### Refresh the local preview

Skip this step if you have no `.dive-preview/` directory. First inspect which support files differ.

```bash
.venv/bin/md-blueprints sync-preview
```

Save any custom changes before applying the refresh. This replaces the listed support files, including build configuration and dependency pins. It preserves your local `.env` and your Dive source. Run the following, substituting an existing Dive package name if you removed Wikipedia.

```bash
.venv/bin/md-blueprints sync-preview --write
make preview-smoke wikipedia-pageviews
git diff -- .dive-preview
```

Newer Makefiles also provide `make sync-preview`, which **writes** immediately. Never publish the smoke build. Use `make preview wikipedia-pageviews` for a [live local dashboard](setup-your-repository.md#work-locally-optional).

### Compare template files

The upgrade preserves your README, agent instructions, examples, editor schemas, workflow triggers and custom Makefile targets. It does not add new workflows. To review upstream changes, generate a clean copy with the updated CLI **outside your project**.

```bash
fresh="$(mktemp -d)"
.venv/bin/md-blueprints init "$fresh"
git diff --no-index -- Makefile "$fresh/Makefile"
git diff --no-index -- schemas "$fresh/schemas"
```

Each `git diff --no-index` exits with status 1 when files differ. Compare `README.md`, `AGENTS.md`, `docs/`, `examples/` and `.github/workflows/` the same way. Bring across what you need, such as the `list` target or the editor schema for Guide grants. Keep local changes, account identities and deployed resource names intact. A change to `schemas/` also selects every package.

### 3. Review the rollout

Run `make validate` again after integrating changes. Review `git status` and `git diff`, then open a PR. Inspect the preview plan and verification in **Deploy Blueprints**. After merging, check the push run for the same commit. A failed postcheck leaves applied changes in place. [Inspect the live plan](github-action.md#checks-before-and-after-deployment) before retrying.

## CLI and Action Pinning

| Component | How it gets its version |
| --- | --- |
| Blueprints CLI | The generated Makefile installs `md-blueprints` from the exact Git tag in `CLI_VERSION` into `.venv/`. |
| Reusable workflows and direct action calls | Each `uses:` entry pins a release such as `motherduckdb/motherduck-blueprints@v0.16.0`. The action installs its own dependencies. |
| Native MotherDuck CLI | `make install-deploy` installs the version tested with the current Blueprints release. `motherduck upgrade` updates it independently. |
| Local Dive preview | `sync-preview` copies support files from the installed Blueprints package. The lockfile keeps the preview aligned with the [Dive runtime](repository-reference.md#dives). |

## Customer Upgrade Loop

For the latest published release, run `.venv/bin/md-blueprints upgrade` to see the diff, then `make upgrade` to apply it. The scheduled **Blueprints Doctor** workflow opens or updates an issue when a new release is available, pins drift or a schema migration is required. `make doctor` runs offline and reports the state of the installed version.

## Existing customer workflows

The upgrade updates Blueprints references in `.github/workflows/` and adds explicit token forwarding to standard deploy and cleanup callers that omit `secrets`. Existing secret blocks, custom jobs and triggers are preserved. Check any `secrets: inherit` warnings manually. See [reusable workflow configuration](github-action.md#customize-the-reusable-workflows).

## Schema Source of Truth

The installed CLI validates against its packaged schemas. Files under `schemas/v1/` are editor copies. A Doctor message that a copy differs can be resolved by [comparing template files](#compare-template-files). If a new field is rejected, check for a spelling error or an older CLI before changing the schema.

## requiredCliVersion

To keep an older CLI from silently missing a feature your repository relies on, set a minimum version in `motherduck.yml`. For example, a project using named Guide grants can declare

```yaml
schemaVersion: 1
requiredCliVersion: ">=0.14.0"
```

This checks the installed version. It does not install a different CLI.

## Schema Change Policy

The current release supports schema version 1. Optional fields can be added without changing that number. Check [breaking changes](breaking-changes.md) for behavior changes even when the schema stays the same.

## Migrations

`make migrate` previews schema changes. The underlying `md-blueprints migrate --to latest` command prints a diff and only writes with `--write`. It validates all proposed documents before writing sequentially. An operating system error during writes can leave a partial update, so review the diff on a branch. Version 1 projects need no schema migration for 0.14.0.

## Update tooling together

Use the [upgrade checklist](#upgrade-to-0160) to keep CLI, workflow and action pins aligned. Inspect the release diff before changing the project.
