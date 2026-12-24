# MotherDuck Blueprints documentation

**New project?** [Try the Wikipedia dashboard](setup-your-repository.md) or [check the example locally](setup-your-repository.md#work-locally-optional) without a MotherDuck token.

**Existing project?** [Import live resources](adopt-existing-resources.md), [add Blueprints to a repository](setup-your-repository.md#add-blueprints-to-an-existing-repository), or [upgrade to 0.14.0](tooling-and-schema-versioning.md#upgrade-to-0140).

## By task

| I want to | Read |
| --- | --- |
| See which packages are in this repository | [List packages and dependencies](repository-reference.md#list-packages) |
| Deploy a native Flight folder from GitHub | [Pin a Flight to a commit](blueprint-yml-reference.md#github-flight-sources) |
| Sync Flights from a branch and deploy Dives and the rest with Blueprints | [Sync Flights from GitHub](sync-flights-from-github.md) |
| Inspect Flight hours by run | [Report Flight usage](repository-reference.md#flight-usage) |
| Let a teammate see a private preview | [Grant access to the Dive and share](setup-your-repository.md#let-a-reviewer-open-the-preview) |
| Fix a failed or stuck workflow run | [If something does not work](setup-your-repository.md#if-something-does-not-work) |
| Look up a `blueprint.yml` field, default, or target override | [blueprint.yml reference](blueprint-yml-reference.md) |
| Understand package layout, the dependency graph, targets, and local commands | [Repository reference](repository-reference.md) |
| Bring existing Flights, Dives, and Guides under version control | [Import existing MotherDuck resources](adopt-existing-resources.md) |
| Stop deploying a package and delete what it created | [Retire a package](repository-reference.md#retire-a-package) |
| Separate preview and production credentials | [Add staging](setup-your-repository.md#add-staging-optional) |
| Use the action or the reusable workflows, and change runners or timeouts | [Use the GitHub Action](github-action.md) |
| Write or update Guides with an agent | [Create and update Guides with your agent](guides-as-code.md) |
| Use the `motherduck` CLI next to Blueprints | [Work with the MotherDuck CLI](motherduck-cli.md) |
| Manage accounts, tokens, roles, or shares with Terraform | [Use Blueprints with the MotherDuck Terraform provider](use-with-terraform.md) |
| Upgrade the tooling or migrate a schema version | [Tooling and schema versioning](tooling-and-schema-versioning.md) |
| See what an upgrade changes | [Breaking changes](breaking-changes.md) |
| Start from a working package for ingestion, transformation, monitoring, or Guides | [Examples](examples/README.md) |
| See how previews, production, and staging relate | [CI/CD](repository-reference.md#cicd) |

## By error or symptom

| What you see | Read |
| --- | --- |
| An error that ends with `see docs/breaking-changes.md#<entry>` | That entry in [breaking changes](breaking-changes.md). It gives the symptom, how to find affected files, and the fix. |
| `Unknown field ... Did you mean ...` or a field that is rejected for one target | [blueprint.yml reference](blueprint-yml-reference.md), then [rendering](blueprint-yml-reference.md#rendering) for target overrides |
| `MOTHERDUCK_TOKEN is required` or a rejected token | [If something does not work](setup-your-repository.md#if-something-does-not-work) |
| `Verification found` or `Verification could not check` | [Check live grants and filters](breaking-changes.md#verify-managed-access) |
| `Plan contains errors` for a share or input that is missing | [Inputs, outputs, and deployment graph](repository-reference.md#inputs-outputs-and-deployment-graph) |
| `configured ... id is missing or inaccessible`, or an owner mismatch | [Check identity and settings](adopt-existing-resources.md#4-check-identity-and-settings-before-enabling-deployment) |
| `linked to GitHub folder` in a plan | [Sync Flights from GitHub](sync-flights-from-github.md#if-something-does-not-work) |
| `RBAC preflight failed` | [Roles](blueprint-yml-reference.md#roles) |
| `refusing to delete preview ...` during cleanup | [Targets and safety](repository-reference.md#targets-and-safety) |
| A production deploy failed, was rejected, or stays queued | [CI/CD](repository-reference.md#cicd) |
| A removed package's Flight still runs | [Retire a package](repository-reference.md#retire-a-package) |

## For agents

Read the project's `AGENTS.md` before editing. Start with `make validate` and `.venv/bin/md-blueprints list --json` to identify the relevant packages and dependencies. Read their manifests and sources. Use the [field reference](blueprint-yml-reference.md) to review target overrides and the [command guide](repository-reference.md#local-commands) to distinguish local checks from live operations.

When handing off a change, identify the affected packages and the expected impact on schedules, data and access. Say which checks ran locally and which ran against MotherDuck.
