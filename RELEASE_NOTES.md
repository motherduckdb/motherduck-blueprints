## MotherDuck Blueprints 0.12.0

Find the packages in a project with `make list`, give a reviewer access to a private preview, and check that deployed permissions match the manifest. [Start a new project](https://github.com/motherduckdb/blueprints-template/generate) or follow the [upgrade checklist](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/tooling-and-schema-versioning.md#upgrade-to-0120).

## Upgrading from 0.11.4

**No manifest migration is required.** Keep `schemaVersion: 1`. On a branch in your generated project, review the [compatibility changes](#compatibility), then run

```bash
make cli
.venv/bin/md-blueprints upgrade --to 0.12.0
```

The second command previews the diff. To apply the new pins and check the project, run

```bash
make upgrade VERSION=0.12.0
make validate
make doctor
.venv/bin/md-blueprints list
```

- **Before opening the PR**, check the deployment plan, schedules, grants and `runOnDeploy` settings. Changing the generated deploy workflow selects **every package** for preview and merge. With staging enabled, the merge deploys staging and a published release promotes production.
- **If you use Dives**, inspect `.venv/bin/md-blueprints sync-preview`, save custom changes and rerun with `--write`. Build a Dive with `make preview-smoke NAME=<package>`.
- **For local export and live commands**, run `make install-deploy` to install MotherDuck CLI `v2.0.1-2026-12-238`.
- **To pick up the new documentation and Makefile shortcuts**, [compare a fresh template](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/tooling-and-schema-versioning.md#compare-template-files). A pin update leaves your README, agent instructions, examples and editor schemas untouched. Use the direct CLI if your Makefile has no `list` target.

Workflows using the floating `@v0` reference pick up this release automatically. Check local CLI pins separately. For older projects, also review [earlier breaking changes](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/breaking-changes.md).

## What's new

- [Guide sharing](https://github.com/motherduckdb/motherduck-blueprints/pull/201) supports named users and roles. Builders can share Guides they own. Omitting `grants` preserves existing named readers. `access` controls the organization grant.
- [Package discovery and examples](https://github.com/motherduckdb/motherduck-blueprints/pull/205) give users and agents a local map of manifest paths, resource keys and dependencies. Use `.venv/bin/md-blueprints list --json` in scripts. The [first deployment walkthrough](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/setup-your-repository.md) shows how to share a preview without widening production access.
- [Validation and rendering](https://github.com/motherduckdb/motherduck-blueprints/pull/203) reuse target results and use LibYAML where available. In a local 240-package benchmark, median validation time dropped from 250 to 147 ms across seven runs per version. Plans reuse each share URL within one read-only pass.
- [Access diagnostics](https://github.com/motherduckdb/motherduck-blueprints/pull/204) warn about missing grants on restricted shares and distinguish preflight failures from failures after writes. [Isolated smoke tests](https://github.com/motherduckdb/motherduck-blueprints/pull/202) preserve local caches and build outputs.

## Compatibility

- **[Managed access verification](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/breaking-changes.md#verify-managed-access)** can now fail on missing grants, unexpected authoritative grants, different Guide access or share filters, and unreadable managed settings. A failed postcheck leaves applied changes in place. Inspect `make plan` on the same target before retrying.
- **[Preview builds](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/breaking-changes.md#preview-build-without-credentials)** exclude Vite environment values after refreshing support files. Use the development server for live access. If an earlier static build containing a token was shared, revoke the exposed token.
- **[Dependency audits](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.12.0/docs/breaking-changes.md#development-audit-python-version)** require Python 3.11+ for the patched cache dependency. The CLI, deployments and tests continue to support Python 3.10.

**Full diff:** https://github.com/motherduckdb/motherduck-blueprints/compare/v0.11.4...v0.12.0
