# blueprint.yml Reference

A `blueprint.yml` describes one independently deployable package. Runtime validation uses the schema packaged with `md-blueprints`; `schemas/v1/` is the editor-facing mirror.

## File Shape

```yaml
schemaVersion: 1
name: wikipedia-pageviews
title: Wikipedia Pageviews
description: A dashboard backed by a declared producer output.

inputs:
  pageviews:
    blueprint: wikipedia-pageviews-ingest
    output: pageviews

resources:
  dives:
    dashboard:
      title: Wikipedia Pageviews
      source: src/dive.tsx
      requiredResources:
        - input: pageviews
          alias: wikipedia_pageviews
      grants:
        organization: true
      targets:
        preview:
          title: Wikipedia Pageviews:${target.branch} (Preview)
          grants:
            organization: false
```

This example replaces the starter Dive manifest and requires its existing source and producer. It shares the production dashboard with your organization. The preview title follows the branch and the preview grants no new organization access.

Required top-level fields are `schemaVersion`, `name`, `title`, and `resources`. Optional fields are `description`, `variables`, `targets`, `inputs`, and `outputs`. A top-level `targets.<target>` entry accepts only `variables`; any other field fails validation.

`name` must match `^[a-z0-9][a-z0-9-]*$`. In canonical typed roots, it must also equal the package's immediate parent directory.

## Typed Roots

| Root | Permitted resource groups |
| --- | --- |
| `flights/` | `flights` plus supporting `shares`; top-level inputs and outputs are allowed |
| `dives/` | `dives`; top-level inputs are allowed |
| `guides/` | `guides` or compatibility `context`; top-level inputs are allowed |
| `roles/` | `roles` |
| `projects/` | Any resource combination |
| `blueprints/` or custom roots | Compatibility behavior; any resource combination |

Typed packages may declare multiple resources of their permitted type. Recursive organization is allowed.

All `source` and `requirements` paths must stay inside the package, including after symlink resolution.

## Rendering

Manifests are YAML. Anchors, aliases, and `<<` merge keys are supported; a key written twice in one mapping is an error. Template references are written `${name}`, not `{{ name }}`.

Strings can contain `${path.to.value}`. Escape a literal placeholder as `\${path.to.value}`. A `${` without its closing `}` fails validation. Booleans, empty values, and lists in variables render as JSON text (`true`, an empty string, `["a", "b"]`), as Flight `config` values do.

Available template roots are:

- `repository`
- `target.name`, `target.branch`, and `target.branch_slug`
- `var`
- `resources.shares`
- `resources.roles`
- `inputs`

Variables render with this precedence: root variables, root target variables, blueprint variables, blueprint target variables. Resource target overrides are deep-merged over the base resource. The merged, rendered resource is validated again for every target, so a wrong type or unknown field inside `targets.<target>` fails validation with the file, resource, and target named.

`target.branch_slug` is the branch name lowercased, with every run of characters other than `a-z` and `0-9` replaced by `_`. Slugs of 48 characters or more are cut to at most 39 characters plus `_` and an 8-character hash of the full branch name, so two long branches never share preview resources.

An input exposes:

| Field | Description |
| --- | --- |
| `blueprint` | Producer blueprint name |
| `output` | Producer output key |
| `share` | Producer's package-local share key |
| `name` | Target-rendered MotherDuck share name |
| `database` | Target-rendered database name |
| `access` | Target-rendered share access |
| `visibility` | Target-rendered share visibility |

For example, a Guide or Flight can use `${inputs.events.database}` in its rendered configuration. The [Pageviews weekly trends example](../examples/pageviews-weekly-trends/README.md) passes it to a transformation Flight this way. Share URLs are resolved from live MotherDuck state during plan/deploy and are not a static template field.

## Inputs and Outputs

A producer exports a share:

```yaml
outputs:
  events:
    share: events
```

`outputs.<key>.share` must reference a key under the same blueprint's `resources.shares`.

A consumer imports it:

```yaml
inputs:
  events:
    blueprint: events-ingest
    output: events
```

`inputs.<key>.blueprint` and `output` are required non-empty strings. References are repository-local. Use a literal required-resource `url` for cross-repository shares.

Blueprint names are globally unique. Missing producers, missing outputs, output/share mismatches, self-references, and cycles are validation errors.

## Shares

```yaml
resources:
  shares:
    events:
      name: events
      database: events
      access: ORGANIZATION
      visibility: DISCOVERABLE
      includePattern:
        - reporting.*
      grants:
        roles: [analysts]
        mode: authoritative
      cleanup: true
      dropDatabase: false
      targets:
        staging:
          name: events_staging
        preview:
          name: events${var.preview_suffix}
          database: events${var.preview_suffix}
          access: RESTRICTED
          visibility: HIDDEN
          dropDatabase: true
```

Required fields are `name` and `database`.

| Field | Default | Meaning |
| --- | --- | --- |
| `access` | `ORGANIZATION` | `ORGANIZATION`, `RESTRICTED`, or `UNRESTRICTED` (case-insensitive). |
| `visibility` | `DISCOVERABLE` | `DISCOVERABLE` or `HIDDEN` (case-insensitive). A hidden share must use restricted access. |
| `includePattern` | Unmanaged | The filtered-share include list. See below. |
| `grants` | Unmanaged | `READ` grants for `roles` and `users`. See below. |
| `cleanup` | `true` | Preview cleanup drops the share. |
| `dropDatabase` | `false` | Preview cleanup also drops the database. |

**Who creates the share.** Blueprints does not create shares. The Flight that publishes the share creates it, and the starter Flight reads `access` and `visibility` from its `config`. They apply when the share is created and are not reconciled afterwards: MotherDuck changes the access or visibility of an existing share only with `CREATE OR REPLACE SHARE`, which gives the share a new URL. Editing either field for a share that already exists changes nothing, and `plan` does not report the difference.

**Names.**

- With the default preview policy, cleanup-sensitive share and database names must contain `target.branch_slug` as a whole `_`-separated part, such as `events_preview_feature_x`.
- When `targets.staging` exists, every rendered staging share name must differ from every production share name.
- Staging and production database names may match because they belong to separate service accounts.

**`includePattern`.**

- An omitted field leaves the current filter unmanaged, `null` resets the share to unfiltered, and an empty array includes nothing.
- Deploy skips `SET INCLUDE_PATTERN` when the live pattern already matches. Blueprints reads the owned share through `md_list_database_shares()`. A missing row cannot confirm a reset. The web app's Filtered label can also reflect row or column policies. Blueprints manages only the include pattern.
- Include patterns need a Business or Free Trial organization and a native, not DuckLake, database.

**`grants`.**

- `grants.roles` and `grants.users` manage `READ` grants. `grants.users` are MotherDuck usernames in the share owner's organization; see the username check under [roles](#roles).
- `mode: additive` (the default) preserves undeclared grantees. `mode: authoritative` revokes them, including grants made outside Blueprints, for example by Terraform. `plan` lists the revocations.
- Role names and usernames are compared without regard to case, because MotherDuck stores role names in lowercase. `Analysts` and `analysts` are the same grantee.

`plan` reads the share's live include pattern and grants, lists what deploy will change, and reports `present` when nothing differs.

## Flights

```yaml
resources:
  flights:
    loader:
      name: events-ingest
      source: src/flight.py
      requirements: src/requirements.txt
      chart: src/chart.mmd
      scheduleCron: 17 6 * * *
      maxRuntimeSec: 1800
      runOnDeploy: true
      waitForRun: success
      grants:
        roles: [analysts]
      secrets: []
      config:
        database: ${resources.shares.events.database}
      targets:
        preview:
          name: events-ingest:${target.branch} (Preview)
          scheduleCron: ""
          grants:
            roles: []
```

A local Flight requires `name`, `source` and `requirements`. To deploy a native Flight folder from another repository, use [a GitHub source](#github-flight-sources) instead. Optional fields include `id`, `owner`, `deploy`, `manageSchedule`, `chart`, `scheduleCron`, `accessTokenName`, `maxRuntimeSec`, `instanceType`, `runOnDeploy`, `waitForRun`, `grants`, `secrets`, `config`, and `targets`.

- `scheduleCron` is a 5-field UTC cron expression (minute, hour, day of month, month, day of week) that uses digits and `* , / -` only, without names such as `MON`. Validation checks each field's range and rejects a step of `0`, a range that runs backwards, and a day of month that never occurs in the chosen months. Quote a schedule that starts with `*`, for example `"*/15 * * * *"`.
- `maxRuntimeSec: 0` means no timeout.
- Like `instanceType`, `accessTokenName` and `maxRuntimeSec` are sent only when set. Removing either from the manifest keeps the existing Flight's current value, so set `maxRuntimeSec: 0` to remove a timeout.
- With `waitForRun: success`, deployment waits at least `maxRuntimeSec` plus two minutes for the run to finish. The deploy job's own `timeout-minutes` (120 by default in the reusable workflow) must be longer than that wait; see [customize the reusable workflows](github-action.md#customize-the-reusable-workflows).

`accessTokenName` names an access token of the deployment identity, which owns the Flight and runs it with that token. MotherDuck uses the newest token with the name and refuses to create or update a Flight whose token is missing or expired. `plan` and `deploy` read the identity's tokens with `md_access_tokens()` and stop before any write in either case. A token that expires within 14 days prints a warning, because runs fail once it expires. When the tokens cannot be listed, Blueprints warns and skips the check. `verify` does not check tokens.

`instanceType` sets the Flight's instance size: `F4` (0.5 vCPU, 4 GB), `F16` (2 vCPU, 16 GB), or `F32` (4 vCPU, 32 GB). Your plan decides which sizes are allowed:

| Plan | Allowed | Default |
| --- | --- | --- |
| Business, Free Trial | `F4`, `F16`, `F32` | `F16` |
| Lite | `F4`, `F16` | `F16` |
| Free | `F4` | `F4` |

Without `instanceType`, a new Flight gets the plan default and an existing Flight keeps its current size. Removing the field does not reset the size; set it to the size you want. MotherDuck rejects a size your plan does not allow when the Flight is created or updated. Sending a size needs DuckDB 1.5.6 or newer. The Blueprints action and the MotherDuck CLI that `make install-deploy` installs both use it. With an older backend, such as a MotherDuck CLI before `v1.5.6-2026-10-169`, `plan` and `deploy` stop before any write; run `make install-deploy`, or install `md-blueprints[deploy]` and set `MD_BLUEPRINTS_SQL_BACKEND=duckdb`.

For complete Flights, see the [examples](examples/README.md): an API load, a SQL transformation with a run chart, and an hourly monitor that uses `instanceType` and an optional secret.

Local Flight source must exist and parse as Python. Cron values use five UTC fields. The default preview policy disables schedules. `waitForRun: success` applies when `runOnDeploy: true`.

`chart` names a Mermaid file, the `chart.mmd` that `motherduck flight init --chart` writes, which MotherDuck shows as the Flight's run chart in the Flight Explainer. Run `motherduck flight guide --explainer` for its format. Like `motherduck flight push`, deploy sends the file when it is declared, an empty file clears the chart, and omitting `chart` leaves the live chart as it is. The file must exist inside the package.

`grants` lets other people run the Flight, for example the viewers of a Dive that starts it with `useRunFlight`. Deploy issues `GRANT RUN ON FLIGHT` before any deploy-time run.

- `roles` and `users` name roles and MotherDuck usernames. `organization: true` grants every member of the organization, including its service accounts. MotherDuck matches names without regard to case.
- `mode: additive` (the default) keeps grantees that are not declared. `mode: authoritative` revokes them, including grants made outside Blueprints.
- `plan` reads the live grants and lists what deploy will grant and revoke. It stops before any write when a role does not exist and is not declared in the same run, or when a username is not in the organization.
- A run always uses the owner's settings, secrets, and token, whoever starts it. The person who starts it can pass `config` values, so validate them in the Flight.
- Someone with only a `run` grant can follow the runs they started, but cannot list the Flight's runs or read its logs. Restricted members cannot run Flights, even with a grant.
- Grants apply in every target. Target overrides merge into `grants`, so set `roles: []`, `users: []`, and `organization: false` under `targets.preview` to keep previews private, as the example does for its role.

### GitHub Flight sources

Use `github` when a native MotherDuck Flight folder already lives in a repository connected to your organization through the MotherDuck GitHub App. Blueprints asks MotherDuck to read that folder at a **full commit SHA**. Changing the pin in your manifest deploys another version. A push to the source repository alone does not trigger Blueprints.

Replace the sample repository and SHA below with a reviewed commit. Keep `deploy: false` until you have checked what will run under the target identity.

```yaml
resources:
  flights:
    load:
      name: daily-load
      deploy: false
      github:
        repository: acme/pipelines
        commit: "0123456789abcdef0123456789abcdef01234567"
        path: flights/daily
        includeConfig: false
        includeSchedule: false
      targets:
        preview:
          name: daily-load-${target.branch_slug}
```

- **Source files.** Use `main.py` and `flight.metadata.json` from `motherduck flight init`. The folder can also contain `requirements.txt` and `chart.mmd`. Omitting either optional file clears its live counterpart on update. Omit `path` for the repository root. Branch names, tags and abbreviated SHAs fail validation.
- **Identity.** The manifest supplies the Flight name. A metadata ID does not bind it. To switch an existing Flight to GitHub or change its folder, [bind the reviewed UUID and owner](adopt-existing-resources.md) on the stable target. An unbound name match must have the same repository and folder. Preview cleanup checks ownership and folder even if the commit has changed.
- **Settings.** With `includeConfig: true`, MotherDuck reads `config`, `secret_names`, `access_token_name`, `max_runtime_sec` and `instance_type` from the metadata. Omitted config and secret names clear those fields on update. The other omitted settings stay unchanged. With the default `false`, existing settings stay in place and new Flights use service defaults. Review the code against the credentials it will inherit.
- **Schedules.** With `includeSchedule: true`, MotherDuck applies `schedule_cron`. An empty string clears an active schedule. An omitted field leaves an existing schedule alone. The default `false` preserves existing schedules and creates unscheduled Flights. Previews always send `false` and refuse to update an already scheduled Flight.
- **Manifest fields.** Keep `name`, `targets`, `deploy`, `grants`, `runOnDeploy` and `waitForRun` in Blueprints. Do not mix `github` with `source`, `requirements`, `chart`, `config`, `secrets`, `accessTokenName`, `maxRuntimeSec`, `instanceType`, `scheduleCron` or `manageSchedule`, including through target overrides.

Use Blueprints 0.13.0 or later with `make install-deploy` or the current MotherDuck extension for DuckDB 2.0.1. Use Python 3.11+ for the action. Local validation checks the declaration offline. For enabled Flights, `plan` and `deploy` require the repository to appear in an active installation returned by `md_list_github_installations()`. The GitHub Actions checkout alone does not grant MotherDuck access.

**Review the remote folder yourself.** MotherDuck reads and validates the folder only during deployment and may post a GitHub check. A missing file, unavailable commit or invalid setting can stop deployment after earlier resources have changed. Blueprints checks the returned identity and source before grants or a requested run. It never retries a failed sync automatically. Run `verify` to check the live name, repository, path, commit and declared grants. Verification does not reread GitHub or compare remote metadata settings. Use a single deployment owner and avoid competing syncs.

### Flights linked to GitHub

Since release `v2.0.1-2026-12-565`, MotherDuck can also link a Flight to a branch or tag. A push there updates the Flight as its owner, without Blueprints. You can create a link in the web app, with [`motherduck github flight`](motherduck-cli.md#command-map) or in SQL. **Choose one deployment owner for each Flight:**

| You want | Use |
| --- | --- |
| Reviewed commits, previews, grants and shares deployed together | A local source or a pinned `github` source in Blueprints, with no link. |
| Every push to a branch to update the Flight, with Dives and everything else in Blueprints | A MotherDuck link, with `deploy: false` for the production Flight. [Set up both together](sync-flights-from-github.md). |

Anyone who can push to a linked branch changes code that runs with the Flight owner's access. If that owner is your deployment service account, protect the branch accordingly.

- **Active link.** `plan` and `deploy` stop before any write, whatever the link's state, because MotherDuck refuses changes to what the link syncs. To keep GitHub as the source, set `deploy: false` under the linked target, such as `targets.prod`. On the Flight itself, it also turns off previews. To deploy from Blueprints, run `motherduck github flight unlink FLIGHT_UUID`, which keeps the live version.
- **Paused link.** Deployment works and `plan` adds a note. Resuming the link replaces the deployed source with the folder's latest commit.
- **Verification.** `verify` does not fail on a link alone. It still fails if a pinned source no longer matches the live commit.
- **Older extensions.** The action's Python 3.10 fallback cannot read links. MotherDuck still refuses the update there, but earlier resources in the same deployment may already have changed.

## Dives

A Dive mount chooses exactly one data source:

```yaml
requiredResources:
  - share: local_share_key
    alias: local_data
  - input: repository_contract
    alias: contract_data
  - url: md:_share/external/id
    alias: external_data
```

Each item requires `alias` and exactly one of:

- `share`: a share in the same blueprint.
- `input`: a declared top-level input.
- `url`: a literal MotherDuck share URL, normally owned outside this repository.

A Dive requires `title`, `source`, and a `requiredResources` array, which may be empty for a Dive without data mounts. `id`, `owner`, `deploy`, `description`, `status`, `grants`, and target overrides are optional. `status` accepts `draft`, `ready`, `endorsed`, or `archived`; preview Dives must be `draft`, so a Dive with another base `status` needs `targets.preview.status: draft`. Endorsing a Dive requires an organization admin. Preview titles must include the branch or branch slug.

The deployer replaces the `export const REQUIRED_DATABASES = ...` declaration (single-line or multi-line) in local-preview source with one built from the target's rendered mounts, and passes the same mounts to MotherDuck as the version's `required_resources`. The Dive viewer attaches what the deployed source exports, so each target's Dive reads the shares that target declares. A Dive with an empty `requiredResources` is deployed without the export. Declare every database the Dive reads: `plan` and `deploy` stop when the source's export mounts an alias that `requiredResources` does not declare, or when the source binds or exports `REQUIRED_DATABASES` in another form, such as `export let` or a bundler's `export { REQUIRED_DATABASES }`. Only that exact name is replaced; an export such as `REQUIRED_DATABASES_BY_ENV` stays in the deployed source.

Deploy adds a Dive version only when the source or the mounts differ from the live Dive, so redeploying an unchanged Dive adds nothing to its history.

`grants` decides who can open the Dive. Its owner, the deployment identity, can always open it; everyone else needs a `read` grant. Deploy issues `GRANT READ ON DIVE` after it creates or updates the Dive.

```yaml
resources:
  dives:
    revenue:
      title: Revenue
      source: src/dive.tsx
      requiredResources: []
      grants:
        roles: [finance]
        mode: authoritative
```

- `roles` and `users` name roles and MotherDuck usernames. `organization: true` grants every member of the organization, including its service accounts. MotherDuck matches names without regard to case.
- `mode: additive` (the default) keeps grantees that are not declared. `mode: authoritative` revokes them, including grants made in the MotherDuck UI or with SQL.
- New Dives start private to the deployment identity in every organization. Without `grants`, nobody else can open a Dive that Blueprints creates. Declare `organization: true` to share it with the organization, as the starter and scaffold do in production. Existing grants remain in additive mode. Use `mode: authoritative` without `organization: true` to revoke a previous organization grant.
- A Dive that already exists keeps its grants. Blueprints changes them only when the Dive declares `grants`.
- `plan` reads the live grants and lists what deploy will grant and revoke. It stops before any write when a role does not exist and is not declared in the same run, or when a username is not in the organization.
- A `read` grant on a Dive does not share its data or its Flights. Viewers also need `READ` on each share the Dive mounts (see share [`grants`](#shares)) and `run` on each Flight it starts (see Flight [`grants`](#flights)). Share them as widely as the Dive and no wider, as MotherDuck's Dive guide recommends:
  - A Dive with `organization: true` needs shares with `access: ORGANIZATION`, because a `RESTRICTED` share cannot be granted to the organization.
  - A Dive granted to roles or users needs the same roles or users in each `RESTRICTED` share's `grants`, and in the `grants` of each Flight it runs.
  - Data or Flights that are already shared more widely than the Dive can stay that way.
- `validate` and `doctor` warn when a Dive grants access to readers without corresponding grants on a `RESTRICTED` share declared locally or mounted through an input. Check the named target and alias before changing permissions. These offline checks cannot see inherited roles, grants managed outside the repository, changes to a live share's access, or external URLs.
- In the MotherDuck web app, the Share Dive dialog shows whether the Dive's viewers can read its data. On Save, it can grant viewers `READ` on restricted shares that the person saving owns. Share `grants` with `mode: authoritative` revoke those grants on the next deploy, so declare the audience in `blueprint.yml` instead. Declare a Dive's shares in `blueprint.yml` as well: the next deploy writes `REQUIRED_DATABASES` from the manifest again, so a share that the dialog points the Dive at is replaced.
- Grants apply in every target. Target overrides merge into `grants`, so set `roles: []`, `users: []`, and `organization: false` under `targets.preview` when a preview should not be granted to the production audience.

## Guides

```yaml
resources:
  guides:
    trusted-metrics:
      title: Trusted metrics
      topic: finance/revenue
      source: guide.md
      description: Canonical finance definitions.
      access: user
      grants:
        roles: [finance]
        users: [alex]
      deploy: true
      targets:
        preview:
          title: Trusted metrics - ${target.branch}
          grants:
            roles: []
            users: []
      references:
        - type: catalog
          share: events
          schema: reporting
          table: metrics
        - type: dive
          blueprint: revenue-dashboard
          resource: dashboard
```

Target overrides merge with the base grants. The example clears both lists in preview so a new preview starts private. To remove existing preview readers as well, use `mode: authoritative` in the preview override.

A validation-only Guide requires `source`; a deployed Guide also requires `title`. `topic`, `description`, `access`, `grants`, `references`, `changeComment`, `externalId`, `cleanup`, and target overrides are optional.

- `deploy` defaults to `false` for compatibility. `deploy: true` creates the Guide and publishes versioned content and references during selected deployments.
- `access` controls the organization grant. The default `user` removes organization-wide access on deploy. Anyone with a direct or role grant can still read the Guide. Set `organization` to share with everyone.
- Since MotherDuck release `v2.0.1-2026-12-238`, Builders can share Guides they own. Admins can manage sharing on any Guide. A Guide grant gives no access to the data or resources it references.
- With Blueprints 0.12.0 or newer, use `grants.roles` and `grants.users` for named readers. Omit `grants` to leave them alone. The default `additive` mode preserves undeclared readers. Use `authoritative` only if Blueprints owns all user and role grants. It revokes undeclared readers, including those added in the web app. For owner-only access, set `access: user` and `grants: {mode: authoritative}`.
- `plan` checks roles and usernames, lists changes, and stops if it cannot read the grants it manages. Deploy removes access before updating content and adds readers after saving it. A failure can leave access narrower than intended. Run `plan` again before retrying. `verify` checks declared user and role grants.
- Deploy appends a Guide version only when the content or the references differ from the live Guide, so redeploying an unchanged Guide adds nothing to its history. In GitHub Actions the commit SHA is recorded as the external ID of a version that is appended.
- Set `externalId` to label versions yourself. A value that differs from the live version's also appends a version for unchanged content.

Catalog references require exactly one of `url`, `share`, or `input`, and may narrow to a schema plus one table, view, or macro. Dive, Flight, and Guide references require either `uuid` or a repository `resource`; set `blueprint` for a resource in another package. These references participate in dependency ordering and are resolved during planning before any mutation. A referenced validation-only Guide must declare its stable `id`; set `deploy: true` instead when this repository owns its lifecycle. Set a stable `id` on a deployed Guide when topic and title are not sufficient to identify an existing Guide. Preview Guides cannot use a production ID and their title or topic must be branch-scoped.

`resources.context` is deprecated. It remains validation-only for compatibility. Rename it to `resources.guides`.

For a complete scaffold-to-deployment workflow, see [Manage Guides as code](guides-as-code.md).

## Roles

```yaml
resources:
  roles:
    finance:
      name: finance
      includedRoles: [explorer]
      members:
        - finance-service-account
      mode: authoritative
      deploy: true
```

Roles deploy to stable staging and production targets and require an admin deployment identity. They never deploy to preview. Blueprints never delete roles automatically.

- `includedRoles` are roles inherited by the custom role; `members` are MotherDuck usernames.
- `mode: additive` preserves assignments not listed in the manifest. `mode: authoritative` revokes undeclared direct role and user memberships, including ones granted by other tools such as Terraform, and `plan` lists them.
- Role names and usernames are compared without regard to case. MotherDuck stores role names in lowercase, so `Finance_Readers` in a manifest is the role `finance_readers`.
- `plan` and `deploy` look up every declared username with the MotherDuck [`GET /v1/users`](https://motherduck.com/docs/sql-reference/rest-api/users-list/) endpoint, without regard to case, and stop before any write when one is not a user in the organization. A deprovisioned user prints a warning.
- When the user list cannot be read, for example because the deployment identity lacks the `member_management.view_all_members` privilege, Blueprints prints a warning and skips the check, so an unknown username fails at its `GRANT` instead.

Role names:

- MotherDuck role names start with a letter and contain only letters, digits, and underscores, up to 255 characters. Package slugs use hyphens, so `make new-role finance-team` declares the role `finance_team`.
- `plan` stops before any write when a role it would create has a name MotherDuck refuses. Roles that already exist are not checked, so a role created under older naming rules keeps working.
- When the organization assigns user roles through SCIM provisioning from its identity provider (SCIM is an Enterprise plan feature), MotherDuck refuses role assignments to users; keep `members` empty or list only service accounts, and keep `includedRoles` for role-to-role inheritance.

## Adopting existing resources (0.4.3+)

Flights, Dives, and Guides accept `id` and an optional `owner` guard. Put these under the stable target override that owns the resource. A bound ID is looked up directly; missing/inaccessible IDs fail the plan and never fall back to name-based creation. Flight updates additionally require the creator's identity. Renaming a bound resource retains its UUID. Without an ID, existing name/title discovery remains supported. A Flight is matched by name only among the Flights that the deployment identity owns.

`deploy: false` validates source but skips resource deployment and preview cleanup. Flights and Dives retain their existing default of deployment enabled; Guides default to disabled. The importer sets all three explicitly to false, so activation is a separate reviewed edit.

Flight `manageSchedule` defaults to true for compatibility. Set it to false on an adopted Flight to leave the live schedule untouched during updates, including its paused state. The configured cron is retained for review; creates still use the normal schedule policy.

Do not reuse a stable ID in preview. No two active resources may update the same UUID. `owner` checks the recorded owner against the live object; it is not an ownership-transfer instruction or a guarantee of permission. See [import existing resources](adopt-existing-resources.md).

## Target and Deployment Semantics

Every resource accepts a `targets.<target>` override. All declared targets validate uniqueness for Flight names, Dive titles, deployed Guide identities, role names, and share names. Staging additionally validates that its share names do not collide with production.

Inputs and repository-local Guide references form a DAG:

- Preview selection expands recursively downstream, then adds the producers those packages read. Unchanged consumers of those producers are not previewed.
- Stable staging and production selection expand recursively downstream only.
- Producers deploy before consumers.
- A consumer-only production plan requires the producer's output to exist in MotherDuck and fails before mutation otherwise.
- Cleanup runs in reverse dependency order.

## Compatibility

These fields are additive to `schemaVersion: 1` and require `md-blueprints >=0.4.0`. Existing manifests without inputs, outputs, Guides, or roles continue to validate, including manifests discovered below `blueprints/`.
