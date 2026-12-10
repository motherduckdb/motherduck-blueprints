## Highlights

- A deployed Dive mounts the shares its target declares. Deploy writes `REQUIRED_DATABASES` into the deployed source from the target's rendered `requiredResources`, so a pull request preview and production can read different shares under one alias. [#196](https://github.com/motherduckdb/motherduck-blueprints/pull/196)
- Blueprints supports DuckDB 2.0.1. It installs MotherDuck CLI `v2.0.1-2026-12-84`, which embeds DuckDB 2.0.1, and the action's Python backend, the starter Flight, the scaffolds, and the examples use DuckDB 2.0.1. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193), [#194](https://github.com/motherduckdb/motherduck-blueprints/pull/194)
- `plan` notes when a deploy would make a Guide shared with the organization private, and deploy narrows Guide access before saving content and widens it last. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)
- `make validate` warns about Flights that pin DuckDB 2.0.0, which MotherDuck refuses. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)

## Upgrading from v0.11.2

v0.11.4 is a patch release. It includes the changes from v0.11.3, so the steps and the Compatibility items below cover the whole upgrade from v0.11.2. It changes no manifest fields. A deployed Dive with `requiredResources` now attaches only those mounts. Deploys from the GitHub Action run on DuckDB 2.0.1, and new Flights pin `duckdb==2.0.1`. Existing Flights keep their pins, and MotherDuck still supports DuckDB 1.5.6. Generated repositories pin exact versions, so the upgrade must name this version explicitly. Workflows that reference the floating `@v0` tag receive the release automatically.

1. Run `make upgrade VERSION=0.11.4`.
2. Run `make install-deploy` to install the pinned MotherDuck CLI.
3. Run `make validate`. Then open a pull request and review the preview plan before merging.

The upgrade changes the version pin in `.github/workflows/deploy_blueprints.yaml`, so the pull request previews every package and the merge redeploys every package. Existing Dives pick up the mount fix from that redeploy.

Review these items in the [Compatibility](#compatibility) section before upgrading:

- Dives that query a database their `requiredResources` does not declare, and bundled Dives whose source binds `REQUIRED_DATABASES` in a form other than `export const`.
- Flights you move to DuckDB 2.0.1 whose SQL uses correlated subqueries such as `EXISTS (...)` or `IN (SELECT ...)`.
- Scripts that run `motherduck guide init --access` or edit `access` in `guide.metadata.json`.
- Guides deployed with the default `access: user` that someone shared with the organization in the web app.

## Features

- The action's Python backend installs DuckDB 2.0.1, or 1.5.6 when the action's `python-version` input is 3.10, because DuckDB 2.0.1 needs Python 3.11. The `deploy` extra accepts DuckDB 1.4 to 2.0.1 and excludes 2.0.0. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193), [#194](https://github.com/motherduckdb/motherduck-blueprints/pull/194)
- The starter Flight, the `make new-flight` and `make new-project` scaffolds, and the examples list `duckdb==2.0.1`, and `make validate` suggests that version for a Flight that imports `duckdb` without listing it. [#194](https://github.com/motherduckdb/motherduck-blueprints/pull/194)
- `make validate` and `doctor` warn about a Flight whose `requirements.txt` pins `duckdb` 2.0.0, including hashed lock files. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)
- `plan` notes when a deploy would make a Guide private that is shared with the organization. Since MotherDuck release `v2.0.1-2026-12-68`, a Guide's owner can remove organization access without the admin role, so such a deploy succeeds for any owner. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)

## Bug Fixes

- A deployed Dive binds its mounts when it is opened. Before, deploy removed `REQUIRED_DATABASES` from the source and passed the mounts only as the version's `required_resources`, which the Dive viewer does not read yet. A Dive ran against the viewer's own databases: a mount whose alias differs from a database the viewer has attached failed with `schema "<alias>.main" does not exist`, and a preview could read production data under the same alias. A Dive with no mounts is deployed as before. [#196](https://github.com/motherduckdb/motherduck-blueprints/pull/196)
- Removing `export const REQUIRED_DATABASES` from a Dive keeps a statement that follows it on the same line, and removes an indented multi-line export whole. Before, the rest of the line was deleted with a single-line export, and an indented multi-line export left its array body in the deployed source. [#196](https://github.com/motherduckdb/motherduck-blueprints/pull/196)
- Deploy makes a Guide private before it saves new content, and shares it with the organization only after everything else is saved. Before, a deploy that failed after saving content could leave new content shared with the organization while the manifest kept the Guide private. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)
- When a Flight run fails with `Failed to bind column reference`, Blueprints adds a hint to rewrite the correlated subquery as a join or pin `duckdb==1.5.6` for that Flight. [#194](https://github.com/motherduckdb/motherduck-blueprints/pull/194)

## Compatibility

- **A deployed Dive attaches only the mounts in `requiredResources`.** It no longer runs against the databases of the person opening it, so declare every database the Dive reads. `plan` and `deploy` stop before any write when the source's `REQUIRED_DATABASES` mounts an alias that `requiredResources` does not declare, or when the source binds or exports the name in a form deploy cannot replace, such as `export let` or a bundler's `export { REQUIRED_DATABASES }`. A Dive with an empty `requiredResources` is deployed as before. Refer to [dive-source-mounts-from-manifest](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.11.4/docs/breaking-changes.md#dive-source-mounts-from-manifest). [#196](https://github.com/motherduckdb/motherduck-blueprints/pull/196)
- **New Flights default to DuckDB 2.0.1.** DuckDB 2.0.1 with the MotherDuck extension loaded can fail to plan some queries that combine correlated subqueries, with `INTERNAL Error: Failed to bind column reference`. Rewrite such a subquery as a join, or pin `duckdb==1.5.6` for that Flight. Refer to [flights-default-duckdb-2-0-1](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.11.4/docs/breaking-changes.md#flights-default-duckdb-2-0-1). [#194](https://github.com/motherduckdb/motherduck-blueprints/pull/194)
- **The pinned MotherDuck CLI changes.** Blueprints installs `v2.0.1-2026-12-84` instead of `v1.5.6-2026-11-616`. A new Guide is private, `guide push` changes sharing only with `--access`, `guide init` no longer takes `--access`, and `guide.metadata.json` no longer records access. Blueprints deploys Guides through SQL, so `access` in `blueprint.yml` still decides who can read a deployed Guide. Run `make install-deploy` after upgrading. Refer to [cli-guide-access-flag](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.11.4/docs/breaking-changes.md#cli-guide-access-flag). [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)
- **Deploy keeps Guide access as the manifest says.** A Guide shared with the organization in the web app becomes private again on the next deploy unless its manifest says `access: organization`. `plan` now shows this before it happens. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193)

## Maintenance

- The [Dives reference](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.11.4/docs/blueprint-yml-reference.md#dives), the [Guides reference](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.11.4/docs/blueprint-yml-reference.md#guides), the [MotherDuck CLI page](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.11.4/docs/motherduck-cli.md), the setup troubleshooting table, and the agent instructions describe these changes. [#193](https://github.com/motherduckdb/motherduck-blueprints/pull/193), [#194](https://github.com/motherduckdb/motherduck-blueprints/pull/194), [#196](https://github.com/motherduckdb/motherduck-blueprints/pull/196)
- The package and action pins are updated to 0.11.4. [#197](https://github.com/motherduckdb/motherduck-blueprints/pull/197)

**Full diff:** https://github.com/motherduckdb/motherduck-blueprints/compare/v0.11.2...v0.11.4
