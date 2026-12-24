# Repository Reference

Use this page for the repository layout, dependency behavior, targets, and local commands.

## What a customer needs

A fresh repository contains the Wikipedia Flight and Dive, optional examples, documentation, and the workflow/preview support files. You edit `motherduck.yml`, each package's `blueprint.yml`, and its source. Other resource roots are created on demand. There is no need to create empty folders. The files in `.github/workflows/` declare when to run versioned Blueprints workflows. Their deployment jobs and third-party action dependencies live in the tooling repository and are updated with `make upgrade`.

Local source filenames are flexible: `main.py` or `index.tsx` pulled by the MotherDuck CLI can be referenced directly without adding a `src/` layer.

For existing account resources, use `make install-deploy` and `make export`, then follow [adoption](adopt-existing-resources.md). Files from native `pull` commands alone do not include Blueprints deployment manifests.

## Supported Layouts

```text
motherduck.yml
flights/
  <producer-name>/
    blueprint.yml
    src/flight.py
dives/
  <dive-name>/
    blueprint.yml
    src/dive.tsx
guides/
  <guide-name>/
    blueprint.yml
    guide.md
roles/
  <role-name>/
    blueprint.yml
projects/
  <project-name>/
    blueprint.yml
schemas/v1/
```

`motherduck.yml` is the repository catalog and policy file. The template discovers manifests recursively:

```yaml
include:
  - flights/**/blueprint.yml
  - dives/**/blueprint.yml
  - guides/**/blueprint.yml
  - roles/**/blueprint.yml
  - projects/**/blueprint.yml
  - blueprints/**/blueprint.yml
```

The final entry preserves compatibility with existing repositories. No migration is required. Include patterns must stay inside the repository, overlapping matches are deduplicated, and blueprint names are globally unique.

## Package Boundaries

Every leaf package is independently deployable. Use:

- `flights/` for one or more Flights plus the shares and outputs they produce.
- `dives/` for one or more Dives and their declared inputs.
- `guides/` for one or more version-controlled Guides.
- `roles/` for production custom roles and direct memberships.
- `projects/` for any resource combination that genuinely ships, previews, and rolls back together.
- `shared/` for human-oriented shared documentation or configuration only. It has no deployment semantics.

Nested team or domain directories are allowed. In canonical roots, the directory immediately containing `blueprint.yml` must match the blueprint's lowercase slug. Typed roots reject mismatched resource groups. Custom include roots and legacy `blueprints/` packages remain unconstrained.

Local source files must remain inside their package, including after symlink resolution. A [GitHub Flight source](blueprint-yml-reference.md#github-flight-sources) references a remote folder at an explicit commit.

## Inputs, Outputs, and Deployment Graph

A producer gives a package-local share a stable contract name:

```yaml
outputs:
  pageviews:
    share: pageviews
```

A same-repository consumer references that contract:

```yaml
inputs:
  pageviews:
    blueprint: wikipedia-pageviews-ingest
    output: pageviews

resources:
  dives:
    dashboard:
      requiredResources:
        - input: pageviews
          alias: wikipedia_pageviews
```

Inputs can also be used in templates through `${inputs.<name>.*}`. Rendered metadata includes the producer and output identity plus the target-specific share name, database, access, and visibility. Use a literal `url` required resource for a share owned by another repository.

The CLI validates missing producers, missing outputs, outputs pointing to missing shares, self-references, and dependency cycles before deployment.

Selection follows the graph. In this repository, two Dives read the share of one Flight package:

```mermaid
flowchart LR
  ingest["events-ingest<br/>Flight + share"] -->|output: events| a["events-dashboard<br/>Dive"]
  ingest -->|output: events| b["finance-dashboard<br/>Dive"]
```

| Change in a pull request | Preview deploys | Merge deploys to production |
| --- | --- | --- |
| `events-ingest` | `events-ingest` and both Dives | `events-ingest` and both Dives |
| `events-dashboard` | `events-dashboard` and `events-ingest`, so the preview has data | `events-dashboard` only |

The rules behind the table:


- Preview expands recursively downstream, then adds every producer those packages read so the branch-scoped preview has its data. Other consumers of those producers are unchanged and are not previewed. Changing one Dive previews that Dive and its producers, not every Dive that reads the same share.
- Production expands downstream only. Changing a producer redeploys its consumers; changing only a consumer uses the existing production output and does not rerun its producer.
- Deployment order is deterministic and producer-first.
- Preview cleanup reverses dependency order and removes deployed Guides before Dives, Flights, shares, and databases.

Direct Git change detection remains package-based. Graph expansion happens when plan, deploy, or cleanup interprets the selected names.

## Targets and Safety

The required targets are:

- `preview`: branch-scoped names, disabled Flight schedules, and cleanup enabled.
- `prod`: stable names deployed through the `motherduck-production` GitHub Environment.

`staging` is the one optional conventional target. Its presence changes CI/CD from direct production deployment to release promotion: previews and `main` use the staging service account, while published releases use production.

Cleanup-sensitive preview shares and databases must contain `${target.branch_slug}` as a whole `_`-separated part. Preview Flight names and Dive titles must contain the branch or branch slug. Cleanup refuses identifiers that are not branch-scoped or that match production.

A target declares the GitHub Environment that holds its service-account token and documents that identity:

```yaml
targets:
  prod:
    mode: production
    environment: motherduck-production
    deployment:
      tokenEnvVar: MOTHERDUCK_TOKEN
      identity: GitHub Actions production service account
```

Tokens are passed to the DuckDB connection and are never printed.

The default `preview + prod` topology points both targets at `motherduck-production` and deploys `main` directly to production. To isolate production, add `staging`, point both `preview` and `staging` at `motherduck-staging`, and keep `prod` on `motherduck-production`. Each GitHub Environment contains its own secret named `MOTHERDUCK_TOKEN`.

Staging and production may render the same database names because the databases belong to different service accounts. Their share names must differ; Blueprints validates this across every rendered share when staging is configured. A `_staging` suffix is the default scaffold convention. Use a customer-specific logical prefix to reduce the chance of a collision outside the repository.

### Adapt the defaults to your organization

The template's names are conventions, not requirements:

- **GitHub Environments.** The workflows read each target's `environment` from `motherduck.yml`. Rename `motherduck-production` or `motherduck-staging` to match your naming policy, then create environments with the same names in GitHub. Each environment needs its own `MOTHERDUCK_TOKEN` secret.
- **Default branch.** The deploy workflow triggers on pushes to `main`. If your default branch has another name, change both `branches: [main]` entries in `.github/workflows/deploy_blueprints.yaml`.
- **Repository name.** `repository.name` in `motherduck.yml` is available to templates as `${repository.name}`. Set it to your repository name.
- **Resource names.** Put a team or product prefix into share, database, and Flight names (for example `acme_events`). Blueprints can detect collisions between its own targets but not with objects created elsewhere in your organization.
- **Organization and region.** The service-account token selects the MotherDuck organization and its region. Blueprints has no separate region setting.
- **Other tools.** If you manage accounts, tokens, roles, or shares with Terraform, give each object one owner. See [use with Terraform](use-with-terraform.md).

## Local Commands

Run these in a project generated from the template. `make help` lists the available targets. The first command that needs the CLI installs it in `.venv/`. Run `.venv/bin/md-blueprints --help` for direct commands.

### List packages

`make list` shows each discovered package in dependency order. In older projects without the shortcut, use `.venv/bin/md-blueprints list` after [upgrading the CLI](tooling-and-schema-versioning.md#upgrade-to-0140).

```text
wikipedia-pageviews-ingest  flights/wikipedia-pageviews-ingest/blueprint.yml
  Declares: flights.pageviews_loader, shares.pageviews
wikipedia-pageviews  dives/wikipedia-pageviews/blueprint.yml
  Declares: dives.pageviews
  Depends on: wikipedia-pageviews-ingest
```

For scripts and agents, use `.venv/bin/md-blueprints list --json`. Each item has `name`, a repository-relative `manifest` path, `resources` as group and key pairs, and `depends_on` as direct upstream package names. The list includes disabled resources and dependencies declared in target overrides. It reads local manifests without rendering configuration values or contacting MotherDuck. Check `render` for target-specific settings and `plan` for live IDs.

### Choose a command

| Task | Example | Effect |
| --- | --- | --- |
| Check all packages | `make validate` | Reads local files and checks every declared target. |
| Inspect preview settings | `make render-preview wikipedia-pageviews` | Prints JSON for `feature/local` including the upstream Flight. |
| Diagnose the installed tooling | `make doctor` | Checks local schemas, pins and preview support files offline. |
| Build a dashboard | `make preview-smoke wikipedia-pageviews` | Installs npm dependencies if needed and builds local output. |
| Open a live local dashboard | `make preview wikipedia-pageviews` | Starts a local server with your token. Runs trusted Dive code against live data. |
| Create a producer | `make new-flight events-ingest` | Writes a Flight package with a `data` output. |
| Add a consumer | `make new-dive events-dashboard INPUT=events-ingest.data` | Writes a Dive that uses that output. |
| Ship both together | `make new-project revenue` | Writes a project containing a Flight, share and Dive. |
| Prepare a Guide or role | `make new-guide analytics-guide` or `make new-role analytics-team` | Writes a disabled package for review. |
| Inspect a live preview plan | `make plan BRANCH=feature/local NAME=wikipedia-pageviews` | Reads MotherDuck using the preview identity. |
| Verify production | `make verify NAME=wikipedia-pageviews` | Checks live state without writing. |
| Review cleanup | `.venv/bin/md-blueprints cleanup --dry-run --target preview --branch feature/local` | Lists planned deletions. Omitting `--dry-run` deletes preview resources. |

Use `make install-deploy` for native CLI access. Live plans and verification require the selected target's token through your secret manager. Both accept `TARGET=<target>`, `BRANCH=<branch>` for preview and `NAME=<package>`. See [authentication and CLI behavior](motherduck-cli.md#ci-and-compatibility).

Omit `--blueprints` to select all packages; an explicitly empty selection is an error. `plan`, `deploy`, `verify`, and `render` use `prod` unless `--target` is given; `--branch` alone selects `preview`, and `--branch` with any other target is an error, so a branch name never reaches a stable target. `doctor` validates all declared targets, including rendered resources, and exits unsuccessfully if the manifest is missing or validation fails. Preview commands preserve the existing Dive entrypoint if source selection fails.

Scaffolding and local preview commands accept a name as the second word or as `NAME=`, for example `make new-flight NAME=events-ingest`. Names are lowercase slugs that use `a-z`, `0-9`, and single hyphens between words, for example `events-ingest`. `make new-blueprint NAME` is deprecated: it still works as an alias for `make new-project NAME` and prints a notice. For a Dive backed by another repository, use `make new-dive NAME URL=md:_share/...`. If a package declares several Dives, pass `DIVE=<resource-key>` to preview commands.

`make guides` prints a read-only context brief for an agent to author Markdown Guides. Pass `DBT="/path/to/project"` to add dbt YAML documentation and relationship hints. `make init-guides` and `make update-guides` select the corresponding agent task, with the same discovery and no file writes. See [Guides as code](guides-as-code.md).

Customer repositories include a manual **Prepare Guide context** workflow. It uploads the same brief as a `guide-context` artifact for an agent to consume. The composite action supports `command: guides`, a named `dbt` input, and a `stdout-file` output. See [Guide CI integration](github-action.md#prepare-guides-in-ci) for custom jobs and optional agent authoring.

`make validate` renders every declared target, validates contracts and uniqueness, checks local Flight Python syntax and source boundaries, and validates Dive mounts and Guide references. `make plan` queries live state without mutations. A non-selected stable producer must already expose its declared share or planning fails before deployment.

`make verify` checks live identities and dependencies, intended Dive status, declared Flight, Dive, Guide and share grants, Guide organization access and managed share filters. If it reports a mismatch, use `make plan` with the same target and branch to inspect what would change. See [verification after deployment](github-action.md#checks-before-and-after-deployment).

## Flight usage

Run a read-only report for the production Flight package with

```bash
.venv/bin/md-blueprints flight-usage --blueprints wikipedia-pageviews-ingest --days 7 --json
```

Omit `--json` for a text table. Use `--branch feature/local` for a preview or `--target staging` for staging. The default is production. The command selects only the named packages, without adding dependencies. Omit `--blueprints` to select all packages. Disabled, unbound Flights are skipped. A bound Flight is checked against its UUID and owner even when deployment is disabled. A missing or ambiguous identity stops the report.

The command reads `md_information_schema.flight_usage` for runs starting within the last 1 to 365 days (default 7, in 24-hour periods). Each row includes the package and resource key, Flight and run UUIDs, start and end times, size, trigger and Flight hours. Use `run_id` to identify a run. Flight hours measure usage. They do not give a dollar cost. Usage can arrive after a run ends, and an unavailable snapshot can return no rows. Use `motherduck flight get-run` or `waitForRun: success` for live status.

This report requires query history access, the target token and the current MotherDuck extension for DuckDB 2.0.1. Run `make install-deploy` to use the tested CLI. The report never runs as part of deployment or verification.

## Dives

Preview Dives use `draft`. A Dive that omits `status` gets `draft` in preview; a Dive with another base `status` needs `targets.preview.status: draft`, or preview validation fails. Production manifests can declare `draft`, `ready`, `endorsed`, or `archived`; omitting `status` preserves the live value during content updates. Deployment plans show current and desired status, and endorsement requires an organization-admin identity.

A deployed Dive is owned by the deployment identity. Other people open it through a `read` grant. MotherDuck makes a new Dive readable only by its owner, so declare the audience with the Dive's [`grants`](blueprint-yml-reference.md#dives). The starter and the `new dive` scaffold grant the organization in production and nobody in preview, matching their shares. A grant on the Dive does not include its data, so the same audience needs `READ` on the shares the Dive mounts. Share the data as widely as the Dive and no wider; the [Dives reference](blueprint-yml-reference.md#dives) shows how.

In the web app, a viewer can allow links to a trusted site from the external link prompt. The preference applies to the exact origin, including scheme and port. Viewers can remove it in **Settings → Preferences → Dive links**. This is a per-user setting outside the manifest and local preview. Keep credentials and sensitive data out of link URLs.

Dive source imports from `@motherduck/react-sql-query` only what production Dives provide: `useSQLQuery`, `useExport`, `useDiveState`, `useRunFlight`, `useFlightRun`, `quoteSqlIdentifier`, and `quoteSqlString`. The other importable libraries are React 18.3.1, d3 7.9.0, lucide-react 0.468.0, and recharts 3.7.0, with Tailwind CSS 3.4.17 classes. The local preview pins the same versions, and `make preview-smoke` fails on any other import from the SDK. The local preview keeps `useDiveState` values in the page URL, so they survive a reload. As in production, a BIGINT or HUGEINT value stored with `useDiveState` is read back as a JavaScript `bigint`. Convert such values with `Number()` before charting them. `useRunFlight` and `useFlightRun` start and follow a Flight run by UUID. Any viewer of a Dive can start a Flight that they own or hold a `run` grant on, so give the Dive's audience a grant with the Flight's [`grants`](blueprint-yml-reference.md#flights). A viewer who is not the Flight's owner or an organization admin can follow only the runs they started. Blueprints does not substitute Flight IDs into Dive source: a Dive that names a Flight by UUID runs that Flight from every target, including previews, so point it at a Flight that is safe to run from a preview. The local preview runs Flights with your token, so it can run a Flight only when you own it or hold a grant.

`useSQLQuery` is backed by `@tanstack/query-core` in production and in the local preview, which installs the same version, and follows TanStack Query v5 with a few differences:

- Show a placeholder while `isPending` is true, which means the query has no data yet. `isFetching` is true while a query runs, including a re-run, and suits an "updating" cue. `status` is `pending`, `error`, or `success`.
- When the SQL changes, for example after a filter changes, the previous rows stay on screen and `isPlaceholderData` is true until the new rows arrive. Pass `placeholderData: () => undefined` to clear them instead.
- A query with `enabled: false` and no data stays `isPending`. Check the condition passed to `enabled` before showing a placeholder.
- `initialData` and `placeholderData` take raw rows, which `select` then transforms.
- `refetch()` cancels a run in flight, does nothing while the query is disabled, and returns nothing.
- `isLoading` remains for older Dives. It is true while connecting and during every fetch, not only the first one. New Dives use `isPending` and `isFetching`.

## Guides

Declare Guide assets with `resources.guides`. They remain source-validation-only by default; `deploy: true` enables create, version, metadata, access, reference, and preview-cleanup lifecycle management. Builders can share Guides they own. Use [Guide grants](blueprint-yml-reference.md#guides) for roles and users. The `access` field controls organization-wide sharing. `resources.context` is deprecated. It is still accepted for validation only. Rename it to `resources.guides`.

See [Manage Guides as code](guides-as-code.md) for the end-to-end workflow, including branch-scoped previews and repository resource references.

## RBAC

Declare custom roles under `resources.roles` or scaffold a role package with `make new-role`. Roles deploy to stable staging and production targets, but never to preview, before resources that may grant access to them. Share `grants` can target roles and users, and Flight `grants` can also target the whole organization, in additive or authoritative mode. Role administration requires an admin. Blueprints checks sharing permissions before the first write.

## CI/CD

The generated workflows call versioned reusable workflows. The targets in `motherduck.yml` decide where each event deploys:

```mermaid
flowchart TB
  subgraph default["Default: preview and prod"]
    d_pr["Pull request"] --> d_prev["Preview<br/>production account"]
    d_main["Push to main"] --> d_prod["Production"]
  end
  subgraph staged["With a staging target"]
    s_pr["Pull request"] --> s_prev["Preview<br/>staging account"]
    s_main["Push to main"] --> s_stg["Staging"]
    s_rel["Published release"] --> s_prod["Production"]
  end
```

What each event does:

| Event | Without staging | With staging |
| --- | --- | --- |
| Pull request | Deploys a branch-scoped preview | Deploys a preview with the staging service account |
| Push to `main` | Deploys production | Deploys staging |
| Published non-prerelease GitHub Release | Nothing | Verifies the tag is on the default branch, then deploys production |
| Pull request closed or branch deleted | Cleans up the preview | Cleans up the preview |

Pull requests:

- The workflow computes the directly changed packages, expands the preview dependency graph, plans live changes, and deploys branch-scoped resources.
- The pull request comment lists the selected packages, any packages the dependency graph added, and preview links. The verified resource table is folded in the comment.
- The full plan is in the workflow run summary, also when the plan fails. When the plan or the deploy fails, the comment says so instead of keeping the previous preview's report.
- Cleanup runs in dependency-safe order through the preview target's GitHub Environment.

Pushes to `main`:

- Each push deploys only the packages it changed, plus their downstream consumers.
- Stable deploys run one at a time and every queued run deploys in order. A newer push never replaces a waiting one.
- A deploy that fails is not repeated by the next push. Re-run the failed job, or run **Actions → Deploy Blueprints → Run workflow** for the target, to deploy its packages. The failed run's summary says the same.
- A job that uses the MotherDuck token stops after `timeout-minutes` (120 for deploys, 60 for cleanup). See [customize the reusable workflows](github-action.md#customize-the-reusable-workflows).

## Retire a package

Deleting a package directory removes it from validation and deployment. It does not delete anything in MotherDuck: a scheduled Flight keeps running, and its Dives, Guides, shares, and roles stay live. The deploy log for that push prints a warning that names the package.

1. Before deleting, record the live IDs: run `make plan NAME=<package>` (`.venv/bin/md-blueprints plan --target prod --blueprints NAME`) with the target's token and keep the `ID` column.
2. Remove or repoint the consumers first. Validation fails while another package still declares the retired package as an input or a Guide reference.
3. Delete the package directory and merge the pull request. Previews of the pull request are cleaned up as usual.
4. Delete the live resources with the identity that owns them, in the MotherDuck UI or with SQL. Delete consumers before producers:

   ```sql
   FROM MD_DELETE_GUIDE(id := '<guide id>'::UUID);
   FROM MD_DELETE_DIVE(id = '<dive id>'::UUID);
   FROM MD_DELETE_FLIGHT("flight_id" => '<flight id>'::UUID);
   FROM MD_DROP_DATABASE_SHARE('<share name>');
   ```

   Drop the database and any role only when nothing else uses them. With staging, repeat for the staging account.

Renaming a package directory and its `name` together does not retire it: its resources are matched by `id`, or by Flight name, Dive title, and Guide topic and title.

## Included examples

The [examples index](examples/README.md) lists every example by what it is for.

- [Wikipedia Pageviews](examples/wikipedia-pageviews.md) uses independent Flight and Dive packages connected through a named output and input. It is the active starter.
- [Pageviews Weekly Trends](../examples/pageviews-weekly-trends/README.md) is a SQL transformation project that reads the starter's data through an input.
- [Data Freshness Monitor](../examples/data-freshness-monitor/README.md) is an hourly Flight that records checks and fails when data is stale.
- [Pageviews Guide](../examples/pageviews-guide/README.md) is a Guide package with catalog, Flight, and Dive references.
- [NCS Field Recovery Explorer](examples/ncs-field-recovery.md) keeps its Flight, share, and Dive in one project because they deploy and roll back together.
