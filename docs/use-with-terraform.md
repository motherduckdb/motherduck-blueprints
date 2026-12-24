# Use Blueprints with the MotherDuck Terraform provider

Many teams manage their MotherDuck platform with the [MotherDuck Terraform provider](https://github.com/motherduckdb/terraform-provider-motherduck) and their pipelines, dashboards, and Guides with Blueprints. The two tools work well together when every object has exactly one owner.

The provider documents the same split from its side in [Deploy pipelines and dashboards with Blueprints](https://github.com/motherduckdb/terraform-provider-motherduck/blob/main/docs/guides/blueprints-deployment.md).

```mermaid
flowchart LR
  tf["Terraform"] --> platform["Service accounts, tokens,<br/>compute settings, platform databases,<br/>roles, platform shares"]
  tf -->|writes the token| env["GitHub Environment<br/>MOTHERDUCK_TOKEN"]
  env --> bp["Blueprints"]
  bp --> product["Flights, Dives, Guides,<br/>package shares, run and read grants,<br/>previews"]
```

## Choose one owner for every object

| Object | Recommended owner | Terraform resources |
| --- | --- | --- |
| Service accounts and access tokens | Terraform | `motherduck_service_account`, `motherduck_access_token` |
| Compute settings | Terraform | `motherduck_duckling_config` |
| Shared platform databases, secrets, and custom roles | Terraform | `motherduck_database`, `motherduck_secret`, `motherduck_role`, `motherduck_role_grant` |
| Platform shares and their grants | Terraform | `motherduck_share`, `motherduck_share_grant` |
| Flight code, Dive content, Guide content | Blueprints | Do not also use `motherduck_flight`, `motherduck_dive`, or `motherduck_guide` for the same object |
| `run` grants on Flights that Blueprints deploys | Blueprints | Declare them in the Flight's `grants`. `motherduck_flight_grant` needs the Flight owner's token. See [grants on Dives and Flights](#grants-on-dives-and-flights) |
| `read` grants on Dives that Blueprints deploys | Either tool, but only one per Dive | The Dive's `grants`, or `motherduck_dive_grant` |
| Databases and shares created by a package's Flight | Blueprints | Do not also declare them in Terraform |
| Branch-scoped preview resources | Blueprints only | Never manage previews with Terraform |

Blueprints finds Flights, Dives, and Guides by name or title when a manifest has no `id`. If Terraform already manages an object with the same name, both tools update it and overwrite each other's changes. On staging and production targets, `plan` notes every name match. Bind adopted objects with `id` and `owner`, as described in [adopt existing resources](adopt-existing-resources.md).

## Supply the deployment token from Terraform

Blueprints reads the service-account token from the GitHub Environment named by each target in `motherduck.yml`. Terraform can create the service account and its token, then write the token into that environment:

```hcl
resource "motherduck_service_account" "blueprints_prod" {
  username = "svc_acme_blueprints_prod"
}

resource "motherduck_access_token" "blueprints_prod" {
  username   = motherduck_service_account.blueprints_prod.username
  name       = "blueprints-deploy"
  token_type = "read_write"
  ttl        = 7776000 # 90 days
}

# integrations/github provider
resource "github_repository_environment" "prod" {
  repository  = "acme-analytics"
  environment = "motherduck-production" # must match targets.prod.environment
}

resource "github_actions_environment_secret" "motherduck_token" {
  repository  = github_repository_environment.prod.repository
  environment = github_repository_environment.prod.environment
  secret_name = "MOTHERDUCK_TOKEN"
  value       = motherduck_access_token.blueprints_prod.token
}
```

- The token is stored in Terraform state. Use an encrypted, access-controlled backend.
- Changing `ttl` replaces the token. The GitHub secret updates in the same apply.
- Older GitHub provider versions name the argument `plaintext_value`.
- Repeat the pattern for a staging environment if you [add staging](setup-your-repository.md#add-staging-optional).

Builders can share Guides they own. Use `access` for the Guide's organization grant. If another tool manages its user and role grants, omit `grants` from the Guide. Otherwise, [declare the readers](blueprint-yml-reference.md#guides) in Blueprints. Authoritative mode removes any user and role grants left out of the manifest.

Custom role administration and Dive endorsements require an admin identity. Grant that preset role explicitly when needed.

```hcl
resource "motherduck_role_grant" "blueprints_admin" {
  role_name    = "admin"
  grantee_name = motherduck_service_account.blueprints_prod.username
}
```

## Use Terraform-owned data from a package

**A share owned by the deployment account.** Declare it in a `projects/` package without `includePattern` or `grants`, and turn off cleanup. Blueprints then checks that the share exists and never changes it. Previews cannot use the production share or database, so give them branch-scoped names that preview cleanup removes:

```yaml
resources:
  shares:
    orders:
      name: acme_orders_curated # created by motherduck_share
      database: orders
      cleanup: false
      targets:
        preview:
          name: acme_orders_curated${var.preview_suffix}
          database: orders${var.preview_suffix}
          cleanup: true
          dropDatabase: true
  dives:
    orders:
      title: Orders
      source: src/dive.tsx
      requiredResources:
        - share: orders
          alias: orders
      targets:
        preview:
          title: Orders:${target.branch} (Preview)
```

The preview database starts empty unless a Flight in the package loads it. To preview against real data, mount the share by URL instead, as below.

**A share owned by another account.** Mount it by URL. Use a target variable so each environment can point to its own share:

```yaml
# motherduck.yml
variables:
  orders_share_url:
    default: md:_share/orders_preview/... # used by preview and any target without its own value
targets:
  prod:
    variables:
      orders_share_url: md:_share/orders/...
```

```yaml
# blueprint.yml
requiredResources:
  - url: ${var.orders_share_url}
    alias: orders
```

Share URLs are committed to Git in this form. The provider marks `motherduck_share.url` as sensitive because unrestricted share URLs grant access. Mount only organization or restricted shares by URL, and keep unrestricted share URLs out of the repository.

**Terraform-owned roles, secrets, and tokens.** Reference them by name. Share `grants.roles` can name a role that only Terraform declares. A Flight's `secrets` can list `motherduck_secret` names, and `accessTokenName` can name a `motherduck_access_token`. Put Terraform database names in a Flight's `config`.

For a [GitHub-sourced Flight](blueprint-yml-reference.md#github-flight-sources), keep a single writer. Check Terraform and any [MotherDuck GitHub link](blueprint-yml-reference.md#flights-linked-to-github) before binding the UUID. Review the secret and token names in `flight.metadata.json` before opting into `includeConfig`.

## Grants on Dives and Flights

Provider v0.4.1 adds `motherduck_dive_grant` and `motherduck_flight_grant`. They manage the same `read` and `run` grants as `grants` on a Blueprints Dive or Flight. Use one tool for the grants of each Dive or Flight.

- **Flight `run` grants: Blueprints.** Only a Flight's owner can grant `run` on it. Organization admins can revoke grants but not add them. A Flight that Blueprints deploys is owned by the deployment service account, so Terraform could add grants only with that account's token. Declare them in the Flight's `grants`.
- **Dive `read` grants: either tool.** The Dive's owner or an organization admin can grant `read`. Keep the grants in Blueprints when the package's reviewers decide who opens the Dive. Use `motherduck_dive_grant` when a platform team manages access centrally. Leave `grants` out of that Dive in `blueprint.yml`. In Terraform, get the Dive ID from the `motherduck_dives` data source, or bind the package to a fixed ID with `id`, as described in [adopt existing resources](adopt-existing-resources.md).
- **Preview Dives: Blueprints only.** Each branch preview is a separate Dive with its own ID, and preview cleanup deletes it.
- **The organization grant.** New Dives start private in every organization. To restrict an existing Dive with an organization grant, Blueprints uses `mode: authoritative` without `organization: true`. Terraform imports the grant as `<dive_id>/organization` and then removes the resource. Use whichever tool owns the Dive’s grants.
- **Embedding.** The service account that creates embed sessions, for example with `motherduck_dive_embed_session`, needs `read` on the Dive. Grant it explicitly with `grants.users` or a `motherduck_dive_grant`. MotherDuck refuses an embed session for a Dive the service account cannot read. The embedded Dive still needs access to the databases and shares it queries.

Both tools read the current grants back, through `md_list_dive_grantees` and `md_list_flight_grantees` or the `motherduck_dive_grantees` and `motherduck_flight_grantees` data sources. Use them to check that only the owning tool grants access. When Blueprints declares grants, `make verify` fails if a declared grant is missing or unreadable, or if authoritative mode would revoke an extra grant. Leave the resource's `grants` out of Blueprints when Terraform owns them.

## Avoid fights between the tools

- Do not use `mode: authoritative` on a Blueprints role or share `grants` when Terraform also grants it. Flight and Dive `grants` in authoritative mode likewise revoke `run` and `read` grants made in the UI, with SQL, or by `motherduck_flight_grant` and `motherduck_dive_grant`. Authoritative mode revokes every undeclared grant, including grants from `motherduck_role_grant`, `motherduck_share_grant`, `motherduck_dive_grant`, and `motherduck_flight_grant`. Terraform then re-adds them on its next apply. The default `additive` mode leaves them alone. `md-blueprints doctor` warns about authoritative mode.
- Do not set `includePattern` on a share that `motherduck_share.include_pattern` manages.
- Do not declare the same role in both tools. Blueprints runs `CREATE ROLE IF NOT EXISTS`, so it would recreate a role Terraform destroyed.
- Use `dropDatabase: true` only for preview databases the package's Flight creates. Never point it at a Terraform database.
- Apply Terraform first, then open the Blueprints pull request. A package whose prerequisites are missing fails during `plan`, before any writes.

## Move Flights, Dives, or Guides from Terraform to Blueprints

1. Export the objects into disabled, ID-bound packages with `make export`, or select them with `md-blueprints import`. See [adopt existing resources](adopt-existing-resources.md).
2. Remove them from Terraform without destroying them. On Terraform 1.7 or later, use a `removed` block with `lifecycle { destroy = false }`. See the provider's [resource scope and migration guide](https://github.com/motherduckdb/terraform-provider-motherduck/blob/main/docs/guides/resource-scope.md).
3. Confirm the next `terraform plan` proposes neither deletion nor recreation.
4. Run `make verify` (`.venv/bin/md-blueprints verify --target prod`), then set `deploy: true` in a reviewed pull request.

Moving objects the other way works the same: set `deploy: false` in Blueprints first, then `terraform import` the object by ID.
