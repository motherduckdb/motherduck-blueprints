# Wikipedia Pageviews Guide

A Guide package. It deploys Markdown that tells agents and collaborators how to query the dataset that `wikipedia-pageviews-ingest` loads: the grain of each table, what the columns mean, the rules that prevent wrong answers, and query patterns to copy.

## Before you copy it

The Guide references both the ingest Flight and the starter Dive. Keep those packages active, or edit the references and catalog inputs before validation. The Guide starts private with `access: user`. Only the deploying owner can read it until you add named grants or change access to `organization`.

An agent connected to MotherDuck, for example through the MotherDuck MCP server, finds the Guide when it looks up the table, the Flight, or the Dive, because the manifest references all three.

```mermaid
flowchart LR
  guide[guide.md] -->|deploy| g[Guide<br/>data-sources/wikipedia-pageviews]
  g -. references .-> table[(pageviews_daily)]
  g -. references .-> flight[wikipedia-pageviews Flight]
  g -. references .-> dive[Wikipedia Pageviews Dive]
  agent[Agent or analyst] -->|asks about the data| g
```

## Files

- `blueprint.yml`: title, topic, access, and the references.
- `guide.md`: the content.

## Patterns to reuse

- **One Guide per dataset, under `data-sources/`.** Describe the source, the refresh, the grain of each table, the columns, and the caveats.
- **Write rules, not prose.** State what double-counts, what is missing, and which filter is required. An agent follows explicit rules.
- **Include queries that run.** Use the alias that readers attach the share under.
- **Reference what the Guide describes.** Catalog references point at tables and views. Flight and Dive references point at resources in other packages.
- **Cite sources in the repository.** The last section names the files a reviewer can check the Guide against.
- **Start private.** A new Guide with `access: user` and no named grants starts private. Once reviewed, use `grants` for named readers or `access: organization` for everyone. Builders can share Guides they own.
- **Review it like code.** A pull request deploys a preview Guide under a branch-scoped topic, and a new version is appended only when the content or references change.

## Enable the example

The example needs the `wikipedia-pageviews-ingest` and `wikipedia-pageviews` starter packages.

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

To write Guides for your own data, run `make guides` and follow [Guides as code](../../docs/guides-as-code.md). Keep a Guide private while reviewing it. A Guide deploy changes the live Guide version and can make referenced catalog metadata visible to its readers.
