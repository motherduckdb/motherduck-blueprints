## Highlights

- Deploy a [native Flight folder from GitHub](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.13.0/docs/blueprint-yml-reference.md#github-flight-sources) at a reviewed commit and inspect [Flight hours by run](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.13.0/docs/repository-reference.md#flight-usage). Existing local Flights keep their deployment behavior. [Changes][diff]

## Features

- Pin a repository, folder and full commit SHA under `github`. Plan checks MotherDuck GitHub App access. MotherDuck reads the folder during deployment and may post a GitHub check. Config and schedule imports are off by default. Previews never import schedules. Verification checks the live commit. [Flight changes][diff]
- Run `.venv/bin/md-blueprints flight-usage --days 7 --json` for a read-only report. Only the report needs query history permission. Usage can lag behind run status. [CLI changes][diff]

## Bug Fixes

- A missing owned-share row can no longer pass as a confirmed filter reset. [Filter checks][diff]
- CLI installation recognizes equivalent paths to the same executable, including redundant directory separators. [Installer changes][diff]

## Maintenance

- Plans reflect that new Dives start private in every organization. Existing grants are unaffected. Export reports identify the GitHub origin of a Flight version when available. Imported packages remain disabled. [Plan and import changes][diff]

## Tooling and Release

- Blueprints 0.13.0 pins MotherDuck CLI `v2.0.1-2026-12-350`. Use Python 3.11 or newer in Actions for the new Flight features. [Version and action changes][diff]

## Compatibility

- [Share filter checks](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.13.0/docs/breaking-changes.md#missing-share-filter-row) can now fail verification when the owning identity cannot confirm a reset. Check the live share before redeploying. [Changes][diff]
- [Plan and export output](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.13.0/docs/breaking-changes.md#flight-and-dive-reporting) includes revised Dive notes and optional `sourceOrigin.github`. Check strict report parsers. [Changes][diff]

Keep `schemaVersion: 1`. On a branch, run `make cli` and preview the changes with `.venv/bin/md-blueprints upgrade --to 0.13.0`. After reviewing the diff, run

```bash
make upgrade VERSION=0.13.0
make validate
make doctor
make install-deploy
```

Changing the generated deploy workflow selects **every package** for preview and merge. Review grants, schedules and `runOnDeploy` first. With staging, a published release promotes production. Workflows using `@v0` pick up the release automatically. See the [upgrade checklist](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.13.0/docs/tooling-and-schema-versioning.md#upgrade-to-0130) for editor schemas and older projects.

## Verification

- [Regression tests][diff] exercise GitHub sync, preview cleanup, origin checks, export and usage with simulated resources. The [release workflow](https://github.com/motherduckdb/motherduck-blueprints/actions/workflows/release.yaml) checks the package and generated template before publication.

[diff]: https://github.com/motherduckdb/motherduck-blueprints/compare/v0.12.0...v0.13.0

**Full diff:** https://github.com/motherduckdb/motherduck-blueprints/compare/v0.12.0...v0.13.0
