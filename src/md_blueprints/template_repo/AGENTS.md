# Working in this MotherDuck project

Read [README.md](README.md) and inspect the working tree before changing files. This is a deployment repository. The CLI, GitHub Action and reusable jobs are maintained [upstream](https://github.com/motherduckdb/motherduck-blueprints).

## Start with the requested outcome

1. Read [motherduck.yml](motherduck.yml) for discovery patterns, target overrides, service accounts and environments. Check the current branch and preserve unrelated edits.
2. Run `make validate` and `.venv/bin/md-blueprints list --json`. The latter lists manifest paths, declared resource keys and direct dependencies, including disabled packages. Neither command contacts MotherDuck. The first Make invocation may download the pinned CLI.
3. Read the relevant `blueprint.yml`, package README, source, requirements and upstream outputs. Check downstream consumers before renaming a resource or changing a contract. Follow the [closest example](docs/examples/README.md).
4. Work locally unless the task calls for live access. A PR can immediately run Python and SQL with the deployment identity. Explain changes to data, schedules, costs and access before publishing a branch or opening a PR.

## Choose a workflow

| Task | Start here |
| --- | --- |
| New package | [Package layout](docs/repository-reference.md#supported-layouts) and [field reference](docs/blueprint-yml-reference.md). Use `make new-flight events-ingest` and `make new-dive events-dashboard INPUT=events-ingest.data` for separate releases. Use `make new-project revenue` for a single lifecycle. |
| Existing resources | [Adoption](docs/adopt-existing-resources.md). Review an import before writing disabled packages. Follow the identity checks below. |
| Author or update Guides | [Guides as code](docs/guides-as-code.md). Run `make guides`, optionally with `DBT=/path/to/dbt-project`. Read the discovered sources and author the Markdown. The CLI only gathers context. Keep new Guides private and disabled until approved. |
| Guide context in CI | [Prepare Guide context](docs/github-action.md#prepare-guides-in-ci). Use the artifact or `stdout-file` with a trusted agent job. Never expose context or model credentials in logs. |
| Terraform-managed resources | [Ownership boundaries](docs/use-with-terraform.md). Keep a single writer for each object and grant. |
| Tooling upgrade | [Upgrade checklist](docs/tooling-and-schema-versioning.md). Check the upstream breaking changes since the Makefile pin. Inspect the dry run. Existing README, docs and agent instructions remain local. |
| Failure | [Troubleshooting](docs/setup-your-repository.md#if-something-does-not-work). Record the affected target, package, step and whether writes already ran. |

## Protect live resources

- Keep credentials in the selected GitHub Environment as `MOTHERDUCK_TOKEN`. Preserve explicit forwarding to the deploy and cleanup callers. Never print, commit or paste secrets. Keep personal preview credentials in the ignored `.dive-preview/.env`. Use a secret manager for local live commands.
- Use `make install-deploy` for the tested native `motherduck` CLI. A saved login works for local import only. Other live commands need the target token. Check `motherduck status` before using a saved login.
- `.venv/bin/md-blueprints import --all` previews an export. Select individual resources with repeated `--resource KIND:UUID` instead of `--all`. Only `--write` or `make export` writes packages. Check exported code and config for secrets before staging them. Native pulls can overwrite files. Use an empty ignored directory for a pull.
- Preserve IDs, owners, versions, schedule state, config, secret names, mounts, references and access. Compare planned IDs with `import.json`. Bound IDs must never fall back to creation. Only a Flight's creator can update it. Keep imported Flights at `manageSchedule: false` and `runOnDeploy: false` unless the requested change requires otherwise. Enable deployment only in the reviewed stable target.
- Unbound Flights match by name, Dives by title and Guides by topic and title. Review every name match. Import does not copy data, ownership, secrets or grants. Avoid native pushes to managed resources.
- Never run `init --force` to upgrade a project. Generate a separate copy for comparison. Keep source files inside their packages. Use lowercase directory names matching the manifest slug. Optional roots appear on demand.

## Review target behavior

- A PR selects changed packages, their downstream consumers and the producers those packages need. Other consumers stay out. Production and staging expand downstream only. Deploy missing producers before a stable consumer.
- Give preview resources branch-specific names. Use `${target.branch_slug}` in preview share and database names. Never bind a production ID to preview. Preview schedules are disabled, but `runOnDeploy` can still execute. Check for hard-coded production writes, URLs and Flight IDs.
- The default setup uses the production identity for preview and deploys a push to `main` to production. With staging, previews use the staging identity and production follows a published release. Separate staging and production share names.
- A failed stable deployment is not automatically repeated by the next push. Review the failure before rerunning. The default deploy timeout is 120 minutes. Deleting a package leaves production resources and schedules live. Follow [retirement steps](docs/repository-reference.md#retire-a-package). Preview cleanup is destructive.

## Check access and runtime behavior

- **Dives.** New Dives start private. The starter and scaffold grant the organization access in production. Review both Dive `read` grants and every mounted share. A Flight run also requires ownership or a `run` grant. Check external and inherited access before acting on warnings. Never widen access just to make a preview link work.
- **Dive source.** Local preview reads `REQUIRED_DATABASES`. Deployment writes the target's rendered `requiredResources` into the uploaded source. Keep aliases aligned. A Flight UUID in source stays the same across targets. Run only trusted source with a local token.
- **Dive API.** Use the [supported SDK and libraries](docs/repository-reference.md#dives) and `motherduck dive guide`. Use `isPending` for initial data and `isFetching` for updates. Check `enabled` before showing a placeholder. Previous rows stay visible across query changes. Avoid `isLoading` in new code and direct imports of `@tanstack/query-core`. Check numeric ranges before converting bigints for charts.
- **Flights.** Read `motherduck flight guide`. Keep dependencies in `requirements.txt`. A single-database connection needs an existing database, so the starter falls back to `md:` on its first run. Attach other inputs explicitly. Check plan support for `F4`, `F16` or `F32` and expiry of `accessTokenName`. Use `waitForRun: success` when consumers need the new data.
- **GitHub Flights.** Review [the pinned folder](docs/blueprint-yml-reference.md#github-flight-sources) and its metadata. Plan checks installation access only. Keep config and schedule imports off unless intended. Review any `sourceOrigin` in `import.json` before switching a Flight to local files. If a plan reports a [GitHub link](docs/blueprint-yml-reference.md#flights-linked-to-github), ask which tool should own the Flight. In a [mixed setup](docs/sync-flights-from-github.md), production settings live in `flight.metadata.json` and preview settings in `blueprint.yml`, so change both. Never unlink or pause it on your own. Use [flight-usage](docs/repository-reference.md#flight-usage) for recorded hours, never to gate deployment.
- **Guides.** Builders can share Guides they own. Admins can manage sharing on any Guide. `access: user` removes the organization grant and preserves named readers. Manage named readers through `grants.users` and `grants.roles`. An explicit changed `externalId` can append a version even when content and references match.
- **Roles and shares.** Roles require admin and never deploy to preview. Use letters, digits and underscores starting with a letter. Names and usernames compare case-insensitively. Under SCIM, manage only service account memberships here. Authoritative mode revokes undeclared grants. Share access and visibility are set at creation. Replacing a share can change its URL.

## Verify and hand off

Run `make validate` and `make render-preview NAME=<package>`. Build changed Dives with `make preview-smoke NAME=<package>`. For authorized live checks, use `make plan NAME=<package>` and `make verify NAME=<package>`. Add `BRANCH=<branch>` for preview. Both default to production.

A plan checks identities and dependencies and may omit source or configuration differences. Verification also checks disabled imported bindings, intended Dive status, managed grants, Guide access and managed share filters. Deployment runs preflight before writing. A failed postcheck leaves applied changes in place.

Report what changed, the tests actually run, unresolved risks and any live IDs reviewed. Distinguish local edits, opened PRs, merged changes, deployments and published releases.
