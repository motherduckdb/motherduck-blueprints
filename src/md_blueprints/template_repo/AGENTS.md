# Working in this MotherDuck project

Read [README.md](README.md) first. This is a customer deployment repository, not the Blueprints tool's source code.

## Choose the right task

- New pipeline or dashboard: edit the Wikipedia starter or use `make new-project NAME`.
- Repository Guides: follow [Guides as code](docs/guides-as-code.md). Run `make guides`, optionally with `DBT=/path/to/dbt-project`, to gather a read-only task brief. Read the source and write useful Markdown yourself. Preserve existing context and resource identities. The `init-guides` and `update-guides` aliases also print briefs and never rewrite files.
- Guides in CI: run **Prepare Guide context** or use the action's `command: guides` with an optional `dbt` path. Consume `stdout-file` or the `guide-context` artifact in an existing agent runner. See [CI integration](docs/github-action.md#prepare-guides-in-ci) for an optional Codex draft-patch example. Discovery requires no credentials and does not publish Guides.
- Existing MotherDuck assets: follow [adopt existing resources](docs/adopt-existing-resources.md) before creating manifests.
- Terraform-managed MotherDuck accounts, tokens, roles, or shares: follow [use with Terraform](docs/use-with-terraform.md). Give each object one owner and avoid `mode: authoritative` on grants Terraform also manages.
- Not sure which page covers a task or an error: [documentation index](docs/README.md).
- Package layout and command reference: [repository reference](docs/repository-reference.md).
- Field definitions and target overrides: [manifest reference](docs/blueprint-yml-reference.md).
- Upgrades, and errors that end with `see docs/breaking-changes.md#<entry>`: read that entry in [breaking changes](docs/breaking-changes.md). Each entry gives the exact symptom, how to find affected files, the fix, and the code that implements the check. Before `make upgrade`, read every entry newer than the current `CLI_VERSION`.
- Product runtime APIs and limits: read the current `motherduck flight guide` or `motherduck dive guide`. Product guides do not override this repository's deployment policy.

## Files and tools

`motherduck.yml` selects packages using include globs. Each package has one `blueprint.yml` and its source files. Optional roots are created when needed: `flights/`, `dives/`, `guides/`, `roles/`, and `projects/`. A package directory must match its lowercase manifest slug. Source files must stay inside their package; do not move executable source into `shared/`.

`motherduck` is the product CLI: it can list and pull remote resources into files. `md-blueprints` validates and deploys this repository's manifests. Any `make` target installs the pinned `md-blueprints` into `.venv/`; run it as `.venv/bin/md-blueprints` when no `make` target exists. CLI metadata JSON is not a Blueprints manifest and its IDs are not automatically adopted.

The GitHub workflows are short callers into versioned Blueprints workflows. Keep deployment implementation upstream and use `make upgrade` to update workflow and CLI pins together. The workflows, `schemas/`, and `.dive-preview/` are support files. Do not edit them to add a package. Starter templates live in the installed CLI; there is no customer `templates/` directory to maintain. `examples/` is optional and does not deploy. Before writing a new Flight, Dive, or Guide, read the closest example listed in `docs/examples/README.md` (API load, SQL transformation, data monitor, Guide, project) and reuse its patterns.

## Operating constraints

Each rule below is enforced by `validate`, `plan`, or `deploy`, or prevents a change those commands cannot undo.

### Existing files and adopted resources

- Preserve existing files and live resource identities. Export into a fresh ignored directory first; pull commands overwrite local files.
- Never run `init --force` over a customer's existing repository to add Blueprints. Generate into a separate directory and integrate the needed files.
- Inventory the owner, ID, version, name, schedule, data dependencies, and access before adopting resources. Admin visibility is not proof of update permission.
- Use `md-blueprints import --all` or repeated `--resource KIND:UUID` selectors for a read-only proposal; `--write` creates validated packages with deployment disabled. Imports bind UUIDs and owners only in the selected stable target, and require CLI 0.4.3+. Existing paths and already-bound resources are never overwritten.
- A configured ID takes precedence over names and titles; missing/inaccessible bound IDs never create replacements. Unbound Flights still match by name, Dives by title, and Guides by topic/title. Confirm the plan's IDs against import.json. Owner guards are not ownership transfers.
- Keep existing schedules, config, secret names, mounts, aliases, Guide references, and access explicit during adoption. Omission can reset settings. Do not commit secret values.
- Imported Flights use manageSchedule: false to preserve the current schedule, including paused state, and runOnDeploy: false. Enable deploy only in the bound target after reviewing the baseline; audit external URLs and production writes before enabling preview.
- Exporting source does not copy databases, secret values, ownership, history, or grants. Do not create missing shares or change permissions without that being part of the requested work.

### Previews

- Preview resource names must be branch-scoped. Flight schedules are disabled in preview, but source/config may still point at production data. Audit those references before enabling immediate runs.
- Do not use a production Guide ID in preview. Put an adopted ID under `targets.prod` only.
- Preview selection deploys the changed packages, their downstream consumers, and the producers those packages read. Other consumers of those producers are not previewed.

### Guides, roles, and access

- New Guides are validation-only until `deploy: true`. Builders can share Guides they own. Admins can manage any Guide's sharing. `access: user` removes organization-wide sharing and preserves named readers. Use `grants.roles` and `grants.users` for named readers. Authoritative mode removes undeclared user and role grants. Review preview overrides before publishing.
- Roles never deploy in preview. Role administration requires an admin. Blueprints checks role members and grant usernames against the organization before writing. If the user list cannot be read, it warns and skips the username check.
- New role names start with a letter and use only letters, digits, and underscores; `plan` rejects others before any write. When the organization assigns user roles through SCIM, MotherDuck refuses user `members`; list only service accounts.
- Role names and usernames are compared without regard to case. MotherDuck stores role names in lowercase, so write them in lowercase.
- Deploy appends a Guide version only when its content or references change. Set `externalId` only to label versions or to force one.
- Share `access` and `visibility` apply when the Flight creates the share. Changing them later has no effect on an existing share; MotherDuck needs `CREATE OR REPLACE SHARE`, which changes the share URL.

### Flights

- Flight `instanceType` is `F4`, `F16`, or `F32` and must be allowed by the organization's plan. Omitting it keeps the live size, or the plan default for a new Flight.
- Flight `accessTokenName` must name an unexpired access token of the deployment identity. `plan` stops before any write when it is missing or expired, and warns when it expires within 14 days.
- Flight source opens its own database with `md:<database>?attach_mode=single` and attaches any other database it reads with `ATTACH 'md:<name>'`. Single attach needs an existing database, so the starter's `connect()` falls back to `md:` on the first run.

### Dives

- Dives import only `useSQLQuery`, `useExport`, `useDiveState`, `useRunFlight`, `useFlightRun`, `quoteSqlIdentifier`, and `quoteSqlString` from `@motherduck/react-sql-query`, plus React, d3, lucide-react, and recharts at the versions in `.dive-preview/package.json`. `make preview-smoke` fails on anything else, as MotherDuck would. Viewers can run a Dive's Flights only when they own them or hold a `run` grant, so declare the Dive's audience in the Flight's `grants` and ask before granting `organization: true`. Who can open a Dive is its own `grants` (`GRANT READ ON DIVE`): MotherDuck makes a new Dive readable only by its owner, the deployment identity, so a new Dive without `grants` is invisible to everyone else and `plan` says so. The starter and `make new-dive` grant `organization: true` in production and nobody in preview. `mode: authoritative` without `organization: true` restricts a Dive to the declared roles and users. Never widen or narrow a Dive's audience unless that is the requested work; opening a Dive also needs `READ` on the shares it mounts. Flight IDs in Dive source are not substituted per target, so a preview Dive runs the same Flight as production. BIGINT and HUGEINT values are not JavaScript numbers; convert them with `Number()` before passing rows to recharts or d3. After `make upgrade`, run `make sync-preview` (or `.venv/bin/md-blueprints sync-preview --write`) to refresh `.dive-preview/`.
- `useSQLQuery` follows TanStack Query v5. Show placeholders while `isPending` and an updating cue while `isFetching`; do not use `isLoading` in new Dives, because it is true during every fetch. When the SQL changes, the previous rows stay until the new rows arrive. A query with `enabled: false` and no data stays `isPending`, so check the enabling condition before the placeholder. `@tanstack/query-core` in `.dive-preview/package.json` backs the hook; Dives do not import it.
- Share a Dive's data and Flights as widely as the Dive and no wider. A Dive with `organization: true` needs `ORGANIZATION` shares, because a `RESTRICTED` share cannot be granted to the organization; a Dive granted to roles or users needs them in the share and Flight `grants`. If a share is narrower than the Dive, say so instead of changing its access.

### Deployment behavior

- Production selection expands downstream, not upstream. Deploy missing producers first or include them explicitly.
- `plan` checks live identity and dependencies; it is not a complete source/config diff and does not promise a no-op deployment.
- Deleting a manifest does not delete its production resource, and a scheduled Flight keeps running. Follow [retire a package](docs/repository-reference.md#retire-a-package). Preview cleanup is a separate destructive operation.
- A push to `main` deploys only the packages it changed. A failed or rejected deploy is not repeated by the next push: re-run the failed job, or run **Deploy Blueprints** manually for the target.
- Jobs that use the token stop after `timeout-minutes` (120 for deploys). Raise it in the caller workflow when a Flight with `waitForRun: success` runs longer.

### Credentials

- CI credentials belong in the selected GitHub Environment as `MOTHERDUCK_TOKEN`. The deploy and cleanup workflows pass it by name to the reusable jobs with `secrets: MOTHERDUCK_TOKEN: ${{ secrets.MOTHERDUCK_TOKEN }}`; keep that block, because without it the reusable job gets an empty token. Do not use `secrets: inherit`, which does not cross GitHub organizations. Do not print tokens or commit local exports before checking source/config for embedded secrets.
## Validate and hand off

Use `make verify NAME=<package>` (`md-blueprints verify --target prod --blueprints NAME`) to check existing IDs before enabling deployment; bound imports are checked even while disabled. Deploy always runs preflight and checks live results afterward by default. Verification includes declared Flight, Dive, Guide and share grants, Guide organization access and managed share filters. Check inherited or external access before acting on an offline warning about Dive readers and restricted shares. A postcheck failure means deployment already ran, not that it rolled back. See the action guide for the explicit postcheck opt-out; preflight cannot be disabled.

Run `make validate`. For a changed Dive, run `make preview-smoke NAME`. Run a live plan (`make plan`, or `make plan BRANCH=<branch>` for a preview) only with the intended identity and target; report the exact resource IDs, any creates, and unresolved dependencies. Request deployment only after the import baseline and plan have been reviewed.

After adoption, use one writer for managed settings: the repository workflow. Pulling from MotherDuck is an explicit reconciliation step, not continuous two-way sync. Report whether changes are local, merged, deployed, or published; these are different outcomes.

## Native CLI

Use `make install-deploy`, `motherduck login`, and `motherduck status` before local export. `make export` writes disabled packages for all visible Flights, Dives, and Guides through the native CLI. Use `TARGET=staging` only for a configured target. Review exports and unwanted starter packages before opening a PR.

CI installs the tested native CLI for import and uses the Python runtime for deployment orchestration. Do not replace the deployment workflow with individual `push` commands, which do not implement the repository's target and adoption safeguards. Local import can use a saved CLI login. Other live commands and all CI commands require the selected target token.
