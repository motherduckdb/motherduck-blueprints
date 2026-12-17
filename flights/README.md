# Flights

Use one package per independently managed pipeline. By default, `blueprint.yml` points at Python source and a requirements file inside the package. Alternatively, declare a [native Flight folder at a GitHub commit](../docs/blueprint-yml-reference.md#github-flight-sources). Inspect [recorded run usage](../docs/repository-reference.md#flight-usage) separately from deployment. `make new-flight NAME` creates the directory when needed. The starter source opens only its own database with `md:<database>?attach_mode=single`, which starts faster than attaching the whole workspace, and falls back to `md:` on the first run, before the database exists. A Flight that reads another database attaches it with `ATTACH 'md:<name>'`.

Working Flights to copy from: the [Wikipedia load](wikipedia-pageviews-ingest/), a [SQL transformation](../examples/pageviews-weekly-trends/README.md), and an [hourly data monitor](../examples/data-freshness-monitor/README.md).

For an existing Flight, [export and review its baseline](../docs/adopt-existing-resources.md) first. Use the importer to bind its UUID and owner. Unbound manifests still match the exact remote name; bound manifests can rename the original object. Preview schedules are disabled, but imported source may still write to production; do not enable `runOnDeploy` before auditing source and config.
