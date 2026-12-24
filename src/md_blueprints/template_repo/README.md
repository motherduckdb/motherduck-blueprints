# Your MotherDuck project

This project turns public Wikipedia pageviews into a daily dashboard. Edit a pipeline or dashboard in Git, review the result on a branch, and merge to deploy it. If you are on the template page, [create your own repository](https://github.com/motherduckdb/blueprints-template/generate) first.

**Already running Flights, Dives or Guides?** Start with [importing existing resources](docs/adopt-existing-resources.md) before you enable deployments. The Wikipedia packages below are active by default.

## Find the files to edit

| To change | Open |
| --- | --- |
| Which articles to load, how many days to fetch or when to refresh | [Flight settings](flights/wikipedia-pageviews-ingest/blueprint.yml) |
| The Python loader and tables it publishes | [Flight source](flights/wikipedia-pageviews-ingest/src/flight.py) |
| Which share the dashboard reads and who can open it | [Dive settings](dives/wikipedia-pageviews/blueprint.yml) |
| The dashboard queries and charts | [Dive source](dives/wikipedia-pageviews/src/dive.tsx) |
| Which packages run and which GitHub Environments they use | [Project settings](motherduck.yml) |

The Flight publishes a share. The Dive reads that share through the `pageviews` input. Changing the Flight selects both packages. A production change to the Dive alone uses the existing share. [See how the packages connect](docs/examples/wikipedia-pageviews.md).

## Check your copy locally

With Git, Make and Python 3.10+ installed, run these commands from the repository root. Make installs the pinned CLI in `.venv/` on first use. You can skip local setup for a GitHub-only walkthrough.

```bash
make list
make validate
make render-preview wikipedia-pageviews
```

A fresh copy lists two packages. Validation checks every manifest. The rendered JSON shows both packages and the branch-specific name `wikipedia_pageviews_preview_feature_local`. These commands need no MotherDuck credentials.

To build the dashboard without connecting to MotherDuck, install Node.js 22.12+ and npm, then run

```bash
make preview-smoke wikipedia-pageviews
```

A successful build writes `.dive-preview/dist/index.html`. [Live local preview](docs/setup-your-repository.md#work-locally-optional) needs access to a real share.

## Deploy the example

1. [Check prerequisites](docs/setup-your-repository.md#before-you-start). In GitHub, create **Settings → Environments → motherduck-production** and add a service account's read/write token as the environment secret `MOTHERDUCK_TOKEN`. Keep it out of Git.
2. On a new branch, edit the top-level `description` in [the Flight manifest](flights/wikipedia-pageviews-ingest/blueprint.yml). Open a pull request against `main`. The workflow runs a real Flight in MotherDuck and can incur usage charges.
3. Check the **Deploy Blueprints** summary and PR comment. Expect four verified resources across two packages. The preview links require access. [Give a reviewer access to the Dive and share](docs/setup-your-repository.md#let-a-reviewer-open-the-preview) if needed.
4. **To try only the preview**, close the PR without merging. **To go live**, merge it. The default setup publishes the share and dashboard to your organization and schedules a daily refresh. Closing the PR triggers preview cleanup in either case.

The default preview uses production credentials. Review code before letting it run. [Configure staging](docs/setup-your-repository.md#add-staging-optional) for separate credentials and release-based promotion. Removing a package from Git leaves live resources and schedules in place. [Retire the starter safely](docs/setup-your-repository.md#remove-the-example).

## Make it yours

To start a separate pipeline and dashboard that ship together, run

```bash
make new-project revenue
make validate
```

Edit `projects/revenue/` before opening a PR. The scaffold runs sample code on deploy and shares its production dashboard with the organization. Choose a different name if `revenue` is taken. For other patterns, [choose one optional example](docs/examples/README.md) or run `make help`.

**Using an agent?** Ask it to read [AGENTS.md](AGENTS.md), inspect `.venv/bin/md-blueprints list --json`, and explain the proposed changes to schedules, data and access before editing. [Write a Guide](docs/guides-as-code.md) to give it more context about your data.

[Find a task](docs/README.md) · [Manifest reference](docs/blueprint-yml-reference.md) · [Troubleshooting](docs/setup-your-repository.md#if-something-does-not-work) · [Upgrade safely](docs/tooling-and-schema-versioning.md)
