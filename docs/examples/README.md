# Examples

Each example is a working package built on public data. None needs a credential for an outside system. The Wikipedia starter is active in a new repository. The other packages live under `examples/`, which Blueprints does not discover until you copy a package into its typed root.

## Before you start

Run the commands in your project with Git, Make and Python 3.10+. Make installs the pinned CLI on first use. To build Dives, install Node.js 22.12+ and npm. `make validate`, `make render-preview`, and `make preview-smoke` are local checks. A preview or production deployment can incur MotherDuck usage charges. Preview shares are private, and preview Dives grant nobody by default.

## Choose by what you are building

| You want to | Start from | It shows |
| --- | --- | --- |
| Load data from an API on a schedule | [Wikipedia pageviews](wikipedia-pageviews.md) (`flights/wikipedia-pageviews-ingest`) | Incremental load, retries, a published share |
| Put a dashboard on data another package owns | [Wikipedia pageviews](wikipedia-pageviews.md) (`dives/wikipedia-pageviews`) | A Dive that reads a producer through an input |
| Build reporting tables with SQL | [Pageviews weekly trends](../../examples/pageviews-weekly-trends/README.md) | A transformation Flight that reads one database and rebuilds another, plus its Dive |
| Know when data is stale or missing | [Data freshness monitor](../../examples/data-freshness-monitor/README.md) | Hourly checks, a results table, failed runs, optional webhook alerts |
| Give agents and analysts context about a dataset | [Pageviews Guide](../../examples/pageviews-guide/README.md) | A Guide with catalog, Flight, and Dive references |
| Ship a pipeline, share, and dashboard as one unit | [NCS field recovery](ncs-field-recovery.md) | A `projects/` package with one lifecycle |

## How the examples fit together

The starter and three of the examples form one small data platform. Arrows are declared `inputs` or references, which is how Blueprints knows the deployment order.

```mermaid
flowchart LR
  api([Wikimedia API]) --> ingest[wikipedia-pageviews-ingest<br/>Flight + share]
  ingest --> dash[wikipedia-pageviews<br/>Dive]
  ingest --> trends[pageviews-weekly-trends<br/>Flight + share + Dive]
  ingest --> monitor[data-freshness-monitor<br/>Flight + share]
  guide[pageviews-guide<br/>Guide] -. describes .-> ingest
  guide -. describes .-> dash
```

If you enable all three extensions, a change to the ingest selects the whole graph. A PR changing only weekly trends previews that project and its ingest dependency. The dashboard, monitor and Guide stay out. On a stable target, a trends-only change uses the existing ingest output.

## Enable an example

Run one block. It creates any missing parent directory and checks your existing copy if the destination is already present. A copy under a package root becomes eligible for deployment as soon as you commit it to a PR.

Weekly reporting needs the active Wikipedia ingest package:

```bash
(
  set -e
  if [ -e projects/pageviews-weekly-trends ] || [ -L projects/pageviews-weekly-trends ]; then
    echo "projects/pageviews-weekly-trends already exists. Using that copy."
  else
    mkdir -p projects
    cp -R examples/pageviews-weekly-trends projects/pageviews-weekly-trends
  fi
  make validate
  make render-preview pageviews-weekly-trends
  make preview-smoke pageviews-weekly-trends
)
```

The freshness monitor also needs the active Wikipedia ingest package:

```bash
(
  set -e
  if [ -e flights/data-freshness-monitor ] || [ -L flights/data-freshness-monitor ]; then
    echo "flights/data-freshness-monitor already exists. Using that copy."
  else
    mkdir -p flights
    cp -R examples/data-freshness-monitor flights/data-freshness-monitor
  fi
  make validate
  make render-preview data-freshness-monitor
)
```

The Guide needs both active Wikipedia starter packages:

```bash
(
  set -e
  if [ -e guides/pageviews-guide ] || [ -L guides/pageviews-guide ]; then
    echo "guides/pageviews-guide already exists. Using that copy."
  else
    mkdir -p guides
    cp -R examples/pageviews-guide guides/pageviews-guide
  fi
  make validate
  make render-preview pageviews-guide
)
```

The NCS project is standalone:

```bash
(
  set -e
  if [ -e projects/ncs-field-recovery ] || [ -L projects/ncs-field-recovery ]; then
    echo "projects/ncs-field-recovery already exists. Using that copy."
  else
    mkdir -p projects
    cp -R examples/ncs-field-recovery projects/ncs-field-recovery
  fi
  make validate
  make render-preview ncs-field-recovery
  make preview-smoke ncs-field-recovery
)
```

Each example README lists its inputs, permissions, side effects, and changes needed for your own data. Review the diff, including schedule, audience and `runOnDeploy`, before opening a PR.

## Check the result

- `make list` shows the copied package and its direct dependencies. In an upgraded repository, use `.venv/bin/md-blueprints list` if the Makefile lacks the shortcut.
- `make render-preview` shows a branch-specific name and no active preview schedule. A Flight with `runOnDeploy: true` still runs during deployment.
- A successful `make preview-smoke` compiles the dashboard without checking live data. [Give reviewers access to both the Dive and share](../setup-your-repository.md#let-a-reviewer-open-the-preview) if needed.

The example Dives grant organization access in production. Review the audience before replacing public data with your own. Keep secret values out of Flight configuration. For webhook alerts, use the [monitor's Flight secret](../../examples/data-freshness-monitor/README.md#send-alerts).
