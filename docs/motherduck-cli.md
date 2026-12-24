# Work with the MotherDuck CLI

Use the native CLI to inspect an account or work on an individual resource. Use Blueprints to export resources into a managed repository and deploy the repository's targets together.

## Export an existing account into code

From your Blueprints repository:

```bash
make install-deploy
motherduck login
motherduck status
make export
make validate
```

Open a new terminal after installation if the `motherduck` command is not on your PATH. For automation, supply `MOTHERDUCK_TOKEN` through your secret manager instead of logging in.

`make export` reads every visible Flight, Dive, and Guide, follows all catalog pages, and writes disabled packages. It preserves IDs, owners, exact source versions, settings, references, and a Flight's run chart as `chart.mmd`. Existing packages are kept. Use `make export TARGET=staging` for a configured staging target. See [adoption](adopt-existing-resources.md) for a dry run and the review required before activation.

“All” covers these three resource types visible to the identity. It does not copy database contents, secret values, shares, roles, or grants. This is a code export, not an account backup or ownership transfer.

## Inspect one resource

```bash
motherduck flight list --all --output json
motherduck dive list --all --output json
motherduck guide list --all --output json
```

Each list defaults to one page of 100 results. Use `--limit` and `--offset` to page manually. `--all` broadens visibility, but does not remove pagination. `dive list --all` adds the Dives shared with the identity through a `read` grant to it, one of its roles, or the organization. `flight list --all` lists every Flight in the organization for an admin and only the identity's own Flights for anyone else; a `run` grant does not make a Flight appear.

Pull a selected UUID into a fresh directory under the ignored `.imports/` directory:

```bash
motherduck flight pull FLIGHT_UUID --dir .imports/flight --output json
motherduck dive pull DIVE_UUID --dir .imports/dive --output json
motherduck guide pull GUIDE_UUID --dir .imports/guide --output json
```

Pull overwrites local files. Use `--version` to select a version. The native metadata files are useful for local authoring but omit adoption information such as owner identity and paused schedule state. Blueprints exports through `motherduck query` to retain that information.

The [published CLI index](https://api.motherduck.com/cli_versions) identifies the tested CLI as `v2.0.1-2026-12-537`. It uses the same source commit as MotherDuck production `v2.0.1-2026-12-565`. [GitHub Flight sync](blueprint-yml-reference.md#github-flight-sources) and [per-run usage](repository-reference.md#flight-usage) use the new SQL functions. Older extensions, including the action's Python 3.10 fallback, lack these capabilities. Local Flight manifests continue to work on those clients.

## Command map

Checked against the `v2.0.1-2026-12-537` help on 2026-12-23. Run `motherduck <group> <command> --help` for current flags and examples.

| Area | Commands | Use |
| --- | --- | --- |
| Authentication | `login`, `logout`, `status` | Browser or headless sign-in, removing saved credentials, checking identity. |
| Account setup | `new`, `new claim` | Create an account or claim an unclaimed organization. Existing-account export does not need these. |
| SQL | `query` | SQL text or `--file`, with table, JSON, or CSV output and a query timeout. |
| Installation | `upgrade` | Update the local native CLI. |
| Dive authoring | `dive guide`, `dive init`, `dive watch` | Read the runtime guide, scaffold locally, and preview with reload. |
| Dive operations | `dive list`, `dive list-versions`, `dive pull`, `dive push`, `dive delete` | Inspect, fetch, publish a new version, or delete a Dive. The CLI has no sharing command; a package's [`grants`](blueprint-yml-reference.md#dives) or `GRANT READ ON DIVE` through `query` decides who can open a Dive. `dive --help` shows the SQL and states that a Dive's grants do not share the data it reads or the Flights it runs. `dive push` does not change who can open a Dive. |
| Flight authoring | `flight guide`, `flight init` | Read the runtime guide and scaffold locally. `guide --explainer` describes the run chart and its log lines, and `init --chart` also writes a starter `chart.mmd`. |
| Flight operations | `flight list`, `flight list-versions`, `flight pull`, `flight push`, `flight delete` | Inspect, fetch, publish, or delete a Flight. `push --instance-type` sets the runner size. `push` sends `chart.mmd` when it exists, and `pull` writes it. `list` and `pull` show a Flight's GitHub link, and `list-versions` and `pull` show the commit a version was read from. `push` cannot change what an active link syncs. |
| Flight GitHub links | `github list-installations`, `github flight create`, `github flight link`, `github flight status`, `github flight sync`, `github flight pause`, `github flight resume`, `github flight unlink` | List the repositories MotherDuck can read, create a Flight from a folder, and manage a link that updates the Flight on every push. `create` links the Flight unless you pass `--no-link`. Blueprints does not deploy a Flight with an active link. [Sync Flights from GitHub](sync-flights-from-github.md) shows how to use a link next to Blueprints. |
| Flight runs | `flight run`, `flight cancel`, `flight get-run`, `flight list-runs`, `flight logs`, `flight explain` | Start, cancel, inspect, and diagnose runs. `cancel` works on the identity's own Flights and, for holders of `flights.cancel_others` (admins by default), on any run in the organization. `get-run --run <n>` shows one run's status, version, and config. `logs` prints the last 100 lines; use `--tail`, `--head`, and `--offset` for more. `explain` shows each step of a run for a Flight with a chart. `list-runs`, `logs`, and `explain` are for the Flight's owner and organization admins; someone with only a `run` grant can `get-run` the runs they started. |
| Flight secrets | `flight create-secret`, `flight list-secrets`, `flight delete-secret` | Manage runtime secrets. Listing exposes names and structure, not values. |
| Guides | `guide init`, `guide list`, `guide list-versions`, `guide pull`, `guide push`, `guide delete` | A new Guide starts private. On push, `--access organization` shares it with everyone and `--access user` removes that organization grant. Omitting the flag keeps the current setting. Both flags preserve user and role grants. Use `motherduck guide --help` for the SQL or manage named readers through the [Guide manifest](blueprint-yml-reference.md#guides). |

`dive watch` in CLI `v1.5.5` builds shows a blank preview, because its dev server still sends cross-origin isolation headers that production Dives dropped. The CLI Blueprints installs no longer sends them. For a repository package, `make preview NAME=<blueprint-name>` uses the mounts in the local source’s `REQUIRED_DATABASES`. Deployed Dives use the target’s rendered `requiredResources`. [Check which share you are viewing](setup-your-repository.md#work-locally-optional).

Read `dive guide` or `flight guide` before authoring source. `init` writes local files. `push`, run controls, deletes, and secret changes mutate MotherDuck. After adopting a package, make managed changes through its repository workflow so its identity checks and target policies apply.

## CI and compatibility

The Blueprints action uses the native CLI for import. Deployment, planning, verification, and cleanup use the Python runtime to avoid starting a CLI process for each SQL call. The repository CI also tests the real CLI's local commands without credentials. Blueprints supplies SQL through private temporary files and decodes `query --output json`, which emits one JSON array per result-producing statement and no array for DDL. Blueprints consumes every result and rejects malformed output. Resource commands use a `success` envelope instead. Failed or malformed responses fail the operation, with no retry through another backend.

Environment tokens stay in the process environment. CI uses an isolated `MOTHERDUCK_HOME` under the runner's temporary directory. All CI live operations require the target token. Local import alone can use a saved CLI login when the target uses the default token variable.

Local Blueprints commands automatically prefer the native CLI when available. The existing Python runtime remains a compatibility fallback when it is absent. Set `MD_BLUEPRINTS_SQL_BACKEND=duckdb` to select that backend explicitly after installing `md-blueprints[deploy]`. CI import and `make export` explicitly select the native CLI. Other CI live operations select the Python backend.

The native CLI embeds DuckDB 2.0.1 since `v2.0.1-2026-12-68`, and so does the Python backend that the action installs. Both are 1.5.6 or newer, so imports through the CLI record a Flight's instance size and either backend can deploy `instanceType`. CLI builds before `v1.5.6-2026-10-169` embed DuckDB 1.5.5 and cannot. The native version is managed inside the Blueprints release. `make install-deploy` installs that tested version. `motherduck upgrade` can update your local installation independently.

MotherDuck accepts DuckDB 1.4 and newer clients, except DuckDB 2.0.0, which cannot connect. The `deploy` extra accepts DuckDB 1.4 to 2.0.1 and excludes 2.0.0. The action's Python backend, the starter Flight, the scaffolds, and the examples pin DuckDB 2.0.1. DuckDB 2.0.1 needs Python 3.11 or newer, so the action installs DuckDB 1.5.6 when its `python-version` input is 3.10; the default is 3.11. A Flight can keep `duckdb==1.5.6`, which MotherDuck still supports, and `make validate` warns about a Flight that pins 2.0.0. If a Flight query fails with `Failed to bind column reference` on 2.0.1, see the [troubleshooting table](setup-your-repository.md).

Blueprints checks the certificates of its own HTTPS requests (the CLI installer download, the GitHub release check, and the MotherDuck users API) against the `certifi` bundle, not the Python installation's certificate store. If your network inspects TLS with its own certificate authority, set `SSL_CERT_FILE` to a PEM bundle that includes it. A path that does not exist is ignored.

See the official [CLI overview](https://motherduck.com/docs/getting-started/interfaces/motherduck-cli/), [installation guide](https://motherduck.com/docs/getting-started/interfaces/motherduck-cli/install/), and [command reference](https://motherduck.com/docs/sql-reference/motherduck-cli/).

Each statement sent through the native CLI stops after 900 seconds, so a lost connection cannot hold a job indefinitely. Set `MD_BLUEPRINTS_QUERY_TIMEOUT_SECONDS` to another number of seconds, or to `0` for no limit. A stopped statement that writes may still have been applied, so run `plan` before retrying.
