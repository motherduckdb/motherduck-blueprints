# Contributing

Thanks for your interest in improving MotherDuck Blueprints.

## Where to contribute

- **This repository (`motherduckdb/motherduck-blueprints`)** is the source of truth for the `md-blueprints` CLI, the GitHub Action, the docs, and the customer repository template. Open issues and pull requests here.
- **[`motherduckdb/blueprints-template`](https://github.com/motherduckdb/blueprints-template)** is generated from this repository on each release. Do not open pull requests there; changes to it are overwritten. If something in a generated repository looks wrong, the fix belongs in `src/md_blueprints/template_repo/` in this repository.

## Before opening a pull request

Run the local checks:

```bash
make setup
.venv/bin/python -m pip install -e ".[dev]"
make validate
make mock-test
make example-smoke
make journey-smoke
```

Use Python 3.11 or newer for `python -m pip_audit --skip-editable`. The development extra on Python 3.10 supports the test suite and omits the auditor because its patched cache dependency needs Python 3.11.

The smoke scripts copy working sources, including uncommitted changes, into temporary directories. Keep local-only files out of these copies through `scripts/copy_smoke_source.py`. Only a requested distribution output directory should receive build artifacts.

If your change touches a blueprint with a Dive, also run:

```bash
make preview-smoke <blueprint-name>
```

A few repository rules, enforced by review and tests:

- Update `CHANGELOG.md` in every pull request, including docs-only changes. Add entries under `Unreleased`.
- Pull requests into `main` need the CI checks to pass. If the current package version is already released, CI fails until you bump it. [MAINTAINING.md](MAINTAINING.md#versions-between-releases) lists the files to change.
- Shared assets have one source: root docs, examples, schemas, and preview files are mapped by `src/md_blueprints/asset-map.json` into built distributions. Update the map when adding assets. Customer-specific overrides and internal scaffolds live under `src/md_blueprints/template_repo/`.
- Edit reusable workflow jobs, then run `make sync-workflows`. Generated repository jobs test the current checkout. Customer workflows keep versioned references.
- Run `make package-smoke` after changing packaging or asset ownership. It builds a wheel from the source distribution and tests installed scaffolding.
- Customer-facing docs ship to generated repositories. Keep maintainer-only material, such as release engineering, in [MAINTAINING.md](MAINTAINING.md), which is not shipped.
- When changing layout, commands, target behavior, or resource semantics, update the matching public docs in the same pull request.

## Reporting issues

Use [GitHub issues](https://github.com/motherduckdb/motherduck-blueprints/issues) for bugs and feature requests. For product questions about MotherDuck itself, use the [MotherDuck Community Slack](https://slack.motherduck.com/) or [MotherDuck support](https://motherduck.com/docs/getting-started).

For security issues, see [SECURITY.md](SECURITY.md). Please do not report vulnerabilities through public issues.
