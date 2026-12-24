# MotherDuck Blueprints

Review changes to a data pipeline and its dashboard in one GitHub pull request. Blueprints runs the pipeline in MotherDuck, gives the branch its own resources, and checks the deployment before reporting success.

**[Create a project from the template](https://github.com/motherduckdb/blueprints-template/generate)** · [Try the Wikipedia walkthrough](docs/setup-your-repository.md) · [Browse examples](docs/examples/README.md) · [Upgrade an existing project](docs/tooling-and-schema-versioning.md)

## What you get

The starter answers a concrete question. **How many views did the DuckDB, MotherDuck and Wikipedia articles get each day?** A scheduled Python job (a *Flight*) loads Wikimedia pageviews. It publishes the data as a *share*. A dashboard (a *Dive*) reads that share.

```mermaid
flowchart LR
  api["Wikimedia API"] --> flight["Flight<br/>Load pageviews"]
  flight --> share["Share<br/>wikipedia_pageviews"]
  share --> dive["Dive<br/>Explore daily views"]
```

Open the [Flight manifest](flights/wikipedia-pageviews-ingest/blueprint.yml) and the [Dive manifest](dives/wikipedia-pageviews/blueprint.yml). The Flight exports `pageviews` and the Dive names that output as an input. That connection tells Blueprints to deploy the Flight first and refresh the dashboard when the producer changes.

A **package** is a folder with a `blueprint.yml` and its source files. Keep packages separate when you want to ship them independently. Put them in a single [project](docs/examples/ncs-field-recovery.md) when they always ship together. You can also manage [Guides for agents](docs/guides-as-code.md) and [roles](docs/blueprint-yml-reference.md#roles).

## Try it without a token

Create a private repository from the template and clone **your copy**. From its root, with Git, Make and Python 3.10+ installed, run

```bash
make list
make validate
make render-preview wikipedia-pageviews
```

The first command installs the pinned CLI in `.venv/`. Expect two packages, a successful validation, and a preview manifest containing `wikipedia_pageviews_preview_feature_local`. Nothing has been deployed. To build the dashboard locally, use Node.js 22.12+ and npm and run `make preview-smoke wikipedia-pageviews`.

## Deploy your first change

You can do this entirely in GitHub. Start in a repository with GitHub Environments and use a [MotherDuck service account](https://motherduck.com/docs/key-tasks/service-accounts-guide/create-and-configure-service-accounts/) with a read/write token. [Check prerequisites and permissions](docs/setup-your-repository.md#before-you-start) first.

1. In **Settings → Environments**, create `motherduck-production`. Add the token as an **environment secret** named `MOTHERDUCK_TOKEN`.
2. Edit the top-level `description` in `flights/wikipedia-pageviews-ingest/blueprint.yml`. Commit to a new branch and open a pull request against `main`. This runs a real Flight using public data and can incur usage charges.
3. Look for **Deploy Blueprints** and its PR comment. The starter verifies four resources across two packages. The preview belongs to the service account. [Grant a reviewer access](docs/setup-your-repository.md#let-a-reviewer-open-the-preview) if they need to open the dashboard.
4. Close without merging to stop after the preview, or merge to publish the dashboard and share to your organization and start the daily refresh. Closing the PR triggers preview cleanup either way.

By default, preview and production use the same credentials. Only allow trusted changes to run with them. [Add staging](docs/setup-your-repository.md#add-staging-optional) to separate credentials and promote to production on a published release.

## Choose your next step

| Your goal | Where to start |
| --- | --- |
| Bring existing MotherDuck resources into Git | [Preview an import](docs/adopt-existing-resources.md#2-preview-the-import). Exported packages start disabled. Check ownership before enabling them. |
| Add Blueprints to an existing Git repository | [Generate support files separately](docs/setup-your-repository.md#add-blueprints-to-an-existing-repository) or [use the action directly](docs/github-action.md#validate-pull-requests). |
| Build a new pipeline and dashboard | Run `make new-project revenue` in your project and edit `projects/revenue/`. [Compare package layouts](docs/repository-reference.md#supported-layouts). |
| Build on the starter | [Weekly reporting](examples/pageviews-weekly-trends/README.md) · [Freshness checks](examples/data-freshness-monitor/README.md) · [Dataset Guide](examples/pageviews-guide/README.md) |
| Use a Flight from a connected repository | [Pin its GitHub folder to a commit](docs/blueprint-yml-reference.md#github-flight-sources) and [inspect Flight hours by run](docs/repository-reference.md#flight-usage). |
| Update Flights on every push, deploy the rest with Blueprints | [Sync Flights from GitHub](docs/sync-flights-from-github.md). |
| Keep Terraform in charge of the platform | [Decide which tool manages each object and grant](docs/use-with-terraform.md). |
| Fix a failed deployment | [Troubleshooting](docs/setup-your-repository.md#if-something-does-not-work) · [Check live state](docs/github-action.md#checks-before-and-after-deployment) |
| Upgrade to 0.14.0 | [Review the upgrade checklist](docs/tooling-and-schema-versioning.md#upgrade-to-0140). Existing manifests can keep `schemaVersion: 1`. |

## Working with an agent

Give the agent your project and a bounded first task. In a generated project, the operating instructions are in [`AGENTS.md`](src/md_blueprints/template_repo/AGENTS.md).

> Read AGENTS.md. Run `make validate` and `.venv/bin/md-blueprints list --json`. Trace the Wikipedia dashboard back to its source. Show which packages would run if I changed the loader, and which permissions reviewers need. Keep this read-only and offline from MotherDuck.

[Documentation index](docs/README.md) · [Manifest fields](docs/blueprint-yml-reference.md) · [CLI and workflows](docs/repository-reference.md) · [Compatibility](docs/breaking-changes.md)

This repository contains the Blueprints CLI, GitHub Action and template sources. To change the tooling itself, see [Contributing](CONTRIBUTING.md).
