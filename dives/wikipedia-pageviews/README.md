# Wikipedia Pageviews

The starter dashboard. It reads the share that `wikipedia-pageviews-ingest` publishes and shows totals per article, daily views over time, and the last seven days.

Use it as the pattern for a dashboard on data that another package owns.

## Before you copy it

The Dive reads the `pageviews` output from `wikipedia-pageviews-ingest`. Keep that producer active and deploy it before expecting data. Production grants the Dive to the organization. Preview access starts private. [Grant reviewers access to both the Dive and the share](../../docs/setup-your-repository.md#let-a-reviewer-open-the-preview).

## How it gets its data

`blueprint.yml` declares the producer's output as an input and mounts it under an alias:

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

`src/dive.tsx` then queries `wikipedia_pageviews.main.<table>`. The alias stays the same in previews and production. Blueprints points it at the right share.

## Patterns to reuse

- **Query the alias, never a database name.** The same source works in a preview, in staging, and in production.
- **Aggregate in SQL.** Each `useSQLQuery` returns the rows the chart needs, already grouped.
- **Handle loading, errors, and empty results.** The first preview may render before the first load finishes. Show a placeholder while a query `isPending`. When the SQL changes, the previous rows stay on screen and `isFetching` is true until the new rows arrive.
- **Import only what production provides.** `@motherduck/react-sql-query`, React, d3, lucide-react, and recharts. `make preview-smoke` fails on anything else.

## Work on it

Edit `src/dive.tsx` for the dashboard and `blueprint.yml` for mounts and metadata. From the repository root:

```bash
(
  set -e
  if [ ! -d flights/wikipedia-pageviews-ingest ]; then
    echo "flights/wikipedia-pageviews-ingest is required. Add the starter Flight first."
  elif [ ! -d dives/wikipedia-pageviews ]; then
    echo "dives/wikipedia-pageviews is missing from this starter repository."
  else
    make validate
    make render-preview wikipedia-pageviews
    make preview-smoke wikipedia-pageviews
  fi
)
```

For a [live local preview](../../docs/setup-your-repository.md#work-locally-optional), run `make setup`, set `VITE_MOTHERDUCK_TOKEN` in `.dive-preview/.env` and run `make preview NAME=wikipedia-pageviews`. Your identity needs the stable share named by the source.

A preview deploys the producer too, so the preview Dive has data. In production, a dashboard-only change uses the existing share and does not rerun the Flight. Change or select the Flight package for the first deployment.

For an existing dashboard, follow [adoption](../../docs/adopt-existing-resources.md). Preserve mount aliases and the exact title, and verify the planned UUID before updating it.
