# Agent Guide

This repository contains MotherDuck Blueprints for Dives, Flights, shares, and Guides.

## Token Handling

Never invent, print, or commit MotherDuck tokens. Local Dives preview uses `.dive-preview/.env`, which is ignored by Git. CI reads `MOTHERDUCK_TOKEN` from the GitHub Environment declared by the selected target; repository-level deployment secrets are deprecated. Shared repositories should use a MotherDuck service account token so deployments are not tied to a personal account.

## Project Layout

Customer workflows are short callers for `.github/workflows/reusable_*.yaml` in this repository. Keep reusable action pins aligned with the package version. Test both caller contracts and provider behavior when changing deployment orchestration.

Generated customer repositories receive their own operating guide from `src/md_blueprints/template_repo/AGENTS.md`. Keep it aligned with the deploy engine. Internal scaffold templates are packaged for tooling but not emitted by `init`. Optional roots are created on demand. Existing account resources follow `docs/adopt-existing-resources.md`; exporting is not automatic adoption, and CLI metadata IDs do not bind Flight/Dive manifests.

Wikipedia is the only active starter. Optional examples live under `examples/` and are not discovered until copied into an active package root. Root examples are authoritative. Package assembly uses `src/md_blueprints/asset-map.json`.

`motherduck.yml` is the canonical repository manifest. It discovers packages below `flights/`, `dives/`, `guides/`, `roles/`, `projects/`, and the compatibility `blueprints/` root, defines shared variables, and declares the required `preview` and `prod` targets plus optional `staging`.

Each deployable package has a `blueprint.yml`, source files, and a package README. Use typed roots when ownership follows the resource type:

- `flights/**/<name>/` for Flight producers and their shares/outputs.
- `dives/**/<name>/` for Dives and their inputs.
- `guides/**/<name>/` for version-controlled Guides.
- `roles/**/<name>/` for production RBAC roles and memberships.
- `projects/**/<name>/` when any resource combination truly ships, previews, and rolls back together.

Nested organizational directories are allowed, but the package's immediate parent directory must match its lowercase blueprint slug. Existing `blueprints/<name>/` packages remain supported and are not required to migrate.

Use top-level `inputs` and `outputs` to connect independently deployed packages. Outputs name package-local shares; inputs reference `blueprint.output` contracts in the same repository. Use literal share URLs for external repositories.

Use `make new-flight`, `make new-dive`, `make new-guide`, `make new-role`, or `make new-project` with a positional name or `NAME=`. `make new-blueprint` is a deprecated alias for `make new-project`. Role scaffolds default to `deploy: false`.

Customers often manage accounts, tokens, roles, and shares with the MotherDuck Terraform provider. Keep `docs/use-with-terraform.md` accurate when changing resource ownership, grant modes, name-based matching, or cleanup behavior.

For agent-authored Guides, follow `docs/guides-as-code.md`. `make guides` gathers read-only context, optionally with `DBT=/path/to/dbt-project`. Read the discovered SQL, Flight, Dive, dbt YAML, and existing Markdown sources before writing useful Guides. `init-guides` and `update-guides` also print task briefs. The CLI does not write Guides or manage generated sections. Preserve existing knowledge and resource identities, keep new Guides private and disabled, and use native CLI enrichment only when useful and available.

Customer CI uses the reusable `prepare_guide_context` workflow or the action's `guides` command with an optional `dbt` input. Guide context is returned through `stdout-file`, not logs or the `stdout` output. An existing agent runner can consume the file; discovery does not run a model. Keep model credentials on trusted authoring jobs and validate drafts before the normal publication workflow.

When changing layout, commands, target behavior, or resource semantics, update the relevant public docs in the same PR. Check at least `README.md`, `docs/`, package READMEs, `.github/pull_request_template.md`, and this guide for drift.

## Package discovery and onboarding

Keep the tooling README and the generated customer README focused on their respective users. `md-blueprints list --json` exposes local manifest paths, declared resource keys and direct dependencies, including disabled resources. Keep values, credentials and live account discovery out of this output. Test the customer README from a fresh `init` with `make journey-smoke`. The two Makefiles preserve `list` as a positional package name. Smoke builds exclude Vite environment values. Only the local dev server needs a personal token.

## MotherDuck CLI

MotherDuck accepts DuckDB 1.4 and newer clients except 2.0.0. The `deploy` and `dev` extras allow 1.4 to 2.0.1 without 2.0.0. `FLIGHT_DUCKDB_VERSION` in `diagnostics.py` is the duckdb pin of `constraints/action.txt`, the starter Flight, and the scaffolds (2.0.1); a test keeps them equal, and `validate` warns about Flights that pin 2.0.0. Stock DuckDB 2.0.1 with the MotherDuck extension can fail to plan some correlated subqueries ("Failed to bind column reference"); Blueprints' own SQL uses only uncorrelated scalar subqueries, so keep it that way, and `report_error` adds a hint when a Flight hits it.

Use `make install-deploy` to install the MotherDuck CLI version tested by Blueprints. CI import uses its JSON query interface. Deployment, planning, verification, and cleanup use the Python runtime to avoid a process per query, and keep one connection per command. Keep native runtime installation in the action, not customer workflows. `make cli-smoke` checks the real binary's help and local scaffolds without credentials.

`make export` runs the read-only importer through the CLI and writes disabled packages for every visible Flight, Dive, and Guide. Individual native pulls do not include all adoption metadata. Preserve the importer's owner, schedule, pagination, and version checks. Local import alone may use `motherduck login`; CI and other live commands require the target token.

## Resources

`md-blueprints import` performs read-only discovery of Flights, Dives, and Guides and writes only with `--write`. Imported resources remain disabled, use stable-target IDs and owner guards, preserve existing schedules with `manageSchedule: false`, and raise the project's minimum CLI version. Bound IDs must never fall back to name-based creation. Maintain the import and adoption contracts in `docs/adopt-existing-resources.md`.

Declare resources in `blueprint.yml`:

- `resources.shares` names produced data products and their preview cleanup behavior. `plan` compares the live `include_pattern` and grantees, reports `present` when they match, and deploy skips an unchanged `SET INCLUDE_PATTERN`. Secure views on shares are not managed yet. Since release `v1.5.6-2026-10-707` the web app enables them for Business and Free Trial organizations, but SQL clients still need the experimental `md_experimental_secure_views_enabled` setting.
- `resources.flights.<key>.grants` reconciles `run` grants (`GRANT RUN ON FLIGHT`, read back with `md_list_flight_grantees`) for roles, users, and the organization, in additive or authoritative mode, before any deploy-time run. MotherDuck matches grantee names without regard to case, so the comparison does too. Any Dive viewer can run a Flight they own or hold `run` on. Dive source cannot reference a per-target Flight ID yet.
- `resources.flights.<key>.github` selects a native folder at a full commit SHA instead of local files. Check the active installation before writes. Keep schedules out of preview, verify the live origin and refuse unrelated name matches during deployment and cleanup. An inline update drops origin. Keep GitHub provenance in import reports without enabling sync. Since release `v2.0.1-2026-12-565`, a Flight can be linked to a branch or tag (`github_link` on the Flight summary), and MotherDuck refuses other changes to what the link syncs unless it is paused. `_check_github_link` turns an active link into a plan error for local and pinned sources, notes a paused one, and skips clients without the column. `verify` ignores links so that disabled bindings of linked Flights still pass. Blueprints never creates, pauses or removes a link. `docs/sync-flights-from-github.md` documents a linked production Flight next to Blueprints previews, shares and Dives; `tests/test_github_flights.py` runs its manifest and metadata, so keep them in step with the starter. `flight-usage` requires query history access and stays separate from deploy and verify.
- `resources.flights.<key>.chart` sends a Mermaid `chart.mmd` as Flight metadata (`MAP {'chart': ...}`). Omitted means the live chart is kept and an empty file clears it, matching `motherduck flight push`. The importer writes a non-empty live chart as `chart.mmd`.
- `resources.flights` deploys MotherDuck Flights from Python source and requirements files. `instanceType` (`F4`, `F16`, `F32`) needs DuckDB 1.5.6 or newer: the pinned CLI (since release `v2.0.1-2026-12-68`) runs 2.0.1, and the action's Python backend runs 2.0.1, or 1.5.6 when its `python-version` is 3.10; omitting it keeps the live size, or the plan default for a new Flight. `accessTokenName` is checked against `md_access_tokens()` at plan time: a missing or expired token is a plan error, one expiring within 14 days a warning, and an unreadable list skips the check.
- `resources.dives` deploys Dives and required resources.
- `resources.dives.<key>.grants` reconciles `read` grants (`GRANT READ ON DIVE`, read back with `md_list_dive_grantees`, since release `v1.5.6-2026-11-382`) with the same shape, modes, and plan checks as Flight grants; both go through the `_object_grant` helpers in `deploy.py`. Since release `v2.0.1-2026-12-412`, new Dives always start private to the deployment identity. Preserve the authoritative revoke path for existing Dives. `plan` notes a new Dive without `grants`. The starter, the `new dive` scaffold, and the examples declare `organization: true` with `organization: false` under `targets.preview`, matching their `ORGANIZATION` production and `RESTRICTED` preview shares.
- `resources.guides` validates Guide files and deploys them when `deploy: true`. Since MotherDuck release `v2.0.1-2026-12-238`, Builders can share Guides they own. Admins can manage sharing on any Guide. `access` controls only the organization grant. Optional `grants` reconciles user and role grants with `GRANT READ ON GUIDE` and `md_list_guide_grantees`. Keep the organization grant out of named revocations even in authoritative mode. Narrow access before saving content and widen it last. A version is appended only when content or references change, or when an explicit `externalId` differs. `GITHUB_SHA` only labels a version that is appended anyway.
- Role names are compared without regard to case everywhere (role membership, share grants, Flight grants), because MotherDuck stores them in lowercase. Keep new comparisons on `users_missing_from`.
- `resources.roles` reconciles production custom roles and memberships. Preview role deployment is always disabled. Role `members` and share `grants.users` are checked against `GET /v1/users` at plan time; keep that check non-blocking when the user list cannot be read. A role that does not exist yet must have a name MotherDuck accepts (a letter, then letters, digits, or underscores); existing roles are not checked. `make new-role` turns slug hyphens into underscores.
- `resources.context` is deprecated and validation-only; plan, validate, and `doctor` point to `resources.guides`.

The local Dive preview mirrors the production Dive runtime. `.dive-preview/src/md-sdk.tsx` re-exports only the production v1 API from `md-sdk-runtime.tsx`, and `package.json` pins React, d3, lucide-react, and recharts to the versions in mono's `ts/packages/dashboard-sandbox/vendor.config.json`. Update both when that runtime changes. `useSQLQuery` mirrors mono's `ts/packages/dashboard-sandbox/src/react-sql-query/` (since release `v1.5.6-2026-11-616`, a TanStack Query v5 hook): the same `@tanstack/query-core` version, pinned exactly and held in both `dependabot.yml` files (`vite.config.ts` rejects Dive imports of it), the same client defaults, `keepPreviousData` by default, and `isLoading` kept for older Dives. Preview `useDiveState` keeps the state bag in the `diveState` search parameter and writes bigints as `{ "$bigint": "<digits>" }`, reading them back as bigints, with the same replacer and reviver rules as mono's `ts/packages/url/src/diveStateHash.ts` (since release `v1.5.6-2026-11-503`). Customer repositories refresh these files with `md-blueprints sync-preview --write`; `doctor` reports drift.

For Dives, the deploy engine replaces `export const REQUIRED_DATABASES = ...` (single- or multi-line, parsed as a static JSON5 array) with one built from the rendered `requiredResources` in `blueprint.yml`, and passes the same mounts as `required_resources`.

## Targets

Preview deployments are branch-scoped. Preview share/database names that may be cleaned up must include `${target.branch_slug}`. Without staging, `main` deploys production. With `targets.staging`, previews and `main` use the staging service account and a published release deploys production. Staging shares must differ from production shares; their database names may match.

Preview Flight schedules are disabled by target policy. Use `runOnDeploy: true` when a preview or production deploy should start an immediate run. Use `waitForRun: success` when dependent Dives should wait for the Flight run to succeed before resolving shares.

Preview selection adds the downstream consumers of changed packages, then the upstream producers those packages read. Other consumers of those producers stay out of the preview. Production selection expands downstream only, so changing a consumer does not rerun an unchanged producer.

Stable deploy jobs use `queue: max`, so every queued push deploys; previews keep the default single pending run so the newest push wins. Jobs that hold the token follow the `timeout-minutes` input. A failed stable deploy ends with a step that explains how to recover, because the next push only deploys its own changes. Removing a package never deletes live resources; `changed` warns and `docs/repository-reference.md#retire-a-package` holds the steps.

The preview PR comment comes from `deploy --target preview` stdout. The comment step also runs after a failed plan or deploy and says so. It lists the selected and graph-added packages, then preview links, with the verification table folded. The plan goes to the run summary.

## Commands

Use these commands before opening PRs:

```bash
make validate
make mock-test
make example-smoke
make journey-smoke
```

When a blueprint includes a Dive, also run:

```bash
make preview-smoke <blueprint-name>
```

Use these for local iteration:

```bash
make setup
make preview <blueprint-name>
make preview-smoke <blueprint-name>
make render-preview <blueprint-name>
```

CI installs the local `md-blueprints` package and calls the package command for change detection, validation, preview/staging/prod deployment, and preview cleanup. `tools/md_blueprints` is a deprecated compatibility wrapper; it prefers `.venv/bin/md-blueprints` and prints a notice.

The GitHub Action defaults to validation. Prefer named `target`, `branch`, `blueprints`, and `root` inputs in workflows; reserve `args` for advanced flags. Keep customer READMEs focused on the first deployment and put detailed options in `docs/`.

Deployment always runs preflight before writes and verifies live identities, dependencies, Dive status, declared object and share grants, Guide access and managed share filters afterward by default. `verify` is read-only and checks disabled imported bindings too. Keep tests proving that invalid IDs/owners block all writes and that postcheck failures fail CD. Postcheck opt-out must never bypass preflight.

## Breaking changes

Every backward-incompatible change gets an entry in `docs/breaking-changes.md` in the same pull request. That includes newly rejected manifests, changed deployed values or names, changed cleanup or workflow behavior, and changed output that automation may parse. Use the existing fields and a stable kebab-case heading under its release. An error the change introduces ends with `breaking_change("<entry>")` from `md_blueprints.schema`, so users and agents can go from the message to the entry. `tests/test_docs.py` checks that every referenced entry exists. The release notes' Compatibility items link to the entries.

## Changelog

Update `CHANGELOG.md` in every pull request, including docs-only changes. Keep entries under `Unreleased` until the change is released or merged into a reusable template.

After a release, the first pull request must bump the package version and every action pin. CI rejects versions that already have a tag or release. Release steps and the repository's GitHub settings are in `MAINTAINING.md`. Claude Code cloud sessions cannot push tags: run the **Cut Release** workflow instead of creating the tag another way. Never approve its `release-approval` deployment. A maintainer does that in GitHub.

## Source ownership

Root docs, examples, schemas, and preview files are assembled into distributions using `src/md_blueprints/asset-map.json` and `src/build_support.py`. Add new shared assets to the map. `MAINTAINING.md` holds release engineering and the maintenance map; it is deliberately not in the map, and shipped docs must not link to it or to `src/`, `tests/`, or `scripts/` (`tests/test_docs.py` checks this and that documented action pins match the package version). Customer-only overrides and scaffolds live in `src/md_blueprints/template_repo/`. Do not restore mirrored copies.

Edit job logic in `.github/workflows/reusable_*.yaml`, then run `make sync-workflows`. Repository event headers stay local. Generated repository jobs use the checkout action while customer jobs use the release pin. CI checks generated jobs for drift.
