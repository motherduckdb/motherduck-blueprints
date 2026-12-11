# Set up your first deployment

Follow the Wikipedia example from a pull request to a scheduled dashboard. You can do the whole walkthrough in GitHub. To explore locally without a token, [start with the local checks](#work-locally-optional).

Already have a project? [Add Blueprints to a Git repository](#add-blueprints-to-an-existing-repository) or [import resources already running in MotherDuck](adopt-existing-resources.md) before enabling the example.

## Before you start

- [Create a private repository from the template](https://github.com/motherduckdb/blueprints-template/generate). You need admin access to configure [GitHub Environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments). For a private repository, check that your plan includes Environments.
- Create a [MotherDuck service account](https://motherduck.com/docs/key-tasks/service-accounts-guide/create-and-configure-service-accounts/) with a read/write token. It needs to create a database, share, Flight and Dive and manage their grants. Use an account where the [starter names](examples/wikipedia-pageviews.md) are free. Existing objects can match by name.
- Confirm that you can run public Wikimedia requests and use MotherDuck compute and storage. The preview runs real Python and SQL. The default setup gives same-repository preview jobs the **same service account as production**. Restrict changes to trusted contributors or [set up staging](#add-staging-optional) first.

## 1. Connect MotherDuck

In your new repository, open **Settings → Environments → New environment**. Name it `motherduck-production`. Under **Environment secrets**, add `MOTHERDUCK_TOKEN` with the service account's read/write token. Never put the value in Git, a workflow file, a PR comment or an agent prompt.

Both targets in [motherduck.yml](../motherduck.yml) refer to that environment. If you rename it, [update the targets together](repository-reference.md#adapt-the-defaults-to-your-organization).

## 2. Open your first preview

1. Edit [the Flight manifest](../flights/wikipedia-pageviews-ingest/blueprint.yml). Change only its top-level `description` to `Load daily Wikipedia views for our dashboard.`
2. Commit to a new branch named `try-pageviews` and open a PR against `main`. Start with the Flight so the first production deployment creates the data before the dashboard.
3. In **Actions → Deploy Blueprints**, open the run summary. Check the preview plan and any approval request. The workflow loads data once and leaves the preview schedule off.
4. In the PR comment, expand **Verified 4 resources across 2 blueprints**. Look for the Flight, its share, the dashboard's input and the Dive. With the default names, the preview share is `wikipedia_pageviews_preview_try_pageviews`.

**You can stop here.** Closing the PR without merging triggers cleanup. Check **Cleanup Preview Blueprints** in Actions to confirm it finished. A closed preview link will stop working.

### Let a reviewer open the preview

The starter gives the deployment identity access to the preview. A link in the PR does not grant other people permission. To let one person see the dashboard **and** query its data, replace `alex` with their MotherDuck username in both edits below. Make them on the preview branch. Keep the existing siblings of each block.

In [the Flight manifest](../flights/wikipedia-pageviews-ingest/blueprint.yml), add `grants` inside `resources.shares.pageviews.targets.preview`. The updated preview block should look like this.

```yaml
preview:
  name: ${var.share}${var.preview_suffix}
  database: ${var.database}${var.preview_suffix}
  access: RESTRICTED
  visibility: HIDDEN
  dropDatabase: true
  grants:
    users: [alex]
```

In [the Dive manifest](../dives/wikipedia-pageviews/blueprint.yml), add the same user to the existing `resources.dives.pageviews.targets.preview.grants` block.

```yaml
preview:
  title: Wikipedia Pageviews:${target.branch} (Preview)
  status: draft
  grants:
    organization: false
    users: [alex]
```

Commit both edits and check the new PR plan for the two grants. Ask the reviewer to sign into that MotherDuck organization and open the new Dive link. No Flight run grant is required to view this dashboard.

These overrides apply to **every future preview** if merged. For a one-off review, remove them before merging. The default additive mode keeps grants already made until the preview is cleaned up or the grants are explicitly revoked. See [access and revocation](blueprint-yml-reference.md#dives).

## 3. Deploy production

Merge the PR into `main` when you are ready for organization-wide access. Open the **push** run of **Deploy Blueprints** and check **Deployment Verification**. In MotherDuck, open **Dives → Wikipedia Pageviews** and look for the three articles. The Flight runs on deployment and refreshes daily at 06:17 UTC. The PR cleanup removes the branch resources independently.

A manual run without a package selection deploys every enabled package. Files under `examples/` stay inactive until you [copy an example](examples/README.md) into a discovered directory.

### Remove the example

Add at least one package of your own first. Validation requires a package. Check for consumers of the starter with `make list`. If it reached production, record its IDs, stop the scheduled Flight and follow [retire a package](repository-reference.md#retire-a-package). Deleting the folders alone leaves production resources and schedules running.

Remove `dives/wikipedia-pageviews/` and `flights/wikipedia-pageviews-ingest/` together after removing or repointing their consumers. Run `make validate` before merging. The default production objects are the **Wikipedia Pageviews** Dive, the `wikipedia-pageviews` Flight, and the `wikipedia_pageviews` share and database. Check the actual names and owners before deleting anything in MotherDuck.

## Work locally (optional)

From a clone of your generated repository, use Git, Make and Python 3.10+ with `venv`. The first run downloads the version pinned in the Makefile.

```bash
make list
make validate
make render-preview wikipedia-pageviews
```

These commands read local manifests. Rendering shows the names and configuration for a simulated branch called `feature/local`. To inspect your own branch, run `.venv/bin/md-blueprints render --branch try-pageviews --blueprints wikipedia-pageviews`.

| Goal | Command | What it uses |
| --- | --- | --- |
| Build the Dive without a token | `make preview-smoke wikipedia-pageviews` | Node.js 22.12+ and npm. The build neither executes queries nor checks data access. |
| Run a local dashboard | `make setup`, then `make preview wikipedia-pageviews` | A local token and an existing share. See below. |
| Read the live plan | `make plan BRANCH=try-pageviews NAME=wikipedia-pageviews` | The target's token and the supported MotherDuck CLI installed by `make install-deploy`. |
| Check a deployed dashboard | `make verify NAME=wikipedia-pageviews` | The production token. Set `BRANCH=try-pageviews` to check a branch instead. |

For a live local dashboard, put a personal read/write token with the intended access in `VITE_MOTHERDUCK_TOKEN` in the ignored `.dive-preview/.env`. Restart the dev server after changing it. Keep the server private and run only trusted source. The smoke build is for checking compilation only. Never publish its output. A Dive can issue queries or start Flights with your permissions.

The local starter looks up `wikipedia_pageviews` from `REQUIRED_DATABASES` in the Dive source. It needs the **stable share** by default. Checking out a Git branch does not switch that lookup. A deployed preview gets its branch-specific mounts from `blueprint.yml`. Use the [reviewer steps](#let-a-reviewer-open-the-preview) to see the hosted preview before the first merge.

## Add Blueprints to an existing repository

Work on a branch. Generate the template in a separate temporary directory so you can compare files without overwriting yours. Use Python 3.10+ with `venv` and Git.

```bash
scratch="$(mktemp -d)"
python3 -m venv "$scratch/cli"
"$scratch/cli/bin/python" -m pip install "md-blueprints @ git+https://github.com/motherduckdb/motherduck-blueprints.git@v0.12.0"
"$scratch/cli/bin/md-blueprints" init "$scratch/starter"
```

1. Start with `motherduck.yml` at your repository root. Merge the template's Makefile targets, ignore rules and agent instructions into your own files. Keep your license and README. Copy `schemas/` for editor support, `docs/` for the local guides and `.dive-preview/` if you build Dives.
2. Choose your first package. Copy both Wikipedia packages for the walkthrough, scaffold a new project with `make new-project revenue`, or [import existing resources](adopt-existing-resources.md). Review names, grants and schedules.
3. Run `make list` and `make validate`. To start with validation only, [use this workflow](github-action.md#validate-pull-requests).
4. When you want deployments, integrate the template's deploy and cleanup callers under `.github/workflows/`. Check branch names, paths, permissions and [environment rules](#protect-your-github-repository). The PR workflow compares `motherduck.yml` against the base branch, so land the manifest before enabling that workflow. A push changing the workflow can deploy every enabled package.

For a manifest in a subdirectory, use the [direct action](github-action.md#inputs) with `root` set to that directory.

## If something does not work

| What you see | What to check |
| --- | --- |
| No deployment run | Edit a file inside an active package and target `main`. A root README change or files under `examples/` alone do not trigger deployment. |
| A preview link says access denied | [Grant the reviewer access to both the Dive and the share](#let-a-reviewer-open-the-preview). Confirm the PR is still open. |
| The local dashboard cannot find its share | The starter expects the stable share. [Check the local mount and token](#work-locally-optional) or use the hosted branch preview. |
| `Verification found` or `Verification could not check` | Read the resource names in the failure, then run `make plan` against the same target. A failed postcheck leaves applied changes in place. [Check permissions and filters](breaking-changes.md#verify-managed-access). |
| `make list` is missing | Older Makefiles keep their original targets. After [upgrading](tooling-and-schema-versioning.md#upgrade-to-0120), use `.venv/bin/md-blueprints list`. |
| Waiting for approval | Approve the deployment in Actions if you configured required environment reviewers. Reject runs you no longer need, such as cleanup for a Dependabot branch. |
| Production deploy stays queued | An older production run is waiting for approval, and later `main` deploys queue behind it. Approve or reject the older run; the queued runs then deploy in order. If you reject a run, run **Deploy Blueprints** manually for `prod` so that its changes deploy too. |
| A production deploy failed | Later pushes deploy only the packages they change. Re-run the failed job, or run **Deploy Blueprints** manually for `prod`. |
| A deploy stops after two hours | The deploy job reached its `timeout-minutes`. Set a larger value under `with:` in `.github/workflows/deploy_blueprints.yaml`. |
| Missing token | Put `MOTHERDUCK_TOKEN` in **Settings → Environments → motherduck-production**, not repository secrets. |
| `MOTHERDUCK_TOKEN is required` although the environment secret exists | Check the selected environment, branch restrictions and token forwarding in the caller. Run `make upgrade`, which adds `secrets: MOTHERDUCK_TOKEN: ${{ secrets.MOTHERDUCK_TOKEN }}` to the deploy and cleanup callers. `make doctor` reports callers that are missing it or use `secrets: inherit`, which GitHub ignores across organizations. |
| Permission error from MotherDuck | Check the service account's privileges. Custom roles and Dive endorsements need admin. Builders can share Guides they own. |
| `RBAC preflight failed: target requires the admin role` | The deployment identity does not have the `admin` role, either directly or through a custom role. The check runs before any write and stops every selected package. Check whether you need the specified role or endorsement change before requesting admin access. |
| `member(s) are not users in this organization`, `grant user(s) are not users in this organization`, or `run grant user(s)` or `read grant user(s) are not users in this organization` | A role `members` entry, or a share, Flight, Dive, or Guide `grants.users` entry, names a username that is not in the deployment identity's organization. Nothing was written. Fix the spelling or remove the user. |
| `run grant role(s)` or `read grant role(s) do not exist and are not selected for deployment` | A Flight, Dive, or Guide lists a role in `grants.roles` that does not exist and that this run does not create. Nothing was written. Create the role first, or deploy its `roles/` package in the same run. Roles never deploy to preview, so a preview needs an existing role or `roles: []` under `targets.preview`. |
| `MotherDuck cannot create role '<name>'` | A role you deploy for the first time has a name MotherDuck refuses, usually because it contains a hyphen. Nothing was written. Rename the role, for example `finance-team` to `finance_team`, and update `includedRoles` and share `grants.roles` that name it. |
| `Assigning roles to users is disabled for this organization` | The organization assigns user roles through SCIM from its identity provider. Remove users from the role's `members`, or assign the role in the identity provider. Service accounts can still be members. |
| `access token '<name>' expired` or `accessTokenName '<name>' is not an access token of the deployment identity` | A Flight's `accessTokenName` must name an unexpired token of the identity that deploys the target. Nothing was written. Create a token with that name for the service account, or fix the name. |
| `"<name>" is not exported by "src/md-sdk.tsx"` from `make preview-smoke` | The Dive imports something production Dives do not provide. Use `useSQLQuery`, `useExport`, `useDiveState`, `useRunFlight`, `useFlightRun`, `quoteSqlIdentifier`, or `quoteSqlString` from `@motherduck/react-sql-query`. |
| `Dives cannot import "@tanstack/query-core"` from `make preview` or `make preview-smoke` | The preview installs this package only for `useSQLQuery`, and production Dives cannot import it. Use the `useSQLQuery` options and result fields instead. |
| `Table Function with name md_list_roles_for_user does not exist` | Blueprints v0.4.0 to v0.7.4 used this function for the admin check, but MotherDuck does not provide it. Run `make upgrade` to move to v0.7.5 or newer. |
| Local Python setup fails | Select a working interpreter, for example `make validate PYTHON=python3.13`. |
| No preview comment on a fork or Dependabot PR | These PRs validate without deployment credentials. Review the changes before running them on a trusted branch. |
| `Unable to resolve action motherduckdb/motherduck-blueprints@vX.Y.Z` | The pinned release does not exist. Run `make upgrade` to move every pin to a published release. |
| `requiredCliVersion` error | The repository needs a newer CLI than the one installed. Run `make upgrade`, then `make setup`. |
| `pins duckdb 2.0.0, and MotherDuck refuses connections from DuckDB 2.0.0 clients` from `make validate` | MotherDuck supports DuckDB 1.4 and newer clients, except 2.0.0. Change the Flight's `requirements.txt` to `duckdb==2.0.1`, the version Blueprints pins. |
| `INTERNAL Error: Failed to bind column reference` in a Flight run | DuckDB 2.0.1 can fail to plan a query that combines correlated subqueries, such as `EXISTS (...)` or `IN (SELECT ...)` under a join or in a `UNION ALL` branch, while the MotherDuck extension is loaded. The same query runs on DuckDB 1.5.6. Rewrite the correlated subquery as a join, or pin `duckdb==1.5.6` in that Flight's `requirements.txt` until a DuckDB release fixes it. |
| `ModuleNotFoundError: No module named 'duckdb'` in a Flight run | MotherDuck installs only the packages in the Flight's `requirements.txt`. Add `duckdb==2.0.1`, the version Blueprints pins; `make validate` warns about every Flight that imports `duckdb` without listing it. |
| Flight run failed during deploy | The error prints the end of the log and the `motherduck flight logs --flight <id> --run <n> --tail 1000` command that prints more. `flight logs` prints the last 100 lines unless `--tail` or `--head` says otherwise. Fix the source and push again. |
| Error about the Flight owner or creator | Adopted Flights can only be updated by the identity that owns them. Deploy with that identity's token, or recreate the Flight under the service account. |
| Environments are missing from **Settings** | Private repositories on GitHub Free cannot use Environments. See [before you start](#before-you-start). |

Before team use, [configure branch protection and deployment approvals](#protect-your-github-repository). In the default setup, environment approval rules apply to previews and cleanup as well as production.

## Add staging (optional)

Add staging when production credentials must not be available to pull requests or ordinary `main` deployments. The [CI/CD diagram](repository-reference.md#cicd) shows both setups side by side.

1. Create a second MotherDuck service account for staging.
2. Create a GitHub Environment named `motherduck-staging` and add its token as an environment secret named `MOTHERDUCK_TOKEN`.
3. Change `targets.preview.environment` and `targets.preview.deployment.identity` to the staging environment and service account.
4. Merge the following settings into the existing targets. Preserve the root variables, the production `preview_suffix: ""` override and any other settings you rely on. Use the same empty suffix for staging if your stable resources use `${var.preview_suffix}`.

```yaml
targets:
  preview:
    mode: preview
    environment: motherduck-staging
    deployment:
      tokenEnvVar: MOTHERDUCK_TOKEN
      identity: GitHub Actions staging service account
    policies:
      disableSchedules: true
      cleanup: true
      requireBranchSlugInDataResources: true

  staging:
    mode: production
    environment: motherduck-staging
    deployment:
      tokenEnvVar: MOTHERDUCK_TOKEN
      identity: GitHub Actions staging service account

  prod:
    mode: production
    environment: motherduck-production
    deployment:
      tokenEnvVar: MOTHERDUCK_TOKEN
      identity: GitHub Actions production service account
```

5. Give every produced staging share a distinct physical name:

```yaml
resources:
  shares:
    events:
      name: acme_events
      database: events
      targets:
        staging:
          name: acme_events_staging
```

The database can remain `events` because each service account owns its own database. The share name must differ across staging and production. Use a customer-specific logical prefix because Blueprints can detect collisions between declared targets but cannot inspect unrelated accounts.

After staging is present, the workflow changes automatically:

1. Pull requests deploy branch-scoped previews through `motherduck-staging`.
2. Merges to `main` deploy stable staging resources.
3. A published, non-prerelease GitHub Release checks out its exact tag and deploys every blueprint to production.

Promotion reconciles the tagged code under the production service account. It does not copy staging databases or data.

## Keep the tooling current

Review the [upgrade checklist](tooling-and-schema-versioning.md#upgrade-to-0120) before changing any pins. The scheduled Doctor workflow reports outdated tooling and configuration problems.

For existing resources, run `make install-deploy`, authenticate with `motherduck login`, check `motherduck status`, then run `make export`. Follow the [adoption guide](adopt-existing-resources.md) before enabling deployment. Other live local commands require the target token through your secret manager. For a custom workflow, see [GitHub Action inputs](github-action.md).

## Protect your GitHub repository

Complete the [first deployment](#2-open-your-first-preview) before adding required checks, so GitHub can list the workflow names.

### Protect main

In **Settings → Branches** (or your repository rulesets), require pull requests, reviews, and the validation checks before merging to `main`. If you enable Code Owner reviews, first replace the examples in `.github/CODEOWNERS` with your own users or teams.

### Require deployment approval

Open **Settings → Environments → motherduck-production** and add required reviewers if your team needs deployment approval.

In the default setup, previews, production, and cleanup all use this environment, so its approval and branch rules apply to all three. Allow PR branches if you want previews to deploy. To approve production separately, [add staging](#add-staging-optional).

Handle approvals promptly. Production deploys run one at a time, so a run that waits for approval holds later `main` deploys. The later runs wait in a queue and deploy in order once the first one finishes. Each push deploys only the packages that push changed, so a rejected or failed run's changes reach production only if a later push changes the same packages. After rejecting a run or after a failed deploy, run **Actions → Deploy Blueprints → Run workflow** with target `prod` to deploy every package.

### Keep credentials and cleanup configured

Store `MOTHERDUCK_TOKEN` as an environment secret containing a MotherDuck service-account read/write token. Same-repository deployments fail with a configuration message if it is missing. Fork PRs validate without secrets.

Keep **Cleanup Preview Blueprints** enabled. It removes preview resources on PR close or branch deletion, checking both branch and base manifests on PR close.

For custom workflows, see the [GitHub Action guide](github-action.md). For version updates, see [tooling upgrades](tooling-and-schema-versioning.md).
