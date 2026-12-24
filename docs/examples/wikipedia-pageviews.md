# Wikipedia Pageviews Example

This is the starter that a new repository deploys. A Flight loads public Wikimedia data every day and publishes it as a share. A Dive in a separate package reads that share.

## Before you start

The starter already contains both packages. It needs Git, Make, Python 3.10 or newer, and Node.js 22.12 or newer for the local Dive build. The Flight calls the public Wikimedia API and needs no external credential. A live deployment creates MotherDuck resources and can incur usage charges.

```mermaid
flowchart LR
  api(["Wikimedia Pageviews API"]) --> flight["pageviews_loader<br/>Flight, daily 06:17 UTC"]
  subgraph producer["flights/wikipedia-pageviews-ingest"]
    flight --> db[("wikipedia_pageviews")]
    db --> share["Share<br/>output: pageviews"]
  end
  subgraph consumer["dives/wikipedia-pageviews"]
    dive["pageviews<br/>Dive"]
  end
  share -->|input: pageviews| dive
```

The two packages show cross-blueprint composition:

```text
flights/wikipedia-pageviews-ingest/
  blueprint.yml
  src/flight.py
dives/wikipedia-pageviews/
  blueprint.yml
  src/dive.tsx
```

## Contract

The producer loads Wikimedia data, publishes the `wikipedia_pageviews` share, and exports it as `pageviews`:

```yaml
outputs:
  pageviews:
    share: pageviews
```

The Dive consumes that stable output without owning or duplicating the ingestion pipeline:

```yaml
inputs:
  pageviews:
    blueprint: wikipedia-pageviews-ingest
    output: pageviews

resources:
  dives:
    pageviews:
      requiredResources:
        - input: pageviews
          alias: wikipedia_pageviews
```

## What It Deploys

The producer package deploys the Flight and share. The consumer package deploys the Dive with `ready` status in production and `draft` status in preview.

The Flight creates or updates:

- database: `wikipedia_pageviews`
- schema: `main`
- table: `main.pageviews_daily`
- view: `main.pageviews_article_summary`
- share: `wikipedia_pageviews`

The Dive queries that output through the `wikipedia_pageviews` alias. After each load, the Flight runs `UPDATE SHARE` so consumers read the latest snapshot.

The public data comes from Wikimedia's Pageviews API. The defaults load `DuckDB`, `MotherDuck`, and `Wikipedia` for the last 30 complete days.

## Deployment Behavior

Both packages are discovered recursively by `motherduck.yml`. On preview, selecting either package expands to both packages in this two-node graph. The branch-scoped Flight runs, its share becomes available, and the Dive deploys against that preview output as `draft`. In a stable target, selecting the producer also redeploys the downstream Dive. Selecting only the Dive uses the existing producer output.

For branch `feature/mock-test`, the share and database render as:

```text
wikipedia_pageviews_preview_feature_mock_test
```

If staging is configured, the staging share renders as `wikipedia_pageviews_staging` while its database remains `wikipedia_pageviews`. A published release deploys the unsuffixed production share.

Cleanup reverses dependencies: it removes the Dive before the Flight, share, and preview database.

Production makes the share and Dive available to the organization. Preview shares are restricted and hidden, and the preview Dive grants nobody. [Give reviewers access to the Dive and the share](../setup-your-repository.md#let-a-reviewer-open-the-preview) before sending a link.

## Build on it

The other examples extend this dataset. Each one declares the same `pageviews` input:

- [Pageviews weekly trends](../../examples/pageviews-weekly-trends/README.md) rebuilds weekly reporting tables with SQL.
- [Data freshness monitor](../../examples/data-freshness-monitor/README.md) checks hourly that the table is fresh.
- [Pageviews Guide](../../examples/pageviews-guide/README.md) documents the table for agents and analysts.

## Local Checks

```bash
make validate
make render-preview wikipedia-pageviews
make preview-smoke wikipedia-pageviews
```

Expected local results are a successful validation, a preview render with `wikipedia_pageviews_preview_feature_local`, and a successful Vite build. These commands do not contact MotherDuck. `make preview` is different because it starts a live local preview and needs `VITE_MOTHERDUCK_TOKEN` in `.dive-preview/.env`.
