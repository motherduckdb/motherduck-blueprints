## Highlights

- MotherDuck can now [link a Flight to a GitHub branch or tag](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/blueprint-yml-reference.md#flights-linked-to-github) and update it on every push. Blueprints detects an active link and stops before writing anything. [#210][sync]
- A new guide shows how to [sync Flights from GitHub and deploy Dives, shares, Guides and roles with Blueprints](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/sync-flights-from-github.md) from the same repository. [#211][guide]

## Features

- `plan` and `deploy` report the linked folder and state, and name the setting or command that resolves the conflict. A paused link adds a plan note. `verify` does not fail on a link alone. [#210][sync], [#211][guide]
- Exports of a linked Flight record the link under `githubLink` in the report and `import.json`, with a warning. Imported packages remain disabled. [#210][sync]

## Maintenance

- The local Dive preview moves `es-toolkit` to 1.54.0 for [GHSA-mc5p-3gj7-h877](https://github.com/advisories/GHSA-mc5p-3gj7-h877). Existing projects can [refresh the local preview](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/tooling-and-schema-versioning.md#refresh-the-local-preview). [#210][sync]
- The [CLI command map](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/motherduck-cli.md#command-map) covers the new `motherduck github` commands. [#210][sync]

## Tooling and Release

- Blueprints 0.14.0 syncs with MotherDuck release `v2.0.1-2026-12-565` and pins MotherDuck CLI `v2.0.1-2026-12-537`. [#210][sync]

## Compatibility

- **Breaking:** [`plan` and `deploy` stop for a Flight with an active GitHub link](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/breaking-changes.md#flight-github-link). To keep GitHub as the source, set `deploy: false` under the linked target, such as `targets.prod`. To deploy from Blueprints, unlink the Flight. Strict report parsers must also allow the optional `githubLink` field. [#210][sync]

Keep `schemaVersion: 1`. On a branch, run `make cli` and preview the changes with `.venv/bin/md-blueprints upgrade --to 0.14.0`. After reviewing the diff, run

```bash
make upgrade VERSION=0.14.0
make validate
make doctor
make install-deploy
```

Changing the generated deploy workflow selects **every package** for preview and merge. Review grants, schedules and `runOnDeploy` first. With staging, a published release promotes production. Workflows using `@v0` pick up the release automatically. See the [upgrade checklist](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/tooling-and-schema-versioning.md#upgrade-to-0140) for older projects.

## Verification

- Regression tests cover active and paused links, exports, and the Blueprints steps of the new guide with simulated resources. Linking a real Flight was not part of these tests. The [release workflow](https://github.com/motherduckdb/motherduck-blueprints/actions/workflows/release.yaml) checks the package and generated template before publication.

[sync]: https://github.com/motherduckdb/motherduck-blueprints/pull/210
[guide]: https://github.com/motherduckdb/motherduck-blueprints/pull/211

**Full diff:** https://github.com/motherduckdb/motherduck-blueprints/compare/v0.13.0...v0.14.0
