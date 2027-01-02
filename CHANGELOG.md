# Changelog

All notable changes to this repository are documented here.

Update this file in every pull request. Add entries under `Unreleased` until the change is released or merged into a reusable template.

## Unreleased

- Redeploying an unchanged Dive no longer adds an identical version to its history. Deploy compares the live source, mounts, title and description, and writes only what differs. Grants and status are still applied. If the live Dive cannot be read, it is updated as before. Flights are still updated on every deployment, so that scheduled runs pick up changed secrets.
- **Breaking:** Validation rejects [Dive, requirements and chart files that are not UTF-8](docs/breaking-changes.md#source-files-utf8) and names the file. Before, they passed validation and failed later.
- The package and action pins are updated to 0.16.0.

## v0.15.0 - 2026-12-24

Keep `schemaVersion: 1`. Follow the [upgrade checklist](docs/tooling-and-schema-versioning.md#upgrade-to-0150). Run `make validate` before merging, because it is stricter in this release.

- The local Dive preview uses `@motherduck/wasm-client` 2.0.1-r.1, which embeds DuckDB 2.0.1 as MotherDuck does, instead of 1.5.6-r.1. The preview no longer sets the client's `skipWelcomePack` option, which the new version ignores. Existing projects can [refresh the local preview](docs/tooling-and-schema-versioning.md#refresh-the-local-preview) to pick it up. Deployed Dives are not affected.
- Deployment continues when MotherDuck reports that a Flight being created already exists, which happens when a slow create request is retried after it succeeded. Blueprints finds the Flight that the deployment identity owns, updates it and carries on. Before, the deployment failed and passed on a second run.
- **Breaking:** [A Flight without an `id` matches only Flights that the deployment identity owns](docs/breaking-changes.md#flight-owned-by-someone-else). An admin identity could match a colleague's Flight with the same name. If only someone else's Flight has the name, `plan` and `deploy` stop before any write.
- **Breaking:** Validation rejects [schedules that MotherDuck refuses or that never run](docs/breaking-changes.md#schedule-cron-never-runs), such as `30-10 * * * *` and `0 0 31 2 *`, instead of failing during the deployment. An empty step such as `*/` is rejected too, and an unusual digit such as `²` no longer crashes the command.
- **Breaking:** Validation rejects [a name shared by a resource with an `id` and one without](docs/breaking-changes.md#name-shared-with-bound-resource), because both would update the same live resource.
- An `id` or Guide reference `uuid` written in uppercase or without hyphens now matches the live resource. Before, `plan` reported that it did not exist.
- YAML dates inside nested variables and Flight config render as text instead of stopping with a Python error.
- The starter Flight writes each load in 1 statement, so a failed run cannot remove rows without replacing them, and it loads an article listed twice only once. The starter and `ncs-field-recovery` Flights retry dropped connections and read timeouts, and stop on invalid JSON config instead of falling back to the production defaults. Existing projects keep their own copies.
- In `pageviews-weekly-trends`, the previous week and the 4-week average follow the calendar, so a skipped week is never presented as the previous one, and a missing change is no longer shown in green.
- `data-freshness-monitor` rejects limits that are not numbers, including `NaN`, which made a check always pass. The `ncs-field-recovery` Dive shows a dash instead of 0.0% when the produced share is unknown.
- The action installs PyYAML 6.0.4 and packaging 26.4. The local Dive preview builds with Vite 8.4.5 and `@vitejs/plugin-react` 6.3.1.
- Maintainers can create a release tag from GitHub with the **Cut Release** workflow, which checks the commit and waits for approval. Use it from sessions that cannot push tags, such as Claude Code cloud sessions.
- The package and action pins are updated to 0.15.0.

## v0.14.0 - 2026-12-24

Sync with MotherDuck release `v2.0.1-2026-12-565`. Keep `schemaVersion: 1`. Follow the [upgrade checklist](docs/tooling-and-schema-versioning.md#upgrade-to-0140) and run `make install-deploy` for MotherDuck CLI `v2.0.1-2026-12-537`.

- **Breaking:** [`plan` and `deploy` stop before any write](docs/breaking-changes.md#flight-github-link) when an enabled Flight has an active MotherDuck GitHub link. MotherDuck now updates a linked Flight on every push and refuses other changes to what the link syncs, so the deployment would otherwise fail after earlier resources had changed. A paused link adds a plan note. `verify` does not fail on a link alone.
- Exports of a linked Flight record the folder, branch or tag, options and state under `githubLink` in the report and `import.json`, with a warning.
- The docs explain [when to use a link and when to use Blueprints](docs/blueprint-yml-reference.md#flights-linked-to-github), and the [CLI command map](docs/motherduck-cli.md#command-map) covers the new `motherduck github` commands.
- New guide: [Sync Flights from GitHub and deploy the rest with Blueprints](docs/sync-flights-from-github.md). It covers setup, previews, everyday changes, staging, and moving a Flight back to Blueprints.
- The package and action pins are updated to 0.14.0.
- The local Dive preview lockfile moves `es-toolkit` to 1.54.0 for [GHSA-mc5p-3gj7-h877](https://github.com/advisories/GHSA-mc5p-3gj7-h877). Existing projects can [refresh the local preview](docs/tooling-and-schema-versioning.md#refresh-the-local-preview) to pick it up.

## v0.13.0 - 2026-12-17

Keep `schemaVersion: 1`. Follow the [upgrade checklist](docs/tooling-and-schema-versioning.md#upgrade-to-0130) and run `make install-deploy` for MotherDuck CLI `v2.0.1-2026-12-350`. Local Flight deployment remains the default.

- Deploy a [native GitHub Flight folder](docs/blueprint-yml-reference.md#github-flight-sources) at a pinned commit. Plan checks installation access, deployment checks the returned origin before grants or a run, and verification checks the current version. Config and schedule imports are optional. Preview schedules stay disabled.
- Use [`flight-usage`](docs/repository-reference.md#flight-usage) for a separate, read-only report of recorded runs and Flight hours. Deployment does not need query history permission.
- [Plan and export output](docs/breaking-changes.md#flight-and-dive-reporting) reflects private new Dives in every organization and optional Flight origin metadata. Imported Flights stay disabled.
- **Breaking:** [Managed filter verification](docs/breaking-changes.md#missing-share-filter-row) distinguishes a missing share row from a confirmed filter reset.
- The CLI installer recognizes equivalent paths to the installed binary, including a redundant directory separator.
- The grouped help accepts Python 3.15's optional formatter. Workflow tests check the preview comment step's type under mypy 2.5.

## v0.12.0 - 2026-12-11

Existing projects can keep `schemaVersion: 1`. Review the [upgrade checklist](docs/tooling-and-schema-versioning.md#upgrade-to-0120) and [compatibility changes](docs/breaking-changes.md#v0120) before running `make upgrade VERSION=0.12.0`. Updating the default deploy caller selects every package for preview and merge. The [release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.12.0) include steps for refreshing preview support and local documentation.

### Getting started

- The project and template READMEs now walk through the first local checks, preview permissions and production rollout. [Upgrading to 0.12.0](docs/tooling-and-schema-versioning.md#upgrade-to-0120) explains what changes automatically, what to review and how to refresh local project files. Each optional example has its own setup and checks.
- Use `make list` in a new project or `.venv/bin/md-blueprints list --json` in an upgraded one to see manifest paths, resource keys and direct dependencies offline. The inventory includes disabled resources.
- **Breaking:** [Smoke builds exclude preview credentials](docs/breaking-changes.md#preview-build-without-credentials). Refresh the preview support files after upgrading. Use `make preview` to view live data.

### Access and verification

- **Breaking:** [Verification checks managed access](docs/breaking-changes.md#verify-managed-access). `verify` and the deploy postcheck now fail when declared Flight, Dive, Guide or share grants, Guide organization access, or a managed share filter differ from live state or cannot be checked. Failed postchecks no longer say that nothing changed.
- `validate` and `doctor` warn when the readers declared for a Dive lack matching grants on a restricted share in the repository. The warning identifies the target and mount and never changes access.
- Blueprints 0.12.0 pins MotherDuck CLI `v2.0.1-2026-12-238`. Run `make install-deploy` after upgrading. Builders can now share the Guides they own. Custom role administration and Dive endorsements still require admin.
- Guides support optional `grants.roles` and `grants.users` for named readers. Plan lists changes, deploy revokes before updating content and grants afterwards, and verification checks the result. Omitting `grants` preserves named readers. The existing `access` field controls only the organization grant. See [Guide sharing](docs/blueprint-yml-reference.md#guides).

### Performance and maintenance

- Commands reuse rendered targets within a single validation pass. A named render resolves its upstream inputs without rebuilding unrelated packages. Plans look up each share URL once, and deployment and verification still read fresh values. When available, PyYAML's LibYAML parser speeds up manifest loading with the same safe constructor and duplicate-key checks.
- Mock, scaffold and package smoke tests use isolated source copies. They leave local build outputs and Python caches in place and skip preview credentials, installed dependencies and generated files.
- The development extra uses a patched `filelock` for `pip-audit`. [Running the auditor now requires Python 3.11 or newer](docs/breaking-changes.md#development-audit-python-version). The CLI, deployment runtime and tests continue to support Python 3.10.
- Maintainers can run the release workflow on `main` to check the build and template publishing permissions before tagging. Only a tag can publish a release.

## v0.11.4 - 2026-12-10

Patch release that makes a deployed Dive mount the shares its target declares. It includes the v0.11.3 changes. Existing repositories pin exact versions and require `make upgrade VERSION=0.11.4`, followed by `make install-deploy`. Merging the upgrade redeploys every package, so existing Dives pick up the fix. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v0114) and the [v0.11.4 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.11.4).

- A deployed Dive binds its mounts when it is opened. Deploy removed `REQUIRED_DATABASES` from the source and passed the mounts only as the version's `required_resources`, which the Dive viewer does not read yet, so a Dive ran against the viewer's own databases: a mount whose alias differs from a database the viewer already has attached failed with `schema "<alias>.main" does not exist`, and a preview could read production data under the same alias. Deploy now writes `REQUIRED_DATABASES` into the deployed source from the target's rendered mounts. A Dive with no mounts is deployed as before. Redeploy existing Dives to pick up the fix.
- **Breaking:** a deployed Dive with `requiredResources` attaches only those mounts, not the databases of the person opening it. `plan` and `deploy` stop before any write when the source's `REQUIRED_DATABASES` mounts an alias that `requiredResources` does not declare, or when the source binds or exports the name in a form deploy cannot replace: `export let`, a bundler's `var REQUIRED_DATABASES` with `export { REQUIRED_DATABASES }`, an import of the name, or a minified `export { e as REQUIRED_DATABASES }`. A variable inside a function, a longer name such as `REQUIRED_DATABASES$1`, and text in comments or strings are accepted. See `docs/breaking-changes.md#dive-source-mounts-from-manifest`.
- Removing `export const REQUIRED_DATABASES` from a Dive keeps a statement that follows it on the same line, and removes an indented multi-line export whole. Before, the rest of the line was deleted with a single-line export, and an indented multi-line export left its array body in the deployed source.
- The package and action pins are updated to 0.11.4.

## v0.11.3 - 2026-12-04

Patch release that adds DuckDB 2.0.1 support, installs MotherDuck CLI `v2.0.1-2026-12-84`, and keeps Guide access safe during deploys. Existing repositories pin exact versions and require `make upgrade VERSION=0.11.3`, followed by `make install-deploy`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v0113) and the [v0.11.3 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.11.3).

- Blueprints installs MotherDuck CLI `v2.0.1-2026-12-84`, the current published CLI release, which embeds DuckDB 2.0.1. MotherDuck supports DuckDB 2.0.1 since release `v2.0.1-2026-12-68`. CLI commands and flags are unchanged except for Guides: a new Guide is private, `guide push` changes sharing only when you pass `--access`, `guide init` no longer takes `--access`, and `guide.metadata.json` no longer records access. Blueprints deploys Guides through SQL, so `access` in `blueprint.yml` keeps deciding who can read a deployed Guide. Run `make install-deploy` after upgrading. Refer to [cli-guide-access-flag](docs/breaking-changes.md#cli-guide-access-flag).
- Blueprints supports DuckDB 2.0.1. The `deploy` extra accepts it and excludes 2.0.0, which MotherDuck refuses. The action's Python backend installs DuckDB 2.0.1, or 1.5.6 when its `python-version` input is 3.10, because DuckDB 2.0.1 needs Python 3.11. Existing repositories keep their Flights' pins; MotherDuck still supports 1.5.6.
- The starter Flight, the `make new-flight` and `make new-project` scaffolds, and the examples list `duckdb==2.0.1` in `requirements.txt`, and `make validate` suggests that version for a Flight that imports `duckdb` without listing it.
- DuckDB 2.0.1 with the MotherDuck extension loaded can fail to plan some queries that combine correlated subqueries, with `Failed to bind column reference`. Blueprints' own SQL does not use them. When a Flight run fails with that error, Blueprints adds a hint to rewrite the subquery as a join or pin `duckdb==1.5.6`, and the [troubleshooting table](docs/setup-your-repository.md) describes it. Refer to [flights-default-duckdb-2-0-1](docs/breaking-changes.md#flights-default-duckdb-2-0-1).
- `make validate` and `doctor` warn about a Flight whose `requirements.txt` pins `duckdb` 2.0.0, because its runs cannot connect to MotherDuck. The [troubleshooting table](docs/setup-your-repository.md) describes the fix.
- `plan` notes when deploy would make a Guide private that is shared with the organization, for example one shared in the web app while the manifest keeps the default `access: user`. Since release `v2.0.1-2026-12-68`, MotherDuck lets a Guide's owner remove organization access without the admin role, so such a deploy succeeds for any owner. Sharing a Guide with the organization still needs an admin.
- Deploy makes a Guide private before it saves new content, and shares it with the organization only after everything else is saved, as `motherduck guide push` now does. A deploy that fails partway never shares content that the manifest keeps private.
- The [Guides reference](docs/blueprint-yml-reference.md#guides), the [MotherDuck CLI page](docs/motherduck-cli.md), and the agent instructions describe these changes.
- The package and action pins are updated to 0.11.3.

## v0.11.2 - 2026-11-26

Patch release that brings the local Dive preview's `useSQLQuery` in line with the production hook, which MotherDuck rebuilt on TanStack Query v5, installs MotherDuck CLI `v1.5.6-2026-11-616`, and requires DuckDB 1.4 or newer for the Python backend. Existing repositories pin exact versions and require `make upgrade VERSION=0.11.2`, followed by `make install-deploy` and `make sync-preview`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v0112) and the [v0.11.2 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.11.2).

- The local Dive preview's `useSQLQuery` matches the production hook, which MotherDuck rebuilt on TanStack Query v5 in release `v1.5.6-2026-11-616`. The preview uses the same `@tanstack/query-core` version, 5.101.4, with the same settings. Run `make sync-preview` after upgrading. Refer to [preview-usesqlquery-tanstack](docs/breaking-changes.md#preview-usesqlquery-tanstack).
  - The result adds `isPending`, which is true until a query has data, and `isFetching`, which is true while a query runs. `status` is `pending`, `error`, or `success`.
  - When the SQL changes, the previous rows stay on screen until the new rows arrive. Before, the preview cleared them.
  - `initialData` and `placeholderData` take raw rows, which `select` transforms. `refetch()` does nothing while the query is disabled.
  - `isLoading` remains for existing Dives. It is true while connecting and during every fetch.
- The starter Dive, the `make new-dive` and `make new-project` scaffolds, and the `ncs-field-recovery` and `pageviews-weekly-trends` examples show placeholders while `isPending` is true, as MotherDuck recommends. The `ncs-field-recovery` example dims a section while `isFetching` is true after a filter changes. Existing repositories keep their Dives.
- The [repository reference](docs/repository-reference.md#dives) describes how `useSQLQuery` reports loading, and the agent instructions for generated repositories say to use `isPending` and `isFetching` instead of `isLoading`.
- The [Dives reference](docs/blueprint-yml-reference.md#dives) recommends sharing a Dive's data and Flights as widely as the Dive and no wider, as MotherDuck's Dive guide now does. A Dive with `organization: true` needs shares with `ORGANIZATION` access, because a restricted share cannot be granted to the organization. The reference also describes the web app's Share Dive dialog, which can grant a Dive's viewers access to shares on Save. Share `grants` with `mode: authoritative` revoke such grants on the next deploy.
- When MotherDuck rejects a revoked or expired access token with "Invalid personal access token", Blueprints reports which secret to replace, as it does for other rejected tokens. Since release `v1.5.6-2026-11-616`, MotherDuck returns this error immediately instead of retrying.
- The `deploy` extra requires `duckdb` 1.4 or newer, because MotherDuck no longer accepts DuckDB 1.3 clients. The GitHub Action and the MotherDuck CLI backend are not affected. Refer to [deploy-extra-needs-duckdb-1-4](docs/breaking-changes.md#deploy-extra-needs-duckdb-1-4).
- Blueprints installs MotherDuck CLI `v1.5.6-2026-11-616`, the current published CLI release. Its commands and flags are unchanged. `dive --help` now states that sharing a Dive does not share the data it reads or the Flights it runs. Run `make install-deploy` after upgrading.
- Dependabot keeps `@tanstack/query-core` in `.dive-preview/` at the version that production Dives use, as it does for React, d3, lucide-react, and recharts.
- `make preview` and `make preview-smoke` fail with `Dives cannot import "@tanstack/query-core"` when Dive source imports that package. The preview installs it only for `useSQLQuery`, and production Dives cannot import it.
- The package and action pins are updated to 0.11.2.

## v0.11.1 - 2026-11-20

Patch release that brings the local Dive preview in line with production for BIGINT and HUGEINT values in `useDiveState`, installs MotherDuck CLI `v1.5.6-2026-11-503`, and updates dependencies. Existing repositories pin exact versions and require `make upgrade VERSION=0.11.1`, followed by `make install-deploy` and `make sync-preview`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [v0.11.1 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.11.1).

- The local Dive preview accepts BIGINT and HUGEINT values in `useDiveState`, as production Dives now do. DuckDB-Wasm returns those columns as JavaScript `bigint`. Before, the preview threw an error when a Dive stored one. Now it stores each value in the page URL and reads it back as a `bigint` after a reload. Run `make sync-preview` after upgrading to refresh `.dive-preview/`.
- Blueprints installs MotherDuck CLI `v1.5.6-2026-11-503`, the current published CLI release. Its commands, flags and help text are unchanged. Run `make install-deploy` after upgrading.
- The local Dive preview builds with Vite 8.3.8 and `@vitejs/plugin-react` 6.3.0. React, d3, lucide-react, and recharts are unchanged.
- `certifi` is updated to 2026.10.23, and the action's `pip` constraint to 26.3. The development dependencies `ruff` and `types-pyyaml` are updated.
- The package and action pins are updated to 0.11.1.

## v0.11.0 - 2026-11-19

Minor release that adapts Blueprints to MotherDuck making new Dives private to their owner, and installs MotherDuck CLI `v1.5.6-2026-11-451`. New Dives that Blueprints creates without `grants` are readable only by the deployment identity, and new starters and scaffolds share production Dives with the organization. Existing repositories pin exact versions and require `make upgrade VERSION=0.11.0`, followed by `make install-deploy`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [v0.11.0 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.11.0).

- MotherDuck now makes a new Dive readable only by its owner. A Dive that Blueprints creates is owned by the deployment identity, so nobody else can open it unless it declares `grants`. Before, MotherDuck gave most new Dives an organization `read` grant. Existing Dives keep their grants.
  - `plan` notes a new Dive without `grants` and suggests declaring them.
  - The starter Dive, the Dive in `make new-project` and `make new-dive` packages, and the `pageviews-weekly-trends` and `ncs-field-recovery` examples declare `grants: {organization: true}` with `organization: false` under `targets.preview`, which matches their `ORGANIZATION` production and `RESTRICTED` preview shares. Existing repositories keep their manifests.
  - The [Dives reference](docs/blueprint-yml-reference.md#dives), the repository reference, the setup guide, the Terraform guide, and the agent instructions describe the new default.
- Blueprints installs MotherDuck CLI `v1.5.6-2026-11-451`, the current published CLI release. Its commands and flags are unchanged. `dive --help` now shows how to share a Dive with SQL, and `dive push --help` states that pushing does not change who can open a Dive. Run `make install-deploy` after upgrading.
- The package and action pins are updated to 0.11.0.

## v0.10.6 - 2026-11-18

Patch release that fixes the MotherDuck CLI installation on macOS with Python from python.org and documents the Terraform provider's Dive and Flight grant resources. HTTPS requests made by Blueprints now check certificates against the `certifi` bundle or `SSL_CERT_FILE` instead of the system certificate store. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.6`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v0106) and the [v0.10.6 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.6).

- [Use with Terraform](docs/use-with-terraform.md) covers the `motherduck_dive_grant` and `motherduck_flight_grant` resources added in provider v0.4.1. Before, it said the provider had no grant resources for Dives or Flights. A new section says which tool should own Dive `read` and Flight `run` grants. Flight grants stay in Blueprints because only the Flight's owner can add them. Dive grants can be managed by either tool, but by only one per Dive. The section also covers the organization grant and embedding service accounts.
- `make install-deploy` no longer fails with `CERTIFICATE_VERIFY_FAILED` on macOS when Python came from python.org. Those builds have no certificate store until `Install Certificates.command` runs. Blueprints' HTTPS requests (the CLI installer download, the GitHub release check, and the MotherDuck users API) now check certificates against `certifi`, a new runtime dependency. `SSL_CERT_FILE` overrides the bundle when it names an existing file, for networks that inspect TLS. Certificate checks stay on. The [MotherDuck CLI page](docs/motherduck-cli.md#ci-and-compatibility) describes the override.
- The package and action pins are updated to 0.10.6.

## v0.10.5 - 2026-11-12

Patch release that adds `grants` for Dives, installs MotherDuck CLI `v1.5.6-2026-11-382`, and ships three optional examples. Existing manifests deploy as before. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.5`, followed by `make install-deploy`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [v0.10.5 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.5).

- Three new optional examples ship under `examples/`, chosen from the most common workloads: `pageviews-weekly-trends` (a SQL transformation Flight that reads another package through an input, with its share and Dive), `data-freshness-monitor` (an hourly Flight that records freshness and row-count checks, fails the run on a problem, and can post to a webhook from a Flight secret), and `pageviews-guide` (a Guide with catalog, Flight, and Dive references). None deploys until it is copied into a package root.
- A new [examples index](docs/examples/README.md) lists every example by what it is for, shows how they connect, and states the practices they share.
- The documentation gains diagrams: how a repository deploys to MotherDuck (README), which event deploys to which target with and without staging, how package selection follows the dependency graph, the adoption steps, the split of ownership with Terraform, and the layout of each example.
- The starter Flight and Dive READMEs describe what the packages deploy, how to change what is loaded, and the patterns to reuse.
- The adoption, Terraform, retirement, and NCS pages use `make plan` and `make verify`, and keep the full CLI command where JSON output is needed.
- Dives accept `grants`, which decide who can open a Dive: `roles`, `users`, and `organization: true` receive `read` through `GRANT READ ON DIVE`, in additive or authoritative mode, as Flight `grants` do for `run`. `plan` lists what deploy will grant and revoke and stops before any write on an unknown role or username. With `mode: authoritative` and without `organization: true`, deploy revokes the organization grant that MotherDuck gives a new Dive, which restricts the Dive to the declared grantees. A Dive without `grants` is unchanged. `doctor` includes authoritative Dive grants in its warning.
- Blueprints installs MotherDuck CLI `v1.5.6-2026-11-382`, the MotherDuck release of 2026-11-11. Its commands and flags are unchanged. The help for `dive list --all` and `flight list --all` now states what they list: Dives shared with the identity, and every Flight in the organization for an admin. Run `make install-deploy` after upgrading.
- The documentation covers Dive sharing: who can open a deployed Dive, how Dive, share, and Flight grants combine, and how `flight cancel` applies to other people's runs.
- The package and action pins are updated to 0.10.5.

## v0.10.4 - 2026-11-10

Patch release that improves command help, error messages, and scaffolded packages without changing deployment behavior. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.4`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [v0.10.4 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.4).

- `md-blueprints --help` groups the commands by task (create, check locally, read or change MotherDuck, maintain) and shows a typical workflow. `make help` in generated repositories groups its targets the same way.
- Generated repositories gain `make plan` and `make verify`, read-only checks against MotherDuck that accept `TARGET`, `BRANCH`, and `NAME`.
- `md-blueprints new` prints the files it wrote and the next steps for that kind of package. The `README.md` of a scaffolded Flight, Dive, Guide, or role package now describes its files, its preview behavior, and what to do next, instead of one generic line.
- Errors that named a problem without a remedy now say what to do: a preview target without `--branch`, an unknown target (with a pointer to the staging setup for `staging`), `dive-source` without a package (lists the packages that have a Dive), and `new` without a kind or name (shows examples).
- `validate --target <stable target> --branch <name>` warns that `--branch` is ignored, and `changed` without `--base` or `--all` notes on stderr that it lists every package. Standard output and exit codes are unchanged.
- `doctor` ends with a `result:` line that states whether anything needs attention.
- The package and action pins are updated to 0.10.4.

## v0.10.3 - 2026-11-09

Patch release that updates dependencies and the local Dive preview build plugin. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.3`, followed by `make sync-preview`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [v0.10.3 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.3).

- pytest is updated to 9.2.0, mypy to 2.4.1, types-PyYAML to 6.0.12.20261030, and pytz to 2026.6.
- The local Dive preview uses `@vitejs/plugin-react` 6.2.1. Run `make sync-preview` so that `doctor` does not report the preview files as out of date.
- The package and action pins are updated to 0.10.3.

## v0.10.2 - 2026-11-09

Patch release that also appends Guide versions only on change, queues every staging and production deploy, and adds timeouts to the reusable workflows. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.2`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v0102) and the [v0.10.2 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.2).

- Role names are compared without regard to case in role membership and share grants, as they already were in Flight grants. MotherDuck stores role names in lowercase. Previously, with `mode: authoritative`, a share grant or an included role declared with a capital letter was granted and then revoked on every deploy, a role declared with capitals was planned as new on every run, and a capitalised reference to an existing role was reported as missing.
- YAML `<<` merge keys load again. Previously, the duplicate-key check rejected them with "could not determine a constructor for the tag 'tag:yaml.org,2002:merge'". A key that overrides a merged key is not a duplicate.
- A manifest value written with Jinja-style braces, such as `{{ branch }}`, fails with an error that names the `${name}` template syntax. Previously, the command ended with a Python traceback.
- Deploy appends a Guide version only when the content or references change, or when an explicit `externalId` differs. Previously, each deploy from a newer commit appended a version with identical content. Refer to [guide-version-only-on-change](docs/breaking-changes.md#guide-version-only-on-change).
- Staging and production deploys queue every run instead of keeping only the newest pending one, so several merges in quick succession all deploy. Refer to [stable-deploys-queue](docs/breaking-changes.md#stable-deploys-queue).
- A failed staging or production deploy ends with an explanation that later pushes deploy only their own changes and that the job must be re-run.
- The preview comment on a pull request is updated after a failed plan or deploy and states the failure. Previously, it kept the report of the last successful preview.
- Jobs of the reusable workflows have timeouts, with a `timeout-minutes` input for the jobs that use the MotherDuck token, and statements sent through the native CLI stop after 900 seconds. Refer to [deploy-job-timeouts](docs/breaking-changes.md#deploy-job-timeouts).
- Only the `REQUIRED_DATABASES` export is removed from a deployed Dive. Previously, an export whose name starts with it, such as `REQUIRED_DATABASES_BY_ENV`, was removed too.
- `changed` warns when a package was removed from the repository, because its deployed resources are not deleted. The repository reference documents how to [retire a package](docs/repository-reference.md#retire-a-package).
- The release production job no longer keeps Git credentials in the checkout.
- The documentation gains an index by task and by error, including a section for agents. The field reference lists share, Flight, Guide, and role rules as tables and lists, and states that share `access` and `visibility` apply only when the share is created. The repository reference describes what each workflow event deploys. The generated `AGENTS.md` groups its constraints by topic.
- The package and action pins are updated to 0.10.2.

## v0.10.1 - 2026-11-05

Patch release that also rejects `schemaVersion: true` and `waitForRun: 0`. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.1`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v0101) and the [v0.10.1 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.1).

- `changed` selects the package a file was moved out of, not only the package it was moved into. Previously, Git rename detection listed only the new path, so the package that lost the file was not redeployed.
- `changed` selects packages below directories with non-ASCII names. Previously, Git quoted those paths and they matched no package.
- Deploying an unchanged Guide whose file uses CRLF line endings no longer appends a new Guide version on every deploy.
- Validation no longer treats a boolean as a number: `schemaVersion: true` and `waitForRun: 0` are rejected. Refer to [schema-booleans-are-not-numbers](docs/breaking-changes.md#schema-booleans-are-not-numbers).
- `import --write` writes `motherduck.yml` as UTF-8 regardless of the system locale, and keeps `${` in exported Flight config names literal instead of reading it as a template reference.
- The timeout error for `waitForRun: success` reports the time actually waited.
- A Flight or Guide source that is not UTF-8 fails validation with an error that names the file.
- Values substituted into templates, such as the branch name, rendered share names, producer outputs, and variable values, are no longer parsed as templates again. Previously, a valid Git branch name that contains `${`, such as `feature/${x}`, failed with an unterminated template reference error, or resolved as a reference when it reached a resource through a variable. A variable cycle error now reads `variables reference each other in a cycle`.
- A preview Guide may keep its production title when its topic includes the branch. Validation already accepted the branch in either the title or the topic, but the preview separation check rejected such a Guide for matching the production title.
- ruff is updated to 0.17.3.
- The package and action pins are updated to 0.10.1.

## v0.10.0 - 2026-11-04

Minor release that adds Flight `grants` and `chart` and pins MotherDuck CLI `v1.5.6-2026-11-37`. Existing repositories pin exact versions and require `make upgrade VERSION=0.10.0`, followed by `make install-deploy`, `make sync-preview`, and `duckdb==1.5.6` in the `requirements.txt` of each Flight that `make validate` reports. Refer to the [breaking changes](docs/breaking-changes.md#v0100) and the [v0.10.0 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.10.0).

- The starter Flight, the `make new-flight` and `make new-project` scaffolds, and the NCS example list `duckdb==1.5.6` in `requirements.txt`. Since the MotherDuck release of 2026-11-02, the Flight runtime installs only the packages in `requirements.txt`, so a Flight that imports `duckdb` without listing it fails with "No module named 'duckdb'". `make upgrade` does not modify existing packages: repositories created from earlier templates must add `duckdb==1.5.6` to the `requirements.txt` of each such Flight. `validate` and `doctor` now issue a warning for these Flights.
- Blueprints installs MotherDuck CLI `v1.5.6-2026-11-37`, the MotherDuck release of 2026-11-02. The CLI adds `flight get-run`, `flight explain`, and `--tail`, `--head`, and `--offset` for `flight logs`, which now prints the last 100 lines by default. Refer to [cli-flight-logs-last-100-lines](docs/breaking-changes.md#cli-flight-logs-last-100-lines).
- Flights accept `grants` with `roles`, `users`, `organization`, and `mode`, so that viewers of a Dive can run the Flights it starts with `useRunFlight`. Since MotherDuck release `v1.5.6-2026-10-707`, any viewer of a Dive can run a Flight that the viewer owns or holds a `run` grant on. `plan` lists the grants that `deploy` will add or revoke and stops before any write when a role or user does not exist. `deploy` grants before any deploy-time run. `mode: authoritative` revokes undeclared grants, and `doctor` warns about it.
- Flights accept `chart`, a Mermaid file that MotherDuck shows as the run chart in the Flight Explainer. As with `motherduck flight push`, an empty file clears the chart and an omitted field leaves the live chart unchanged. `make export` and `md-blueprints import` write a Flight's live chart to `chart.mmd`.
- When a deploy-time Flight run fails, the error names the Flight and gives the `motherduck flight logs` command that prints the full log.
- The documentation explains how Dive viewers run Flights, notes that Dive source cannot yet reference a Flight ID per target, and states that secure views on shares are available in the MotherDuck web app but not managed by Blueprints.
- The local Dive preview describes the current production rule for running Flights from a Dive. Only comments change; run `make sync-preview` to stop `doctor` from reporting the preview files as out of date.
- ruff is updated to 0.17.2.
- The package and action pins are updated to 0.10.0.

## v0.9.2 - 2026-11-02

Patch release that also rejects one invalid `scheduleCron` form. Existing repositories pin exact versions and require `make upgrade VERSION=0.9.2`. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v092) and the [v0.9.2 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.9.2).

- Validation rejects a `scheduleCron` step of `0`, such as `*/0 * * * *`. Previously, the manifest passed validation and the Flight failed at deploy time. Refer to [schedule-cron-zero-step](docs/breaking-changes.md#schedule-cron-zero-step).
- An unknown field in a manifest and an unknown `${...}` template reference name the closest valid name, for example `Did you mean 'scheduleCron'?`. Errors raised while rendering a manifest name the file relative to the repository root instead of an absolute path.
- `plan`, `deploy`, `verify`, and `cleanup` read each Flight, Dive, and Guide list once per plan instead of once per resource, which reduces the number of MotherDuck queries for organizations with many resources.
- A plan with errors lists each failing resource on its own line and states that nothing was changed. The deployment workflows add the plan to the job summary when the plan fails, so the summary shows which resources have errors.
- A timeout while waiting for a share states what to check and how to wait longer. An invalid `SHARE_RESOLVE_ATTEMPTS`, `SHARE_RESOLVE_SLEEP_SECONDS`, `FLIGHT_RUN_POLL_ATTEMPTS`, or `FLIGHT_RUN_POLL_SLEEP_SECONDS` value produces an error that names the variable.
- Error output no longer replaces short environment values, such as `TOKENIZERS_PARALLELISM=false`, with `[redacted]`. Values of eight or more characters in variables whose names contain `TOKEN`, `PASSWORD`, `SECRET`, or `API_KEY` remain redacted.
- `make new-*` rejects names with a trailing or doubled hyphen, which produced titles such as `Events ` with a trailing space. Existing packages are unaffected.
- `make preview` for a package without a Dive lists the packages that declare one. `make upgrade` reminds users to run `make sync-preview` when the repository has a local Dive preview.
- The package and action pins are updated to 0.9.2.

## v0.9.1 - 2026-10-22

Patch release that also tightens validation. Existing repositories pin exact versions and require `make upgrade VERSION=0.9.1`, followed by `make sync-preview` to refresh the local Dive preview. Workflows that reference the floating `@v0` tag receive the release automatically. Refer to the [breaking changes](docs/breaking-changes.md#v091) and the [v0.9.1 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.9.1).

- Rewrite the release notes for every published release, and the v0.9.0 changelog entry, in a formal register, and remove internal details and verification sections from them.
- Bump the package and action pins to 0.9.1.
- `plan`, `deploy`, `verify`, and `render` with `--branch` and no `--target` use the `preview` target. Previously, they used `prod`, so `deploy --branch feature/x` deployed to production. `--branch` with any other target is now an error. Refer to [branch-selects-preview](docs/breaking-changes.md#branch-selects-preview).
- When MotherDuck rejects the deployment token, `plan`, `deploy`, `verify`, `cleanup`, and `import` stop with a message that names the token variable, the target, and the GitHub Environment that holds the secret. Previously, some lookups reported the rejection as a warning and continued. A missing token produces local guidance outside CI and reports a variable that differs only in letter case, such as `motherduck_token`.
- `verify`, and the verification after `deploy`, report every problem found across the checked resources instead of only the first, and state that the deployment was applied and that no rollback was attempted.
- Validation errors name the file: schema errors begin with the path of the `blueprint.yml` or `motherduck.yml`, rendered-resource errors name the file and target, and a file that is not UTF-8 text is reported as such. A YAML error caused by an unquoted value that starts with `*` explains how to quote it.
- Duplicate-name errors list every duplicated name together with the resources that use it, and explain the placeholder branch that `validate` uses for preview names.
- Variables whose value is a boolean, empty, or a list render as JSON text (`true`, an empty string, `["a", "b"]`) instead of Python reprs. Refer to [variable-json-values](docs/breaking-changes.md#variable-json-values).
- Validation rejects an unknown field in a top-level `targets.<target>` entry of `blueprint.yml`, a target `mode` other than `preview` or `production`, a `${` without its closing `}`, and a `scheduleCron` field that MotherDuck does not accept. Previously, these manifests passed validation and deployed something other than what they declared. Refer to [blueprint-target-variables-only](docs/breaking-changes.md#blueprint-target-variables-only), [target-mode-values](docs/breaking-changes.md#target-mode-values), [unterminated-template-reference](docs/breaking-changes.md#unterminated-template-reference), and [schedule-cron-fields](docs/breaking-changes.md#schedule-cron-fields).
- `validate` and `doctor` issue warnings for a manifest named `blueprint.yaml` or with different letter case, which Linux CI runners do not read, for a role name that MotherDuck does not accept, for a non-static `REQUIRED_DATABASES` export, and for `REQUIRED_DATABASES` aliases that differ from `requiredResources`.
- `make new-role` declares role names that start with a letter, for example `role_2025_analysts` for `make new-role 2025-analysts`.
- `changed --base <revision>` issues a warning when the revision cannot be compared, before it selects every package.
- `upgrade` refuses a version newer than the latest release before it writes any pin, and issues a warning before a downgrade. `make upgrade` runs with the installed CLI, so it can correct a pin to a version that cannot be installed.
- `init --force` in an existing repository no longer re-creates starter packages that were removed, and reports pins only for the files it wrote. A new repository receives next steps.
- The CLI suggests the closest command for a mistyped one, lists all commands when run without one, exits with code 130 and no traceback when interrupted, and suggests the repository root when run from a subdirectory. "No blueprints found" names the command that creates a package. Errors that name CLI flags also name the corresponding make variables.
- The generated Makefile reports when Python is older than 3.10, both before it creates `.venv` and when an existing `.venv` is too old. Previously, `PYTHON=` had no effect once `.venv` existed. `make preview` and `make preview-smoke` reinstall the preview dependencies when `package-lock.json` changes.
- The local Dive preview finds shares that are shared with the user, such as shares created by the CI service account, and not only shares the user owns. It treats the `.env.example` placeholder token as missing, names `.dive-preview/.env` in its token messages, stops after 60 seconds without a response from MotherDuck instead of loading indefinitely, and shows the error when a Dive fails to render instead of a blank page. Run `make sync-preview` to apply these changes.
- Error hints are added only when they match the cause. Previously, an error that contained the word "environment" in a path or variable name received GitHub Environments advice, and a local file permission error received MotherDuck permission advice.

## v0.9.0 - 2026-10-22

Minor release. Existing repositories pin exact versions and require `make upgrade VERSION=0.9.0`, followed by `make sync-preview` to refresh the local Dive preview. Workflows that reference the floating `@v0` tag receive the release automatically but still require the preview refresh. Refer to the [breaking changes](docs/breaking-changes.md#v090) and the [v0.9.0 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.9.0).

- Blueprints installs MotherDuck CLI `v1.5.6-2026-10-484`, the MotherDuck release of 2026-10-19, which embeds DuckDB 1.5.6. Commands no longer print a "New MotherDuck CLI available" notice. `make export` records the `instanceType` of each Flight, local deployments can set `instanceType` through the native CLI, and `motherduck dive watch` previews Dives correctly because the CLI no longer sends cross-origin isolation headers.
- `plan` validates the `accessTokenName` of each Flight against the deployment identity's tokens with `md_access_tokens()` before any write. A missing or expired token stops `plan` and `deploy`, because MotherDuck rejects the Flight in both cases. Previously, the deployment failed partway through, after earlier writes. A token that expires within 14 days produces a warning. When the tokens cannot be listed, Blueprints issues a warning and skips the check. `verify` does not check tokens.
- `plan` stops before any write when a role it would create has a name that MotherDuck does not accept. Role names start with a letter and contain only letters, digits, and underscores. `make new-role finance-team` now declares the role `finance_team` instead of `finance-team`, which failed at `CREATE ROLE`. Existing roles are not checked.
- `plan` reports the pending changes for shares with a managed `includePattern` or `grants`, and reports `present` when nothing differs. `deploy` no longer reissues an unchanged `SET INCLUDE_PATTERN`. Refer to [share-plan-reports-changes](docs/breaking-changes.md#share-plan-reports-changes).
- The Python backend reuses a single MotherDuck connection for each `plan`, `deploy`, `verify`, and `cleanup` command. Previously, each statement opened a new connection, which added approximately 0.7 seconds per statement.
- The starter, scaffolded, and example Flights open only their own database with `md:<database>?attach_mode=single`, which reduces connection time by approximately half in workspaces with many databases. On the first run, before the database exists, the Flight opens the full workspace to create it. A newly scaffolded Flight that reads additional databases must attach them with `ATTACH 'md:<name>'`. Existing Flight source code is not modified.
- `make export`, `md-blueprints import --all`, and the name lookups in `plan` and `deploy` no longer fail with "Catalog changed or pagination repeated an ID" or "repeated an ID while paging" when a Dive, Flight, or Guide is modified during the scan. MotherDuck lists these resources by most recent update, so a modification moves a resource between pages. Blueprints now repeats the scan up to three times before reporting the error, and the importer reads 1,000 resources per page instead of 100.
- The local Dive preview matches the production Dive runtime. It adds `useRunFlight`, `useFlightRun`, `quoteSqlIdentifier`, `quoteSqlString`, and d3, exports nothing that production does not provide, and pins React 18.3.1, lucide-react 0.468.0, recharts 3.7.0, d3 7.9.0, and Tailwind CSS 3.4.17. Dependabot no longer updates these libraries. Refer to [preview-matches-dive-runtime](docs/breaking-changes.md#preview-matches-dive-runtime).
- The local Dive preview uses `@motherduck/wasm-client` 1.5.6-r.1, which embeds DuckDB 1.5.6 as MotherDuck does, instead of 0.8.1.
- The local Dive preview attaches the required databases of a Dive in the same way as production: only those databases, in read-only mode. Previously, it attached the full workspace. As a result, the owner of the database behind a Dive's share could not preview the Dive ("Share alias cannot be the same as an existing database name"), and a Dive could write to a required database locally. Run `make sync-preview` to apply this change. Refer to [preview-attaches-required-databases-only](docs/breaking-changes.md#preview-attaches-required-databases-only).
- `md-blueprints sync-preview` and `make sync-preview` replace the `.dive-preview/` support files with the copies from the installed release. `make upgrade` does not update these files. `doctor` reports when they differ.
- The "Article totals" chart in the Wikipedia starter Dive displays its bars. It previously passed BIGINT totals to the chart library, which cannot plot them, so the chart was empty both locally and in MotherDuck.
- Dependencies are updated: the Python lock file (including json5 0.17.3 and ruff 0.17.1), the pip, setuptools, build, and json5 constraints of the GitHub Action, vite 8.3.5 (which resolves three launch-editor security advisories in vite 8.3.2 that affect `make preview` on Windows), and the setup-python, setup-node, upload-artifact, and download-artifact action pins. DuckDB remains at 1.5.6, the version that MotherDuck runs, and the preview retains the library versions that production Dives load.
- The documentation covers role assignment under SCIM provisioning, which is available on the Enterprise plan, requirements for include patterns in plans, running Flights from Dives (Flight `run` grants are not managed until MotherDuck releases them), and troubleshooting entries for the new plan errors.
- The package and action pins are updated to 0.9.0.

## v0.8.1 - 2026-10-11

- Add `docs/breaking-changes.md`, shipped in the template. It lists every backward-incompatible change from v0.7.8 on, with the exact symptom, how to find affected files, the fix, and the code that implements it. Errors added by those changes now end with `see docs/breaking-changes.md#<entry>`, and the template `AGENTS.md` tells agents to read the entries before upgrading.
- Bump the package and action pins to 0.8.1. See the [v0.8.1 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.8.1).

## v0.8.0 - 2026-10-11

Minor release. Existing repositories pin exact versions and need `make upgrade VERSION=0.8.0`. Workflows on the floating `@v0` tag receive it automatically. Some manifests that v0.7.8 accepted now fail validation, and Flight `config` values change format. See the [v0.8.0 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.8.0).

- Detect changed packages when `motherduck.yml` lives in a subdirectory (`root: analytics`). Git reports paths from the repository root, so pull request previews and push deploys found no changes and skipped every package.
- Stop preview deploys from cancelling preview cleanup. A push shortly before a pull request closed could cancel the running cleanup and redeploy the preview. Preview deploys now wait instead of cancelling, and skip deploying when the pull request is already closed. GitHub keeps only one pending job per concurrency group, so a deploy that queues behind a running deploy can still replace a pending cleanup; that deploy then stops, and the preview needs a manual cleanup.
- Preview cleanup accepts a Guide whose topic, rather than its title, includes the branch slug, as validation already did. Before, such a Guide failed cleanup and blocked every other resource on the branch from being removed.
- Preview cleanup refuses resources whose names do not change with the branch, even when the name happens to contain the branch name, so closing branch `dev` no longer drops a shared `events_dev` database.
- Authoritative role memberships and share user grants compare usernames without regard to case, like the plan's username check, so a member declared as `Alice@Example.com` is no longer revoked when MotherDuck lists `alice@example.com`.
- Remove a `REQUIRED_DATABASES` export with a TypeScript type annotation, or on the last line without a trailing newline, before deploying a Dive. A multi-line export that is not a static array now stops `plan` and `deploy` before any write instead of deploying broken source.
- Reject variables that reference each other in a cycle instead of deploying names that contain a literal `${var.name}`.
- Guide `references` set in a `targets.<target>` override now join the dependency graph and are checked like base references. Before, the referencing package could deploy before the Guide it references, and a missing blueprint crashed validation.
- Give branches with no ASCII letters or digits a distinct preview slug. They all shared the slug `preview` and could clean up each other's previews. Cleanup no longer removes resources named with the old shared `preview` slug, because they cannot be attributed to one branch; delete those by hand.
- Report the MotherDuck CLI's own error when a query fails, not its "New MotherDuck CLI available" notice.
- The generated `.gitignore` only ignores `build/`, `dist/`, and `notes/` at the repository root, so packages with those names are committed.
- `md-blueprints upgrade` updates `CLI_VERSION` in a repository without Blueprints workflows, and `doctor` no longer reports such a repository as mismatched.
- The scheduled doctor workflow authenticates its release lookup on github.com, so a shared runner rate limit no longer opens a false "upgrade needed" issue. When doctor fails before printing a report, the issue now points to the workflow run.
- `md-blueprints import` checks `--resource` selectors before connecting to MotherDuck, and `init --force` writes nothing when a destination would escape the target directory.
- Correct the preview Dive status docs: a Dive with a non-draft base `status` needs `targets.preview.status: draft`.
- Flight `config` values reach the Flight as JSON-style strings: `false` instead of `False`, an empty value instead of `None`, and JSON for nested objects and lists instead of Python reprs. Plain strings are unchanged. If Flight code compares a config value with `"True"` or `"False"`, compare with `"true"` or `"false"`.
- `plan` and `deploy` check for the admin role before any write when a Dive moves to `status: endorsed`. Before, a non-admin deploy applied Flight and Dive content changes and then failed at the status change.
- Overrides under a `targets.<name>` that `motherduck.yml` does not declare, other than `preview`, `staging`, and `prod`, now fail validation. Before, a misspelled target such as `production` was silently ignored, including any bound `id` in it.
- Duplicate keys in `motherduck.yml` and `blueprint.yml` now fail validation. YAML kept only the last value, so a second `variables:` block silently replaced the first.
- The preview pull request comment escapes `|` in resource names, and shows share URLs as code, because GitHub drops `md:` links.
- `guides` skips multi-document YAML and YAML with custom tags in a dbt project, such as Kubernetes or CloudFormation files, instead of failing. YAML syntax errors still fail.
- The Guide scaffold includes a branch-scoped preview title, so it validates once `deploy: true` is set.
- The local Dive preview supports `useExport` and `exportAs` on query results, so Dives that export data build with `make preview-smoke`. Local exports are logged instead of downloaded.
- Fix both examples in the Terraform guide, which failed validation in a generated repository, and document that removing `accessTokenName` or `maxRuntimeSec` keeps the Flight's current value.
- Maintenance: replace unit tests that mocked deployer internals with end-to-end tests that run the installed CLI on a generated repository against a stateful fake MotherDuck account, now shared with `make mock-test`, and drop duplicate and wording-only tests.
- A Guide that references a deleted Dive or Flight by UUID now gets a plan error for that reference. Before, `plan` and `deploy` stopped with the raw `MotherDuck SQL failed: ... not found` message.
- Bump the package and action pins to 0.8.0. (#130)

## v0.7.8 - 2026-10-11

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.8`, which also adds the `MOTHERDUCK_TOKEN` secret to the deploy and cleanup workflows. Workflows on the floating `@v0` tag still need that workflow change. See the [v0.7.8 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.8).

- Pass `MOTHERDUCK_TOKEN` from the generated deploy and cleanup callers to the reusable workflows, which now declare it as an optional `workflow_call` secret. GitHub resolves an environment secret to an empty string in a reusable workflow unless the caller passes it, even when the reusable job selects that environment, so previews, deploys, and cleanup failed with `MOTHERDUCK_TOKEN is required`. `secrets: inherit` is not a workaround for customer repositories because it works only within one organization or enterprise.
- `md-blueprints upgrade` adds the `secrets:` block to existing reusable deploy and cleanup callers that pass no secrets. Callers with their own `secrets` entry, including `secrets: inherit`, are left unchanged. `doctor` warns about callers that do not pass the token, and about callers that use `secrets: inherit`, which passes nothing outside the motherduckdb organization. The template agent guide tells agents to keep the `secrets:` block.
- Correct the GitHub Action guide, which said no secret passing was needed, and add a setup troubleshooting row for the error.
- Bump the package and action pins to 0.7.8. (#127)
- Update the local Dive preview to React and React DOM 19.3.0, lucide-react 1.52.0, Vite 8.3.2, and @vitejs/plugin-react 6.1.2. Update the action's pinned pytz to 2026.5, and the development lock to urllib3 2.8.0, mypy 2.4.0, and ruff 0.16.10. (#98, #108, #119, #120, #121, #122, #123, #124)

## v0.7.7 - 2026-10-08

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.7`. Workflows on the floating `@v0` tag receive it automatically. `plan` and `deploy` now stop before any write when a role member or share grant user is not in the organization. See the [v0.7.7 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.7).

- Check role `members` and share `grants.users` against the organization's users before any write. `plan` and `deploy` read the users with the MotherDuck `GET /v1/users` endpoint, which pages with `next_page_token`, and mark the role or share as an error when a username is not in the organization. Before, a misspelled username failed at its `GRANT` partway through the deploy, after earlier writes. Deprovisioned users print a warning. If the list cannot be read, Blueprints warns and keeps the old behavior. Private regions can set `MOTHERDUCK_HOST` to their regional API host. (#117)
- List `F32` as an allowed Flight `instanceType` on the Free Trial plan in the `blueprint.yml` reference. MotherDuck now offers F32 on Free Trial; Lite still allows `F4` and `F16`. (#117)
- Bump the package and action pins to 0.7.7. (#117)

## v0.7.6 - 2026-10-07

Documentation release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.6`. Workflows on the floating `@v0` tag receive it automatically. Deployment behavior is unchanged from v0.7.5. See the [v0.7.6 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.6).

- Add troubleshooting rows to the setup guide for the admin preflight error and for the `md_list_roles_for_user` error from v0.4.0 to v0.7.4, and tell agents in the template guide that the admin check accepts an inherited `admin` role and stops every selected package. (#115)
- Bump the package and action pins to 0.7.6. (#115)

## v0.7.5 - 2026-10-06

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.5`. Workflows on the floating `@v0` tag receive it automatically. Organization Guides and roles deploy again, and name lookups no longer miss resources in large organizations. See the [v0.7.5 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.5).

- Fix the admin check that runs before deploying organization Guides or roles. It called `md_list_roles_for_user`, which MotherDuck does not provide, so `plan`, `verify`, and `deploy` failed before any write, even for an organization admin, and stopped every other selected package. The check now reads the deployment identity's roles with `SHOW ROLES TO USER`, which includes roles inherited through custom roles. (#111)
- Read every page when finding an existing Flight, Dive, or Guide by name. The lookups read one page of results, either the default page size for Dives or 1000 for Flights and Guides, so a resource past the first page was not found and a deploy could create a duplicate. Lookups now page through the whole list and stop with a retry message if the list changes while paging. (#113)
- Update `source-map-js` to 1.2.2 in the Dive preview lockfile for a high-severity advisory (GHSA-68fv-2mgg-jv7q). (#112)
- Bump the package and action pins to 0.7.5. (#112)

## v0.7.4 - 2026-10-05

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.4`. Workflows on the floating `@v0` tag receive it automatically. Also copy `.dive-preview/vite.config.ts` from this release, because upgrades do not change preview files. See the [v0.7.4 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.4).

- Set a Flight's instance size with `instanceType` (`F4`, `F16`, or `F32`). Omitting it keeps the live size, or the plan default for a new Flight. Imports record the size when the export includes it. `plan` and `deploy` stop before any write when the SQL backend's DuckDB is older than 1.5.6. (#109)
- Raise the DuckDB client used by the action and the Python backend to 1.5.6, which MotherDuck now supports and which is needed to send a Flight instance size. (#109)
- Stop the local Dive preview from sending cross-origin isolation headers. Production Dives no longer run cross-origin isolated, so a Dive that relies on `SharedArrayBuffer` now fails in the preview as it does in production. (#109)
- Document that `motherduck dive watch` shows a blank preview in CLI `v1.5.5` builds and point to `make preview` instead. (#109)
- Bump the package and action pins to 0.7.4. (#109)

## v0.7.3 - 2026-10-05

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.3`. Workflows on the floating `@v0` tag receive it automatically. Previews now include fewer packages. See the [v0.7.3 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.3).

- Preview only the packages a pull request affects. Previews used to deploy every package connected to a change, so editing one Dive redeployed every Dive that read the same producer. A preview now deploys the changed packages, their downstream consumers, and the producers those packages read. Production and staging selection is unchanged. Preview cleanup still removes every branch resource. (#106)
- Shorten the preview pull request comment. It now starts with the selected packages and any packages the dependency graph added, then lists preview links, and folds the verified resource table into a collapsed section. The plan table moved from the comment to the workflow run summary. `plan` and `verify` output also name the selected and added packages. (#106)
- Bump the package and action pins to 0.7.3. (#106)

## v0.7.2 - 2026-10-02

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.2`. Workflows on the floating `@v0` tag receive it automatically. To use `useDiveState` in local previews, also copy `.dive-preview/src/md-sdk.tsx` from this release, because upgrades do not change preview files. See the [v0.7.2 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.2).

- Add `useDiveState` to the local Dive preview. State lives in a `diveState` URL parameter, so it survives reloads and copied preview links. The preview rejects values that are not JSON-serializable and bags over 64 KB. (#104)
- Document release steps, the version bump after each release, and the tooling repository's GitHub settings in `MAINTAINING.md`. Explain in the setup guide how an unapproved production run holds later deploys, and in the action guide how preview cleanup treats Dependabot branches. (#97)
- CI accepts the package version on the commit its release tag points to, so a release commit no longer fails when the tag is pushed before CI reaches the version check. Bump the package and action pins to 0.7.2. (#96)

## v0.7.1 - 2026-09-28

Patch release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.1`. Workflows on the floating `@v0` tag receive it automatically. See the [v0.7.1 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.1).

- Skip preview cleanup for Dependabot branches before the job checks anything out. The tooling repository's own cleanup also works when a pull request's base commit uses an older action. (#94)
- Validate the generated template before a release publishes it. A patch for an older release line no longer moves the template's default branch, the floating major tag, or the GitHub "Latest" release back. (#94)

## v0.7.0 - 2026-09-28

Pre-1.0 minor release. Existing repositories pin exact versions and need `make upgrade VERSION=0.7.0`. Workflows on the floating `@v0` tag receive it automatically. See the [v0.7.0 release notes](https://github.com/motherduckdb/motherduck-blueprints/releases/tag/v0.7.0) for upgrade steps.

- Add agent-driven Guide authoring with read-only repository and dbt discovery, and a **Prepare Guide context** CI workflow. `init-guides` and `update-guides` now print briefs instead of writing Guides. (#82, #92)
- Fix preview slug collisions for long branch names, validate target overrides, reject unsupported CLI flags such as `deploy --dry-run`, stop `init --force` from overwriting files, and make Makefile typos fail. (#92)
- Add `runs-on` and `python-version` inputs to the reusable workflows, isolate the action's Python environment, require the default branch for manual stable deploys, and skip Dependabot previews. (#92)
- Add the Terraform coexistence guide and onboarding docs, plan notes for name matches and authoritative revocations, and `doctor` warnings. (#92)
- Deprecate `resources.context`, `make new-blueprint`, and `tools/md_blueprints`. All still work and print a notice. (#92)
- Update React and React DOM to 19.2.8 in the local preview. (#82)

## v0.6.0 - 2026-09-11

- Add `make init-guides` and `make update-guides` to draft and refresh a private repository overview Guide from production package declarations. Preserve authored context and deployment settings, report source changes for review, and support a dry run without contacting MotherDuck. (#80)
- Use one asset map for source distributions and wheels, and keep native CLI smoke-test JSON separate from stderr upgrade notices. (#69)
- Update Vite to 8.2.2, its React plugin to 6.1.1, and Lucide React to 1.42.0. Retain React 18 and Arrow 17 compatibility. (#79, #75, #73)
- Update action build pins to setuptools 84.0.0 and wheel 0.48.0, plus locked mypy 2.3.1, Ruff 0.16.6, and PyYAML typing definitions. (#76, #71, #74, #78, #72)
- Publish aligned v0.6.0 CLI, action, and generated-template pins. Existing resource manifests, IDs, and deployment settings need no migration.

## v0.5.1 - 2026-09-10

- Assemble package assets from one authoritative source, remove duplicate scaffolds and optional-root placeholders, and merge repository protection guidance into setup docs.
- Generate repository workflow jobs from reusable providers while preserving local-action testing and customer release pins. Remove the outdated development container configuration.
- Preserve customer manifests, resource IDs, schemas, commands, and workflow paths. Existing adopters need no file migration.

- Document complete GitHub Action validation and manual production deployment workflows in the README, including environment secrets and package selection.

## v0.5.0 - 2026-09-09

- Publish the action, template, and distribution assets through GitHub without a PyPI publisher or availability dependency. Reject already-existing GitHub tags when preparing a new version.

- Prepare version 0.5.0 for the native CLI and reusable workflow integration.

- Handle the native CLI's multiple JSON result arrays and empty DDL output, fixing failures after successful multi-statement deployments.
- Check the Python backend's timestamp dependency before connecting so missing dependencies cannot fail result decoding after writes.
- Wait for the exact submitted Flight run and recognize both current and legacy status names, so a failed run stops downstream deployment.

- Use the native MotherDuck CLI for CI import, local export, and CLI smoke checks, with a tested version, isolated state, JSON output, and temporary SQL files. Keep the Python backend for bulk CI deployment after live cycle comparison.
- Add `make export` for bulk, read-only export into disabled Flight, Dive, and Guide packages, with local CLI login support and token-only CI authentication.
- Accept ordinary static JavaScript mount arrays during Dive import without evaluating code, fixing exports of existing Dives that use single quotes, unquoted keys, or trailing commas.

- Move customer deployment, preview cleanup, and Doctor jobs into versioned reusable workflows. Generated repositories keep only event triggers, permissions, and workflow references.
- Upgrade and diagnose reusable workflow references alongside CLI and direct action pins while preserving customer settings and existing expanded workflows.

## v0.4.3 - 2026-09-06

- Consolidate the packaging, Ruff, pip, pytz, provenance, and PyPI publishing updates proposed in #48 and #56–60.

- Verify live identities, declared dependencies, and Dive statuses automatically after deployment; fail CD on mismatches without claiming rollback.
- Add read-only `verify` for pre-deployment checks, including disabled imported bindings, and the action's `verify-after-deploy` option. Mandatory preflight cannot be bypassed.
- Exercise missing/changed owners and IDs before writes, post-deploy drift, and action verification controls with behavioral tests.

- Add a review-first importer for all visible or explicitly selected Flights, Dives, and Guides, with pagination, version-consistent snapshots, UUID/owner-bound manifests, disabled deployment, and rollback on local write failures.
- Support explicit Flight/Dive IDs with no name-based creation fallback, owner checks, inert imported resources, and schedule-preserving Flight updates.
- Guard imported repositories with a minimum CLI version so older tooling cannot ignore identity bindings.

- Slim generated repositories by keeping internal scaffolds and empty-root README placeholders out of customer checkouts; optional resource roots are created on demand.
- Include a customer AGENTS.md and an evidence-backed adoption guide for existing Flights, Dives, and Guides, with CLI/MCP export paths, identity mapping, and explicit deployment limits.

### Usability

- Keep Wikipedia as the only active starter; move NCS to optional examples that customers can enable explicitly.
- Report setup failures with next steps in the Actions summary, including token, environment, permission, and upstream-data problems.
- Add an executable customer journey that follows the generated README and checks preview and production selection.
- Add `make upgrade` and `md-blueprints upgrade` to prepare matching CLI and action pins with a reviewable diff.

## v0.4.1 - unreleased; included in v0.4.3

### Fixed

- Keep the canonical template repository validation-only during publication; customer repositories retain automatic deployments.

- Allow environment-migration pull requests to finish validation with deployment disabled when the base branch has no environment metadata; live deployments still require complete configuration.

- Reject empty explicit blueprint selections so they cannot accidentally deploy or clean up the entire repository.
- Make Doctor validate rendered resources and return failure for invalid or missing projects.
- Share bounded, deduplicated manifest discovery between validation and migration; validate all migrated documents before writing any changes and reject missing schema versions.
- Prevent scaffolding through symlinks outside the project, and preserve the selected Dive source when preview selection fails.
- Reuse existing virtual environments during CLI installation instead of recreating them with a potentially different Python interpreter.
- Avoid redundant deployment rendering and use efficient duplicate detection and deterministic graph ordering.

### Added

- Added named GitHub Action inputs for target, branch, blueprint selection, and repository root; validation works without a `with` block and existing `args` workflows remain supported.

- Added optional conventional `staging` targets, environment-scoped service-account deployments, and release-driven production promotion when staging is configured.
- Added validation that staging and production shares render to distinct names while allowing identical database names across service-account environments.
- Added Blueprints Doctor diagnostics for legacy repository-secret workflows and missing target environment or identity metadata.
- Added an end-to-end Guides-as-code how-to covering scaffolding, branch-scoped previews, access, references, planning, deployment, and troubleshooting.
- Added a project-pattern walkthrough for the NCS Field Recovery Explorer.
- Added PyPI and GitHub Release package distribution, release provenance attestations, SBOM publication, and multi-version CI coverage.
- Added Apache-2.0 licensing to both maintained repositories and complete package and action metadata.

### Changed

- Simplified the tooling and customer READMEs around a browser-first example deployment, with optional local setup and advanced configuration in linked guides.
- Replaced the empty-commit onboarding example with an actual package edit, clarified environment approval and example deployment behavior, and shortened the customer PR checklist.
- Updated generated and maintained workflows to use literal named action inputs instead of quoted CLI strings.

- Changed generated CI/CD to derive its behavior from the presence of `targets.staging`: `main` deploys production without staging, while staged repositories deploy `main` to staging and published releases to production.
- Moved generated deployment credentials from repository-level secrets to target-selected GitHub Environment secrets named `MOTHERDUCK_TOKEN`.
- Made validation render every declared target and made preview cleanup compare against staging when staging is configured.
- Made the local and generated Makefiles accept `PYTHON=<interpreter>` so validation can pin a supported Python instead of relying on the machine's default.
- Expanded the root, repository, setup, Guide package, and generated-template documentation to surface Guide deployment and the NCS public-data example.
- Pinned generated workflows to the same immutable release tag as their local CLI instead of a floating action tag.
- Hardened release ordering, external preflight, post-publish canaries, dependency installation, and repository policy checks.

### Fixed

- Updated the Dive preview lockfiles to resolve the high-severity `nanoid` zero-size generator advisory detected by the required dependency audit.
- Made the compatibility matrix install the complete test dependency set, retained Python 3.10 resource traversal support, and audited dependencies with the repository's constrained packaging toolchain.
- Prevented template publication from racing the floating action tag and prevented unreleased source changes from rebuilding an already released package version.
- Made all typed scaffolds emit YAML-safe strings for reserved slugs and aliases, derive valid SQL aliases for numeric-leading blueprint names, normalize external-share URLs, and reject explicitly empty aliases.
- Rejected duplicate blueprint names across typed roots and command options that do not apply to the selected scaffold kind before writing files.
- Made `new project` use the complete canonical starter manifest and README instead of a reduced duplicate implementation.
- Fixed the full test-suite mypy failure in the cleanup SQL regression test and added tests to the strict CI type-check.

## v0.4.0 - 2026-07-30

### Added

- Added the `projects/ncs-field-recovery` public-data project, with a SODIR FactMaps ingestion Flight, published share, transparent oil-recovery metrics, and an interactive field-comparison Dive.
- Added declarative Dive governance statuses (`draft`, `ready`, `endorsed`, and `archived`) with live status transitions in deployment plans, status reconciliation through `MD_UPDATE_DIVE_STATUS`, and backward-compatible preservation when production status is omitted.
- Added typed `flights/`, `dives/`, `guides/`, `roles/`, and `projects/` roots with recursive discovery, root-specific validation, and typed CLI/Make scaffolds.
- Added same-repository `inputs` and share-backed `outputs`, `${inputs.<name>.*}` rendering, and Dive mounts through `requiredResources[].input`.
- Added dependency graph validation, preview connected-component expansion, production downstream expansion, deterministic producer-first deployment, and dependency-safe cleanup.
- Added full Guide create/update/version/metadata/access/delete lifecycle support, typed catalog and resource references, dependency ordering, and opt-in deployment through `resources.guides`.
- Added production RBAC role and membership reconciliation, additive or authoritative share grants, and an admin capability preflight.
- Added filtered-share `includePattern`, Flight `maxRuntimeSec`, and Dive governance `status` support.
- Kept `resources.context` compatible while recommending `resources.guides`.

### Changed

- Updated the repository and generated-template workflows to the current `actions/checkout`, `actions/setup-python`, `actions/setup-node`, and `actions/github-script` releases.
- Enforced `draft` status for all preview Dives and made generated examples deploy production Dives as `ready`.
- Split the Wikipedia example into an independently deployable Flight producer and Dive consumer, preserving its stable production resource names.
- Made local Dive preview source lookup manifest-driven and added multi-Dive selection with `DIVE=<resource-key>`.
- Prepared the package and generated repository template for `md-blueprints` v0.4.0 while keeping `schemaVersion: 1` and legacy `blueprints/` packages compatible.
- Hardened preview cleanup so Flights, Dives, deployed Guides, shares, and databases must be branch-scoped, cannot reuse their production identifiers, and require an explicit target-policy opt-in.
- Validated live preview operations with the requested branch instead of the validator's mock branch.
- Restricted included manifests and resource source files to their repository and blueprint package boundaries, including after symlink resolution.
- Made `md-blueprints init --force` refuse template destinations that resolve outside the target directory through symlinks.
- Published the CLI and composite action directly from repository tags, removed the PyPI release dependency, and made generated repositories install local tooling from their matching Git tag.
- Delayed GitHub Release publication and floating-tag updates until generated-template preflight and publishing succeed, and narrowed the default release workflow permission to read-only.
- Made closed-pull-request cleanup evaluate both the branch and base manifests so previews for added and removed packages are deleted.

### Fixed

- Made the NCS field ingestion transactional, collision-safe across concurrent runs, and covered by source pagination, transformation, and rollback tests.
- Improved the NCS Field Recovery Dive's mobile layout, keyboard focus, toggle state, loading/error announcements, chart description, and table semantics.
- Made update checks reject only newer releases instead of treating an unreleased local version as outdated, and made the scheduled doctor close resolved upgrade issues.
- Made CI run for every pull request and main-branch push so docs and generated-template drift cannot bypass the mirror tests.
- Made Guide deployments reconcile content, resolved references, metadata, and access independently, preventing duplicate versions and unauthorized redundant access mutations while still clearing removed references.
- Made CI and production deployment workflows react to `roles/**` changes in both this repository and generated customer repositories.
- Updated the Dive preview lockfiles to resolve the PostCSS source-map path traversal advisory.
- Made generated repositories reinstall local tooling after `CLI_VERSION` changes instead of silently reusing an older executable.
- Excluded floating action tags from release triggers and rejected prerelease release-tag shapes before they can update the generated template or stable action major.
- Pinned DuckDB below 1.5.5 until MotherDuck supports that client release, preventing live action installs from selecting an incompatible runtime.
- Made plans reject missing Guide references, inherited roles, and share-grant roles before deployment can mutate earlier resources.
- Made Guide resource references honor explicit IDs, filtered shares support declarative reset, and preview Guide cleanup tolerate validation-only production definitions.
- Made standalone Dive scaffolds query the connected share's catalog instead of assuming starter Flight tables.
- Enforced exactly one Dive data-source selector in editor and runtime schemas.
- Allowed scaffolded Dive inputs to reference any non-empty output key supported by the manifest contract.
- Made scaffolded Dives validate local producer outputs and preserve the actual share URL or rendered share name used by local preview.
- Attached declared Dive databases before local preview queries run and surfaced share-resolution or attach failures in the connection state.
- Made `render` and `dive-source` validate their target before returning generated output or source paths.
- Rejected duplicate aliases within a Dive's required resources.
- Failed deployment planning immediately when a required share is missing and no selected Flight is configured to produce it on deploy.
- Serialized cleanup events per branch and made delete operations idempotent when another cleanup run removes a resource after planning.

## v0.3.0 - 2026-07-02

### Added

- Added Dependabot configuration for customer workflow action updates.
- Added a scheduled Blueprints Doctor workflow that opens a tracking issue when the pinned action or schema needs attention.
- Added `md-blueprints init <dir>` and packaged customer-template assets for generated repository setup.
- Added `requiredCliVersion` support in the root manifest.
- Added versioned packaged schema directories under `src/md_blueprints/schemas/v1/` with mirrored editor schemas under `schemas/v1/`.
- Added pytest coverage and strict mypy checking for the packaged CLI modules.
- Added deploy, template-rendering, include-glob, and CLI exit-code unit coverage for the module split.
- Added migration registry tests that simulate a future schema migration diff, write, and idempotency flow.
- Added the versioned `md-blueprints` Python package, console command, packaged schema resources, and GitHub Action wrapper.
- Added `md-blueprints doctor`, `md-blueprints check-updates`, and `md-blueprints migrate --to latest` as schema maintenance surfaces.
- Added tooling and schema versioning documentation for package pinning, compatibility policy, and customer upgrade flow.
- Added package and release-artifact smoke tests for the wheel, sdist, packaged schemas, and local GitHub Action wrapper.
- Added release external-setup preflight checks for the PyPI project and generated template repository.
- Added release version checks and GitHub Release publishing for tagged package artifacts.
- Added PyPI trusted publishing to the release workflow.
- Added a generated-template drift test that compares `md-blueprints init` output with the mirrored repository paths.
- Added `CONTRIBUTING.md` and `SECURITY.md`, including guidance that pull requests belong in this repository rather than the generated `blueprints-template` repository.
- Added a `make install-deploy` target to the tooling repository Makefile, matching the generated customer Makefile.
- Added mock deployment coverage for live Flight signatures: named `MD_RUN_FLIGHT`/`MD_DELETE_FLIGHT` arguments and the unscheduled preview Flight update retry path (ports the remaining coverage from PR #16).

### Changed

- Removed hardcoded `md-blueprints` version pins from the setup and versioning docs; local installs now go through the Makefile (`make setup`, `make install-deploy`), which owns the version pin in generated repositories.
- Changed template repository publishing to preserve `blueprints-template` history instead of force-pushing, and to tag and create a release on the template repository for each version so customer repositories can diff releases.
- Linked Flights, Dives, shares, and service accounts to their MotherDuck product docs pages from the repository and template READMEs.
- Aligned `actions/download-artifact` with the Dependabot-bumped `actions/upload-artifact` major version in the release workflow.
- Rewrote the repository `README.md` for a customer-facing audience: clarified what Blueprints is, documented the relationship between this repository, the `md-blueprints` package/action, and the generated `blueprints-template` repository, added the template-based quickstart, and removed hardcoded version pins. Added the missing Node.js prerequisite to the repository and template READMEs.
- Converted customer-facing deploy and cleanup workflows to run the pinned `motherduckdb/motherduck-blueprints` action instead of installing the local checkout.
- Kept tooling-repository deploy and doctor workflows on the local action checkout while generated customer workflows use the stamped public action tag.
- Updated the action to expose raw CLI stdout and install the deploy extra only for live commands.
- Replaced the deployer DuckDB CLI shell-out with the DuckDB Python package and its live MotherDuck runtime dependencies.
- Split the CLI implementation into schema, template, project, deploy, migration, and maintenance modules.
- Updated release publishing to maintain a floating major tag such as `v0`.
- Updated release publishing to generate the customer template and push it to `motherduckdb/blueprints-template`, failing tagged releases when the required template repository or token is missing.
- Improved validation errors for unsupported schema versions and unknown fields so they name the action/package upgrade path.
- Documented and implemented escaped literal template placeholders with `\${...}`.
- Updated docs and local setup guidance for PyPI installs, action `@v0`, the Python DuckDB runtime, and the schema compatibility matrix.
- Updated customer docs and template docs to use generated repository setup instead of cloning the tooling repository.
- Allowed the release external-setup preflight to accept a PyPI pending trusted publisher before the first package publish.
- Required the generated-template token preflight to prove push permission, catching unapproved fine-grained token requests before release.
- Made preview Flight updates idempotent when schedules are already disabled, aligned Flight run SQL with live MotherDuck function signatures, and surfaced live SQL failures as CLI errors instead of tracebacks.
- Added the MotherDuck runtime timezone dependency to generated starter Flight requirements.
- Updated generated starter Flights to read share URLs through `MD_LIST_DATABASE_SHARES()`.
- Updated preview cleanup to call Flight deletion with the live MotherDuck function signature.
- Included the DuckDB Python package in development installs so strict type checks cover live deploy configuration.
- Switched CI and deployment workflows to install and invoke the packaged `md-blueprints` command.
- Kept `tools/md_blueprints` as a compatibility wrapper around the package command.
- Documented that the template, CLI package, and action stay in one repository for this release, with modularization and repository split as follow-up criteria.

## v0.1.3 - 2026-06-29

### Added

- Added CI coverage that validates manifests, mock deploys, builds the included Dive, and creates then destroys a generated starter blueprint.
- Added `make example-smoke` to prove the generated starter blueprint can be created, rendered, built, and removed.
- Added a generated blueprint README template.
- Added a complete `blueprint.yml` field reference for agents, LLM crawlers, and blueprint authors.
- Added `tools/md_blueprints plan` for read-only live deployment planning.
- Added `tools/md_blueprints cleanup --dry-run` for preview cleanup planning.
- Added optional target deployment metadata for service account identity labels and token env var selection.

### Changed

- Refreshed agent and repository docs so validation checklists, generated-template guidance, context notes, and PR reminders stay aligned.
- Expanded the generated starter blueprint with daily metrics, a summary view, an underscore-safe Dive alias, and a richer dashboard.
- Ran read-only deployment plans before preview and production deploys in CI.
- Failed deploys before mutation when live planning finds duplicate Flights or Dives.
