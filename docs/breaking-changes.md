# Breaking changes

This page lists every backward-incompatible change in MotherDuck Blueprints, newest release first. Use it when an upgrade makes `make validate`, `plan`, `deploy`, or preview cleanup fail, or when behavior changes after an upgrade.

## How to use this page

- **From an error.** Errors added by a breaking change end with `see docs/breaking-changes.md#<entry>`. Jump to that entry.
- **Before an upgrade.** Read every entry between your current version and the target version. Run each entry's **Find** step.
- **To change the behavior.** Each entry names the code under **Implemented in**. With the local tooling installed, it is in `.venv/lib/python*/site-packages/md_blueprints/`. Report problems or propose improvements in [motherduckdb/motherduck-blueprints issues](https://github.com/motherduckdb/motherduck-blueprints/issues) and name the entry.

Each entry has the same fields: **Changed in**, **What changed**, **Symptom**, **Find**, **Fix**, and **Implemented in**.

## v0.16.0

### source-files-utf8

- **Changed in:** v0.16.0
- **What changed:** validation rejects a Dive source, or a local Flight's requirements or chart file, that is not UTF-8 text. Flight source and Guides were already checked. Before, such a file passed validation. A Dive then stopped `plan` and `deploy` with a decoding error that did not name the file, and a requirements or chart file was only read during the deployment. A resource with `deploy: false` is checked too.
- **Symptom:** `make validate` fails with `the file is not UTF-8 text`.
- **Find:** `make validate`.
- **Fix:** save the named file with UTF-8 encoding.
- **Implemented in:** `md_blueprints.project.require_text_file`.

## v0.15.0

### schedule-cron-never-runs

- **Changed in:** v0.15.0
- **What changed:** validation rejects a `scheduleCron` range that runs backwards, such as `30-10`, and a day of month that never occurs in the chosen months, such as `0 0 31 2 *`. MotherDuck refuses both. Before, they passed validation and the Flight create or update failed at deploy time, after earlier resources in the deployment were applied. An empty step, such as `*/ * * * *`, is now also reported under [schedule-cron-fields](#schedule-cron-fields).
- **Symptom:** `make validate` fails with `must use a range whose start is not after its end` or `never occurs in the configured months`.
- **Find:** `make validate`.
- **Fix:** write the range in ascending order, split a range that wraps around, for example `22-23,0-5`, or choose a day that exists in one of the months.
- **Implemented in:** `md_blueprints.project.cron_problem`.

### name-shared-with-bound-resource

- **Changed in:** v0.15.0
- **What changed:** validation rejects 2 enabled Flights, Dives or Guides with the same name in one target when one sets `id` and another does not. Blueprints finds the one without an `id` by name, so both packages could update the same live resource and overwrite each other. Previously only equal names without an `id`, or equal ids, were reported.
- **Symptom:** `make validate` fails with `Duplicate names in target <target>` and `but only <resource> sets an id`.
- **Find:** `make validate`.
- **Fix:** rename one of them, set `id` on both, or set `deploy: false` on the one that should not deploy.
- **Implemented in:** `md_blueprints.project.Project._validate_uniqueness`.

### flight-owned-by-someone-else

- **Changed in:** v0.15.0
- **What changed:** a Flight without an `id` matches only Flights that the deployment identity owns. An organization admin sees everyone's Flights, so a colleague's Flight with the same name could previously be matched or reported as a duplicate. When only someone else's Flight has the name, `plan` and `deploy` now stop before any write. Before, the deployment failed when it reached the Flight, because MotherDuck lets only the creator update it.
- **Symptom:** the plan fails with `a Flight with this name belongs to another owner`.
- **Find:** run `motherduck flight list --all --output json` with the deployment identity and compare `owner_name`.
- **Fix:** deploy with the identity that owns the Flight, or rename or delete the other Flight.
- **Implemented in:** `md_blueprints.deploy.Deployer._list_owned_flight_ids` and `_deploy_plan_records`.

## v0.14.0

### flight-github-link

- **Changed in:** v0.14.0
- **What changed:** `plan` and `deploy` stop before any write when an enabled Flight has an active MotherDuck GitHub link, in any state except `paused`. MotherDuck added links in release `v2.0.1-2026-12-565` and refuses other changes to what a link syncs. A deployment whose content already matched the live Flight could previously succeed. An export of a linked Flight also includes `githubLink` and a warning.
- **Symptom:** The plan fails with `linked to GitHub folder`. Consumers that reject extra export fields may fail.
- **Find:** Run `motherduck flight list --all --output json` with the deployment identity and look for a `github_link` whose state is not `paused`.
- **Fix:** Choose [one deployment owner](blueprint-yml-reference.md#flights-linked-to-github). To keep syncing from GitHub, set `deploy: false` under the linked target, such as `targets.prod`, so that [previews keep working](sync-flights-from-github.md). Or run `motherduck github flight unlink FLIGHT_UUID` to deploy from Blueprints. Unlinking keeps the live version. Allow the optional `githubLink` field in report parsers.
- **Implemented in:** `md_blueprints.deploy.Deployer._check_github_link` and `md_blueprints.importer.convert`.

## v0.13.0

### missing-share-filter-row

- **Changed in:** v0.13.0
- **What changed:** Only a single owned-share row with a null `include_pattern` confirms an unfiltered share. A missing or ambiguous row previously could pass as a reset.
- **Symptom:** A plan reports unreadable state and proposes reconciliation. Verification fails if it cannot confirm the filter.
- **Find:** Check packages with `includePattern: null` and run `plan` with the target identity. Inspect `SELECT name, include_pattern FROM md_list_database_shares()` under that identity.
- **Fix:** Confirm the share still exists and use the owning identity. If another tool manages filtering, omit `includePattern`. Run `verify` again.
- **Implemented in:** `md_blueprints.deploy.Deployer._live_include_pattern` and `_managed_share_plan`.

### flight-and-dive-reporting

- **Changed in:** v0.13.0
- **What changed:** Plan notes for a new Dive no longer mention an organization exemption or a possible default grant revocation. A Flight export can include `sourceOrigin.github` and an ownership warning for a version read from GitHub.
- **Symptom:** Consumers matching exact plan text or rejecting extra report fields may fail.
- **Find:** Check parsers of `plan --json`, `import` and `import.json`.
- **Fix:** Read the structured action and ID fields, treat notes as display text, and allow optional origin metadata. Existing Dive grants and local Flight manifests are unchanged.
- **Implemented in:** `md_blueprints.deploy.NEW_DIVE_WITHOUT_GRANTS_NOTE`, `Deployer._object_grant_plan_note` and `md_blueprints.importer.convert`.

## v0.12.0

### preview-build-without-credentials

- **Changed in:** v0.12.0
- **What changed:** The generated Dive preview exposes `VITE_*` environment variables only to the development server. A smoke build checks that the Dive compiles and excludes those values from static output.
- **Symptom:** Opening a static build no longer starts a live session, even with `VITE_MOTHERDUCK_TOKEN` set during the build.
- **Find:** Check whether a local workflow serves or distributes `.dive-preview/dist/`. Treat earlier builds made with credentials as sensitive. If a build was shared, revoke any exposed token.
- **Fix:** After upgrading, review `.venv/bin/md-blueprints sync-preview`, then apply with `--write`. Run `make preview NAME=<package>` for local development. Use the deployed Dive for sharing.
- **Implemented in:** `.dive-preview/vite.config.ts`.

### verify-managed-access

- **Changed in:** v0.12.0
- **What changed:** Previously, a live object could pass verification even if the plan still proposed grant or share filter changes. `verify` and the default deploy postcheck now check declared Flight, Dive, Guide and share grants, Guide organization access, and share `includePattern` when managed. Missing grants, extra authoritative grants, different settings and unreadable managed state fail verification. Extra additive grants are allowed.
- **Symptom:** A previously green check can now report `Verification found` or `Verification could not check`. A postcheck failure after deployment means writes already ran. Blueprints does not roll them back. Preflight errors still stop deployment before any write.
- **Find:** Run `make verify NAME=<package>` and `make plan NAME=<package>` with the same target and deployment identity. For a preview, add the same `BRANCH=<branch>` to both commands.
- **Fix:** Check the identity's ability to list grantees, confirm which tool owns the grants, and review the plan before redeploying. If another tool manages user and role grants, omit `grants` on that resource. A Guide's `access` always controls organization access. Run `verify` again after correcting the live state.
- **Implemented in:** `md_blueprints.deploy.Deployer._verify_rendered`, `_plan_object_grants`, `_plan_guide_access` and `_managed_share_plan`.

### development-audit-python-version

- **Changed in:** v0.12.0
- **What changed:** On Python 3.10 the optional `dev` extra no longer installs `pip-audit`. The auditor's file cache depends on `filelock`, whose patched versions require Python 3.11 or newer. CLI and deployment requirements are unchanged.
- **Symptom:** A Python 3.10 development environment reports `No module named pip_audit` when you run a dependency audit.
- **Find:** Check `python --version` in the environment where you run the audit.
- **Fix:** Install the `dev` extra in a Python 3.11 or newer environment for audits. Python 3.10 can still run the test suite.
- **Implemented in:** The `dev` extra in the package metadata.

## v0.11.4

Generated repositories pick up this change with `make upgrade VERSION=0.11.4`. Merging the upgrade redeploys every package, so existing Dives are deployed with their mounts.

### dive-source-mounts-from-manifest

- **Changed in:** v0.11.4
- **What changed:** deploy writes `export const REQUIRED_DATABASES` into a Dive's deployed source from the `requiredResources` its target renders. Before, the deployed source had no such export, so a Dive ran against the databases the person opening it had attached. A deployed Dive with `requiredResources` now attaches only those mounts. A Dive with an empty `requiredResources` is deployed as before.
- **Symptom:** `plan` and `deploy` fail before any write with one of two errors:
  - `Dive <package>.<key>: the source's REQUIRED_DATABASES mounts <alias>, which requiredResources does not declare`.
  - `Dive <package>.<key>: the source binds REQUIRED_DATABASES with ..., a form deploy cannot replace`. This covers `export let`, `var REQUIRED_DATABASES` with `export { REQUIRED_DATABASES }`, an import of the name, and a bundle that exports it under a renamed variable.

  A Dive that queries a database neither list names passes both checks, and then fails when opened with `Catalog Error: ... does not exist`. The first check reads only a static array: a single-line export that is not one, such as `= load();`, deploys as before and its aliases are not compared.
- **Find:** `plan` reports the first affected Dive in each run. To find the rest, compare the databases each Dive queries with the `requiredResources` in its `blueprint.yml`.
- **Fix:** declare every database the Dive reads under `requiredResources`. Write the local-preview list as `export const REQUIRED_DATABASES = [...]`, or remove it. For a bundled Dive, remove the list from the source before bundling.
- **Implemented in:** `md_blueprints.deploy.required_databases_declaration`, `other_required_databases_binding` and `Deployer._preflight_dive_sources`.

## v0.11.3

Generated repositories pick up these changes with `make upgrade VERSION=0.11.3` followed by `make install-deploy`.

### flights-default-duckdb-2-0-1

- **Changed in:** v0.11.3
- **What changed:** the starter Flight, the `make new-flight` and `make new-project` scaffolds, and the examples list `duckdb==2.0.1` instead of `duckdb==1.5.6`, and `make validate` suggests 2.0.1 for a Flight that does not list `duckdb`. The action's Python backend installs DuckDB 2.0.1, or 1.5.6 when its `python-version` input is 3.10. Existing Flights keep their pins.
- **Symptom:** a Flight created from the new scaffolds, or moved to 2.0.1, fails with `INTERNAL Error: Failed to bind column reference` for a query that ran on DuckDB 1.5.6. DuckDB 2.0.1 with the MotherDuck extension loaded can fail to plan queries that combine correlated subqueries, such as `EXISTS (...)` or `IN (SELECT ...)` under a join or in a `UNION ALL` branch.
- **Find:** run `grep -rn "duckdb==2.0.1" --include=requirements.txt .` to list Flights on 2.0.1, then search their SQL for `EXISTS` and `IN (SELECT`.
- **Fix:** rewrite the correlated subquery as a join, or pin `duckdb==1.5.6` in that Flight's `requirements.txt`. MotherDuck supports both versions.
- **Implemented in:** `FLIGHT_DUCKDB_VERSION` in `md_blueprints.diagnostics`, `constraints/action.txt`, and the scaffold `requirements.txt`.

### cli-guide-access-flag

- **Changed in:** v0.11.3
- **What changed:** `make install-deploy` installs MotherDuck CLI `v2.0.1-2026-12-84`. In this CLI, a new Guide is private, `motherduck guide push` changes who can read a Guide only when you pass `--access`, `motherduck guide init` no longer takes `--access`, and `guide.metadata.json` no longer records access. Blueprints does not call these commands; deploy sets a Guide's access from `blueprint.yml` through SQL.
- **Symptom:** a script or runbook that runs `motherduck guide init --access organization`, or that edits `access` in `guide.metadata.json`, prints a warning that the value is ignored and pushes the Guide private.
- **Find:** search scripts, workflows, and runbooks for `guide init`, `guide push`, and `guide.metadata.json`.
- **Fix:** pass `--access organization` to `motherduck guide push` to share a Guide with the organization, or `--access user` to make it private. To manage a Guide from this repository, declare it under `resources.guides` with `access`.
- **Implemented in:** `md_blueprints.motherduck_cli.SUPPORTED_VERSION`.

## v0.11.2

Generated repositories pick up these changes with `make upgrade VERSION=0.11.2`, followed by `make sync-preview`. Run `make validate` after the upgrade.

### preview-usesqlquery-tanstack

- **Changed in:** v0.11.2
- **What changed:** the local Dive preview's `useSQLQuery` behaves like the production hook, which MotherDuck rebuilt on TanStack Query v5 (`@tanstack/query-core`) in release `v1.5.6-2026-11-616`. Production Dives already behave this way.
  - `status` is `pending`, `error`, or `success`. Before, it was `idle`, `loading`, `success`, or `error`.
  - The result adds `isPending` and `isFetching`. `isLoading` is true while connecting and during every fetch.
  - When the SQL changes, the previous rows stay on screen, with `isPlaceholderData` true, until the new rows arrive. Before, `data` became `undefined`.
  - `initialData` and `placeholderData` take raw rows, which `select` then transforms. Before, they took transformed data.
  - `refetch()` cancels a run in flight and does nothing while the query is disabled.
- **Symptom:** in the local preview, a comparison of `status` with `"idle"` or `"loading"` is never true, a section that emptied when a filter changed keeps the previous rows until the new ones arrive, and transformed rows passed as `initialData` or `placeholderData` together with `select` are transformed a second time.
- **Find:** search the Dive sources, for example with `grep -rnsE "status ?===? ?['\"](idle|loading)|initialData|placeholderData" dives/ projects/ blueprints/`.
- **Fix:** compare `status` with `"pending"`, show placeholders while `isPending` is true and an updating cue while `isFetching` is true, and pass raw rows as `initialData` and `placeholderData`. To clear the rows while new SQL loads, pass `placeholderData: () => undefined`. The [repository reference](repository-reference.md#dives) describes the hook.
- **Implemented in:** `useSQLQuery` in `.dive-preview/src/md-sdk-runtime.tsx`, which `make sync-preview` refreshes.

### deploy-extra-needs-duckdb-1-4

- **Changed in:** v0.11.2
- **What changed:** the `deploy` extra of `md-blueprints`, which installs the Python SQL backend, requires `duckdb` 1.4 or newer. Before, it accepted 1.1 or newer. MotherDuck no longer accepts DuckDB clients older than 1.4.
- **Symptom:** installing `md-blueprints[deploy]` into an environment that pins `duckdb` below 1.4 fails to resolve. Before, the installation succeeded, but every command that connects to MotherDuck failed.
- **Find:** run `pip show duckdb` in each environment that installs `md-blueprints[deploy]`. The GitHub Action installed DuckDB 1.5.6 in that release and is not affected, and neither is the MotherDuck CLI that `make install-deploy` installs.
- **Fix:** install `duckdb` 1.4 or newer, except 2.0.0. Since v0.11.3, Blueprints tests 2.0.1.
- **Implemented in:** the `deploy` extra in `pyproject.toml`.

## v0.10.6

Generated repositories pick up these changes with `make upgrade VERSION=0.10.6`. Run `make validate` after the upgrade.

### https-uses-certifi-bundle

- **Changed in:** v0.10.6
- **What changed:** the HTTPS requests that Blueprints makes itself (the MotherDuck CLI installer download, the GitHub latest-release check, and the MotherDuck users API) check certificates against the `certifi` bundle, or against the file named by `SSL_CERT_FILE` when that file exists. Before, they used the Python installation's default certificate store, which on most systems includes certificate authorities added to the operating system and the directory named by `SSL_CERT_DIR`. Requests made by the MotherDuck CLI and by `pip` are not affected.
- **Symptom:** on a network that inspects TLS with its own certificate authority, where that authority is trusted only through the operating system store or `SSL_CERT_DIR`, `make install-deploy` fails with `CERTIFICATE_VERIFY_FAILED`, `doctor --check-updates` and `upgrade` without a version report `Could not check latest md-blueprints release`, and `plan` warns `could not list organization users` and skips the username check.
- **Find:** run `make install-deploy` on each machine and runner that deploys. A failure that names `CERTIFICATE_VERIFY_FAILED` identifies the affected environments.
- **Fix:** set `SSL_CERT_FILE` to a PEM bundle that contains the inspecting certificate authority. A path that does not exist is ignored.
- **Implemented in:** `md_blueprints.tls.ssl_context`.

## v0.10.2

Generated repositories pick up these changes with `make upgrade VERSION=0.10.2`. Run `make validate` after the upgrade.

### guide-version-only-on-change

- **Changed in:** v0.10.2
- **What changed:** deploy appends a Guide version only when the content or the references differ from the live Guide, or when the manifest sets `externalId` and it differs from the live version's. Before, the commit SHA of the workflow run counted as the external ID, so a deploy from a newer commit appended a version with identical content.
- **Symptom:** after a deploy that did not change a Guide, its latest version and that version's external ID stay at the commit that last changed it.
- **Find:** look for automation that reads `version_external_id` from `MD_GET_GUIDE` and expects the most recently deployed commit.
- **Fix:** none needed for most repositories. To append a version on every deploy, set `externalId` in the manifest to a value that changes.
- **Implemented in:** `Deployer._deploy_guide`.

### stable-deploys-queue

- **Changed in:** v0.10.2
- **What changed:** in the reusable deploy workflow, staging and production deploy jobs set `queue: max` on their concurrency group. Every queued run now waits and deploys in order. Before, GitHub kept one pending run per group and cancelled the others, and because each push deploys only its own changes, a cancelled run's packages were not deployed.
- **Symptom:** several merges in quick succession produce one deploy per merge instead of some cancelled runs. On a GitHub Enterprise Server release that does not support `concurrency.queue`, the workflow is reported as invalid.
- **Find:** look for cancelled **Deploy prod Blueprints** or **Deploy staging Blueprints** jobs in earlier runs; run **Deploy Blueprints** manually for that target once to deploy what they skipped.
- **Fix:** none needed on github.com. On a GitHub Enterprise Server release without `concurrency.queue`, stay on v0.10.1 until the server is upgraded.
- **Implemented in:** the `deploy-stable` and `deploy-release-production` jobs of `.github/workflows/reusable_deploy_blueprints.yaml` in motherduckdb/motherduck-blueprints.

### deploy-job-timeouts

- **Changed in:** v0.10.2
- **What changed:** jobs of the reusable workflows have a timeout. Jobs that use the MotherDuck token follow the new `timeout-minutes` input: 120 minutes for deploys and 60 for preview cleanup. Jobs without the token stop after 15 minutes. A statement sent through the native MotherDuck CLI stops after 900 seconds. Before, a job could run until GitHub's limit of six hours.
- **Symptom:** a deploy that waits for a long Flight run with `waitForRun: success` is cancelled after two hours with `The job has exceeded the maximum execution time`.
- **Find:** search `blueprint.yml` files for `waitForRun: success` and compare each Flight's `maxRuntimeSec` and usual run time with 120 minutes.
- **Fix:** set `timeout-minutes` under `with:` in `.github/workflows/deploy_blueprints.yaml`. For the CLI limit, set `MD_BLUEPRINTS_QUERY_TIMEOUT_SECONDS`, or `0` for no limit.
- **Implemented in:** `.github/workflows/reusable_deploy_blueprints.yaml` and `reusable_cleanup_preview_blueprints.yaml` in motherduckdb/motherduck-blueprints, and `md_blueprints.motherduck_cli.query_timeout`.

## v0.10.1

Generated repositories pick up these changes with `make upgrade VERSION=0.10.1`. Run `make validate` after the upgrade.

### schema-booleans-are-not-numbers

- **Changed in:** v0.10.1
- **What changed:** validation compares fixed values as JSON Schema does, so a boolean never equals a number. Before, `true` passed where the schema requires `1` and `0` passed where it allows `false`.
  - `schemaVersion: true` is rejected. Before, it passed validation, but `migrate` and `doctor` reported it as an invalid schema version.
  - `waitForRun: 0` is rejected. Before, it passed validation and deployed as `waitForRun: false`.
- **Symptom:** `make validate` fails with `$.schemaVersion must equal 1` or `waitForRun must be one of 'success', False`.
- **Find:** search `motherduck.yml` and `blueprint.yml` files for `schemaVersion: true` and `waitForRun: 0`.
- **Fix:** write `schemaVersion: 1`, and `waitForRun: false` or `waitForRun: success`.
- **Implemented in:** `md_blueprints.schema.json_equal`.

## v0.10.0

Generated repositories pick up these changes with `make upgrade VERSION=0.10.0` followed by `make install-deploy`.

### cli-flight-logs-last-100-lines

- **Changed in:** v0.10.0
- **What changed:** `make install-deploy` installs MotherDuck CLI `v1.5.6-2026-11-37`. In this release, `motherduck flight logs` prints the last 100 lines of a run by default instead of the whole log. Blueprints does not call `flight logs` itself; deploy reads run logs through SQL.
- **Symptom:** a script or runbook that reads `motherduck flight logs` output receives only the end of a long log.
- **Find:** search scripts, workflows, and runbooks for `flight logs`.
- **Fix:** pass `--tail <n>` or `--head <n>` with a larger number, and page with `--offset`. With `--output json`, `next_offset` gives the offset of the next page and is `null` on the last page.
- **Implemented in:** `md_blueprints.motherduck_cli.SUPPORTED_VERSION`.

## v0.9.2

Generated repositories pick up these changes with `make upgrade VERSION=0.9.2`. Run `make validate` after the upgrade.

### schedule-cron-zero-step

- **Changed in:** v0.9.2
- **What changed:** a `scheduleCron` step of `0`, such as `*/0 * * * *`, is rejected at validation. Before, it passed validation and the Flight create or update failed at deploy time, after earlier resources in the deployment were applied.
- **Symptom:** `make validate` fails with `flights.<key>.scheduleCron '<value>' is not a valid 5-field UTC cron expression: <field> field '<value>' must use a step of 1 or more`.
- **Find:** search `blueprint.yml` files for `/0` in `scheduleCron`.
- **Fix:** use a step of 1 or more, for example `*/15 * * * *`, or remove the step.
- **Implemented in:** `md_blueprints.project.cron_problem`.

## v0.9.1

Generated repositories pick up these changes with `make upgrade VERSION=0.9.1`. Run `make validate` after the upgrade. Every change below either rejects a manifest that previously deployed something other than what it declared, or changes a value that was rendered incorrectly.

### branch-selects-preview

- **Changed in:** v0.9.1
- **What changed:** `--branch` scopes preview resources only.
  - `plan`, `deploy`, `verify`, and `render` with `--branch` and no `--target` use the `preview` target. Before, they used `prod`, so `deploy --branch feature/x` deployed to production.
  - `--branch` with any target other than `preview` is an error.
  - `cleanup` is unchanged.
- **Symptom:** `--branch scopes preview resources and cannot be used with target 'prod'`.
- **Find:** search scripts and workflows for `--branch` next to `--target prod` or `--target staging`.
- **Fix:** remove `--branch` for stable targets, or pass `--target preview`.
- **Implemented in:** `md_blueprints.cli._resolve_target`.

### variable-json-values

- **Changed in:** v0.9.1
- **What changed:** variables whose value is a boolean, empty, or a list render as JSON text, as Flight `config` values have since [flight-config-json-values](#flight-config-json-values). Before, they rendered as Python reprs.
  - `default: true` rendered as `True`. It is now `true`.
  - An empty `default:` rendered as `None`. It is now an empty string.
  - A list rendered as `['a', 'b']`. It is now `["a", "b"]`.
  - Strings and numbers are unchanged.
- **Symptom:** no error. A Flight `config` value or a resource name built from such a variable changes on the next deploy.
- **Find:** look for `variables` and `targets.<target>.variables` entries in `motherduck.yml` and `blueprint.yml` whose value is not a string or number, then run `make render-preview NAME` and `.venv/bin/md-blueprints render --target prod` to compare.
- **Fix:** none for Flight code that already expects JSON-style values. Code that compares with `"True"`, `"False"`, or `"None"` must compare with `"true"`, `"false"`, or `""`.
- **Implemented in:** `md_blueprints.template.as_text`.

### blueprint-target-variables-only

- **Changed in:** v0.9.1
- **What changed:** a top-level `targets.<target>` entry in `blueprint.yml` accepts only `variables`. Before, any other field was accepted and ignored, so a typo such as `varibles` silently kept the default values.
- **Symptom:** `make validate` fails with `<file>: Unknown field '<field>' at $.targets.<target>`.
- **Find:** `make validate`.
- **Fix:** correct the field name to `variables`. Resource overrides belong under `resources.<group>.<key>.targets.<target>`.
- **Implemented in:** `schemas/v1/blueprint.schema.json` (`blueprintTarget`).

### target-mode-values

- **Changed in:** v0.9.1
- **What changed:** `targets.<target>.mode` in `motherduck.yml` must be `preview` or `production`. Before, any string was accepted, and a typo such as `prodution` made `make export` refuse the target as a preview target.
- **Symptom:** `make validate` fails with `motherduck.yml: $.targets.<target>.mode must be one of 'preview', 'production'`.
- **Find:** `make validate`.
- **Fix:** set `mode: production` for stable targets and `mode: preview` for the preview target.
- **Implemented in:** `schemas/v1/motherduck-root.schema.json`.

### unterminated-template-reference

- **Changed in:** v0.9.1
- **What changed:** a `${` without its closing `}` fails validation. Before, it was deployed literally, for example as a share named `${var.share`.
- **Symptom:** `make validate` fails with `Unterminated template reference in '<value>'`.
- **Find:** `make validate`.
- **Fix:** add the closing `}`, or write `\${` for a literal `${`.
- **Implemented in:** `md_blueprints.template.Template.render`.

### schedule-cron-fields

- **Changed in:** v0.9.1
- **What changed:** `scheduleCron` is checked field by field, as the MotherDuck CLI checks it. Each field uses digits and `* , / -` only, without names such as `MON`, and stays within its range: minute 0-59, hour 0-23, day of month 1-31, month 1-12, and day of week 0-7. Before, only the number of fields was checked, so an invalid schedule failed at deploy time.
- **Symptom:** `make validate` fails with `flights.<key>.scheduleCron '<value>' is not a valid 5-field UTC cron expression`.
- **Find:** `make validate`.
- **Fix:** correct the field the message names, for example `0 6 * * 1` instead of `0 6 * * MON`.
- **Implemented in:** `md_blueprints.project.cron_problem`.

## v0.9.0

Generated repositories pick up these changes with `make upgrade VERSION=0.9.0`, except the preview change, which also needs `.venv/bin/md-blueprints sync-preview --write`. Workflows on the floating `@v0` tag pick up the plan change automatically. Release notes: [v0.9.0](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.9.0).

### preview-matches-dive-runtime

- **Changed in:** v0.9.0
- **What changed:** the local Dive preview builds against the production Dive runtime.
  - `@motherduck/react-sql-query` exports only the production v1 API: `useSQLQuery`, `useExport`, `useDiveState`, `useRunFlight`, `useFlightRun`, `quoteSqlIdentifier`, and `quoteSqlString`. Before, it also exported `useConnection`, `useConnectionStatus`, and `MotherDuckSDKProvider`, which production Dives do not have.
  - React and React DOM are 18.3.1, lucide-react 0.468.0, recharts 3.7.0, and d3 7.9.0, the versions production Dives load. Before, Dependabot had moved the preview to React 19 and lucide-react 1.x, and d3 was missing.
  - Tailwind CSS is pinned to 3.4.17.
- **Symptom:** `make preview-smoke NAME` or `make preview NAME` fails with `"useConnection" is not exported by "src/md-sdk.tsx"`, or with a missing lucide-react icon. Those Dives already failed when MotherDuck rendered them.
- **Find:** `grep -rnE "useConnection|useConnectionStatus|MotherDuckSDKProvider" dives projects blueprints`, then `make preview-smoke NAME` for each Dive.
- **Fix:** read data with `useSQLQuery`, and replace icons added after lucide-react 0.468.0 with ones that exist in it. Keep `.dive-preview/package.json` at the pinned versions.
- **Implemented in:** `.dive-preview/src/md-sdk.tsx`, `.dive-preview/package.json`, and `md_blueprints.init.run_sync_preview`.

### preview-attaches-required-databases-only

- **Changed in:** v0.9.0
- **What changed:** when a Dive exports `REQUIRED_DATABASES`, the local preview attaches only those databases, read-only, as MotherDuck does. Before, it attached your whole workspace and the required databases read-write.
- **Symptom:** `make preview NAME` shows `Catalog "<name>" does not exist` for a database the Dive queries but does not declare, or a write error on a required database. Those Dives already failed when MotherDuck rendered them. In return, the owner of a share's source database can now preview a Dive that requires the share under the same name.
- **Find:** compare the databases each Dive queries with its `REQUIRED_DATABASES` export and the `requiredResources` in its `blueprint.yml`.
- **Fix:** declare every database the Dive reads in `requiredResources` and `REQUIRED_DATABASES`, and keep Dive queries read-only. Run `make sync-preview` after `make upgrade` to get the new preview files.
- **Implemented in:** `.dive-preview/src/md-sdk-runtime.tsx` (`MotherDuckSDKProvider` and `attachRequiredDatabases`).

### share-plan-reports-changes

- **Changed in:** v0.9.0
- **What changed:** for a share whose `includePattern` or `grants` Blueprints manages, `plan` compares the live state. A share that already matches is `present` instead of `update`. The notes list the changes, such as `include pattern changes from unfiltered to [reporting.*]`, `will grant: role analysts`, and `will revoke: user old@example.com`, instead of `filter and/or grants will be reconciled`. Deploy skips `ALTER SHARE ... SET INCLUDE_PATTERN` when the live pattern already matches.
- **Symptom:** no error. Automation that parses `plan --json` and expects `update` for every managed share, or matches the old note text, sees `present` or the new notes.
- **Find:** search your scripts for `filter and/or grants will be reconciled` or for checks on share `action`.
- **Fix:** treat `present` as "nothing to change" and read the notes for the planned changes.
- **Implemented in:** `md_blueprints.deploy.Deployer._managed_share_plan` and `Deployer._reconcile_share`.

## v0.8.0

Generated repositories pick up these changes with `make upgrade VERSION=0.8.0`. Workflows on the floating `@v0` tag pick them up automatically. Release notes: [v0.8.0](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.8.0).

### flight-config-json-values

- **Changed in:** v0.8.0
- **What changed:** Flight `config` values are sent as JSON-style strings. Before, they were Python reprs.
  - `true` / `false` were sent as `True` / `False`. They are now `true` / `false`.
  - An empty value was sent as `None`. It is now an empty string.
  - Objects and lists were sent as Python reprs such as `{'a': 1}`. They are now JSON such as `{"a": 1}`.
  - Strings and numbers are unchanged.
- **Symptom:** no error. Flight code that compares a value with `"True"`, `"False"`, or `"None"`, or that parses a Python repr, behaves differently after the next deploy.
- **Find:** look for `config:` values in `blueprint.yml` that are booleans, empty, objects, or lists. Then search Flight code: `grep -rnE "\"(True|False|None)\"|ast.literal_eval" flights projects blueprints`.
- **Fix:** compare with `"true"` and `"false"`, treat `""` as unset, and parse objects and lists with `json.loads`.
- **Implemented in:** `md_blueprints.project.config_value`.

### unknown-target-override

- **Changed in:** v0.8.0
- **What changed:** a `targets.<name>` override must name a target declared in `motherduck.yml`, or one of `preview`, `staging`, and `prod`. Before, any other name was silently ignored, including an adopted `id` inside it.
- **Symptom:** `make validate` fails with `<file>: resources.<group>.<key>.targets names unknown target(s) <name>; motherduck.yml declares: <targets>.`
- **Find:** `make validate`.
- **Fix:** rename the override to the declared target, for example `production` to `prod`. If it held an `id`, check that the id is the resource you meant to bind, because v0.7.8 and earlier never used it.
- **Implemented in:** `md_blueprints.project.Project._check_override_targets`.

### duplicate-yaml-keys

- **Changed in:** v0.8.0
- **What changed:** `motherduck.yml` and `blueprint.yml` must not repeat a key in the same mapping. Before, YAML kept the last value and dropped the others.
- **Symptom:** `make validate` fails with `Invalid YAML in <file>: duplicate key '<key>' in "<file>", line <n>, column <m>.`
- **Find:** `make validate`.
- **Fix:** merge the duplicate blocks into one. Check which values were active before: only the last block applied.
- **Implemented in:** `md_blueprints.schema._UniqueKeyLoader`.

### variable-cycle

- **Changed in:** v0.8.0
- **What changed:** variables that reference each other in a cycle, or nest too deeply to resolve, fail validation. Before, the unresolved `${var.name}` text was deployed as part of resource names.
- **Symptom:** `make validate` fails with `<file>: variables for target '<target>': variables reference each other in a cycle: <names>.` Releases before v0.10.1 print `in a cycle or nest too deeply` instead.
- **Find:** `make validate`.
- **Fix:** give one of the variables a literal value. To keep a literal `${...}` in a value, escape it as `\${...}`.
- **Implemented in:** `md_blueprints.project.Project._render_variables`.

### dive-required-databases-static

- **Changed in:** v0.8.0
- **What changed:** a multi-line `export const REQUIRED_DATABASES = ...` in a Dive must be a static array, so deploy can remove it before upload. Before, a non-static multi-line export was half removed and the Dive was deployed with broken source. Single-line exports, type annotations, `as const`, and trailing comments work as before.
- **Symptom:** `plan` and `deploy` fail before any write with `Dive <package>.<key>: REQUIRED_DATABASES must be a static array.`
- **Find:** `make preview-smoke NAME=<package>` builds the Dive, and `plan` reports every affected Dive.
- **Fix:** write the array literally, for example `[{ type: "share", path: "md:_share/...", alias: "orders" }]`. Declare the deployed mounts in `blueprint.yml` under `requiredResources`, which deploy uses instead of the export.
- **Implemented in:** `md_blueprints.deploy.strip_required_databases_export` and `Deployer._preflight_dive_sources`.

### endorse-requires-admin

- **Changed in:** v0.8.0
- **What changed:** `plan` and `deploy` check for the `admin` role before any write when a Dive moves to `status: endorsed`. Before, a non-admin deploy applied Flight and Dive changes and then failed at the status change.
- **Symptom:** `RBAC preflight failed: target requires the admin role (<package> endorses Dive <title>); the deployment identity has: <roles>.`
- **Find:** `grep -rn "status: endorsed" --include=blueprint.yml .`
- **Fix:** deploy with a service account that has the `admin` role, or keep the Dive at `status: ready` and endorse it in MotherDuck.
- **Implemented in:** `md_blueprints.deploy.Deployer._preflight_endorsements`.

### guide-override-references-checked

- **Changed in:** v0.8.0
- **What changed:** Guide `references` inside a `targets.<target>` override are checked and join the dependency graph, like base references. Before, they were not checked, and the referencing package could deploy before the Guide it reads.
- **Symptom:** `make validate` fails with `guide <package>.<key> reference <n> uses missing blueprint '<name>'` or `uses missing <package>.<type>.<resource>`. A dependency cycle that only appears when overrides are combined fails with `Blueprint dependency cycle`.
- **Find:** `make validate`.
- **Fix:** correct the reference, or declare the referenced resource. To break a cycle, keep the references for one direction in the base resource.
- **Implemented in:** `md_blueprints.project.Project._validate_contracts`.

### preview-cleanup-fixed-names

- **Changed in:** v0.8.0
- **What changed:** preview cleanup refuses a share, database, Flight, Dive, or Guide whose name does not change with the branch, even when it happens to contain the branch name. Before, closing branch `dev` dropped a shared preview database named `events_dev`.
- **Symptom:** cleanup fails with `Plan contains errors: ... refusing to delete preview <type> because its name does not change with the branch, so other previews share it: <name>.` A cleanup with an error removes nothing for that branch.
- **Find:** `.venv/bin/md-blueprints cleanup --target preview --branch <branch> --dry-run`.
- **Fix:** include `${target.branch_slug}` in preview names, for example with the starter's `${var.preview_suffix}`. Set `cleanup: false` on resources that previews share on purpose.
- **Implemented in:** `md_blueprints.deploy.Deployer.cleanup_plan` and `Deployer._preview_scope_error`.

### preview-slug-non-ascii

- **Changed in:** v0.8.0
- **What changed:** a branch name without ASCII letters or digits, such as `修正`, gets the preview slug `preview_<hash>`. Before, all such branches shared the slug `preview`. Cleanup no longer removes resources named with the old `preview` slug, because they cannot be traced to one branch.
- **Symptom:** previews for those branches get new names. Old previews named with `preview` stay after cleanup.
- **Find:** list preview shares and databases whose names end with `_preview` and no branch slug.
- **Fix:** delete the old preview resources by hand once no open pull request uses them.
- **Implemented in:** `md_blueprints.project.branch_slug` and `Deployer.cleanup_plan`.

### preview-deploy-concurrency

- **Changed in:** v0.8.0
- **What changed:** in the reusable deploy workflow, preview deploys no longer cancel a running deploy or cleanup for the same branch (`cancel-in-progress: false`). A deploy for a pull request that is already closed skips its job.
- **Symptom:** rapid pushes to a pull request wait for the running preview deploy instead of cancelling it. GitHub keeps one pending job per group, so a deploy can still replace a pending cleanup, and that preview then needs a manual cleanup.
- **Find:** look for skipped **Deploy Preview Blueprints** jobs on closed pull requests.
- **Fix:** none needed. To clean up a preview by hand, run `.venv/bin/md-blueprints cleanup --target preview --branch <branch>` with the preview token.
- **Implemented in:** the `compute_changes` and `deploy-preview` jobs of `.github/workflows/reusable_deploy_blueprints.yaml` in motherduckdb/motherduck-blueprints.

### preview-comment-share-url

- **Changed in:** v0.8.0
- **What changed:** the preview pull request comment shows share URLs as code in a `URL` column. Before, it rendered `[Open Share](md:_share/...)`, which GitHub showed as plain text with no URL. Names that contain `|` are escaped.
- **Symptom:** tools that parse the comment for `Open Share` links find none.
- **Find:** search automation for `Open Share`.
- **Fix:** read the share URL from the code span in the `URL` column.
- **Implemented in:** `md_blueprints.deploy.Deployer._deploy_blueprint`.

### gitignore-rooted

- **Changed in:** v0.8.0 (template `.gitignore`)
- **What changed:** the generated `.gitignore` ignores `build/`, `dist/`, and `notes/` only at the repository root. Before, it ignored directories with those names at any depth, including packages.
- **Symptom:** after you copy the new `.gitignore`, `git status` shows directories named `build`, `dist`, or `notes` inside packages.
- **Find:** `git status --short`.
- **Fix:** commit packages that were silently ignored. Add specific patterns for build output you do not want tracked.
- **Implemented in:** the template `.gitignore`.

## v0.7.8

Release notes: [v0.7.8](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.8).

### caller-token-secret

- **Changed in:** v0.7.8
- **What changed:** the deploy and cleanup workflows must pass `MOTHERDUCK_TOKEN` to the reusable workflows by name. GitHub gives a reusable workflow an empty environment secret unless the caller passes it. `secrets: inherit` passes nothing outside the motherduckdb organization.
- **Symptom:** previews, deploys, and cleanup fail with `MOTHERDUCK_TOKEN is required`, although the environment secret exists. `make doctor` warns about callers that pass no token or use `secrets: inherit`.
- **Find:** `make doctor`.
- **Fix:** run `make upgrade`, or add this to the calling job:

  ```yaml
  secrets:
    MOTHERDUCK_TOKEN: ${{ secrets.MOTHERDUCK_TOKEN }}
  ```

- **Implemented in:** `md_blueprints.upgrade.add_token_secrets`, `md_blueprints.maintenance.workflows_missing_token_secret`, and the `workflow_call` secrets of the reusable deploy and cleanup workflows.
