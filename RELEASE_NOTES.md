## Compatibility

This release has 3 breaking changes. Each one stops a setup that would previously fail later, during the deployment, or update the wrong resource. Most projects need no changes.

- **Breaking:** [Validation rejects schedules that MotherDuck refuses or that never run][cron], such as `30-10 * * * *` and `0 0 31 2 *`. **What to do:** run `make validate`, then write ranges in ascending order and choose a day that exists in one of the months. [#215][fixes]
- **Breaking:** [Validation rejects a name shared by a resource with an `id` and one without][names], because both would update the same live resource. **What to do:** rename one, set `id` on both, or set `deploy: false` on the one that should not deploy. [#215][fixes]
- **Breaking:** [A Flight without an `id` matches only Flights that the deployment identity owns][owner]. If only someone else's Flight has the name, `plan` and `deploy` stop before any write. **What to do:** deploy with the identity that owns the Flight, or rename or delete the other Flight. [#215][fixes]

Keep `schemaVersion: 1`. On a branch, run `make cli` and preview the changes with `.venv/bin/md-blueprints upgrade --to 0.15.0`. After reviewing the diff, run

```bash
make upgrade VERSION=0.15.0
make validate
make doctor
```

Changing the generated deploy workflow selects **every package** for preview and merge. Review grants, schedules and `runOnDeploy` first. With staging, a published release promotes production. Workflows using `@v0` pick up the release automatically. See the [upgrade checklist](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.15.0/docs/tooling-and-schema-versioning.md#upgrade-to-0150) for older projects.

## Fixes

- A deployment continues when MotherDuck reports that the Flight it is creating already exists. This can happen when a slow request is retried after it succeeded. Blueprints finds the Flight that the deployment identity owns, updates it and carries on. [#215][fixes]
- An `id` or Guide reference `uuid` written in uppercase or without hyphens matches the live resource. Before, `plan` reported that it did not exist. [#215][fixes]
- YAML dates inside nested variables and Flight config render as text instead of stopping with a Python error. [#215][fixes]

## Starter and examples

Existing projects keep their own copies of these files. Compare them if you built on one.

- The starter Flight replaces the days it loads in 1 statement, so a failed run cannot remove rows without writing their replacements. An article listed twice is loaded once. [#215][fixes]
- The starter and `ncs-field-recovery` Flights retry dropped connections and read timeouts. They stop on invalid JSON config instead of falling back to the production defaults. [#215][fixes]
- `pageviews-weekly-trends` compares calendar weeks, so a skipped week is never presented as the previous one. [#215][fixes]
- `data-freshness-monitor` rejects limits that are not numbers, including `NaN`, which made a check always pass. [#215][fixes]
- The `ncs-field-recovery` Dive shows a dash when the produced share is unknown. [#215][fixes]

## Maintenance

- The local Dive preview runs on DuckDB 2.0.1, as MotherDuck does, with `@motherduck/wasm-client` 2.0.1-r.1. Existing projects can [refresh the local preview](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.15.0/docs/tooling-and-schema-versioning.md#refresh-the-local-preview). Deployed Dives are not affected. [#214][preview]
- The action installs PyYAML 6.0.4 and packaging 26.4. The local Dive preview builds with Vite 8.4.5 and `@vitejs/plugin-react` 6.3.1. [#189](https://github.com/motherduckdb/motherduck-blueprints/pull/189), [#191](https://github.com/motherduckdb/motherduck-blueprints/pull/191), [#199](https://github.com/motherduckdb/motherduck-blueprints/pull/199), [#207](https://github.com/motherduckdb/motherduck-blueprints/pull/207)
- Maintainers can create a release tag from GitHub after an approval, with the **Cut Release** workflow. [#213](https://github.com/motherduckdb/motherduck-blueprints/pull/213)

## Verification

- Regression tests cover each engine fix. The retried create is tested with a simulated error, because it cannot be triggered on demand. The local preview was built and tested, and was not opened against a live MotherDuck account. The [release workflow](https://github.com/motherduckdb/motherduck-blueprints/actions/workflows/release.yaml) checks the package and generated template before publication.

[cron]: https://github.com/motherduckdb/motherduck-blueprints/blob/v0.15.0/docs/breaking-changes.md#schedule-cron-never-runs
[names]: https://github.com/motherduckdb/motherduck-blueprints/blob/v0.15.0/docs/breaking-changes.md#name-shared-with-bound-resource
[owner]: https://github.com/motherduckdb/motherduck-blueprints/blob/v0.15.0/docs/breaking-changes.md#flight-owned-by-someone-else
[fixes]: https://github.com/motherduckdb/motherduck-blueprints/pull/215
[preview]: https://github.com/motherduckdb/motherduck-blueprints/pull/214

**Full diff:** https://github.com/motherduckdb/motherduck-blueprints/compare/v0.14.0...v0.15.0
