# Sync Flights from GitHub and deploy the rest with Blueprints

MotherDuck can link a Flight to a folder in GitHub, so every push to a branch updates the Flight. It can link only Flights. Blueprints can deploy the Dives, shares, Guides and roles from the same repository, and give each pull request a preview of the Flight before it goes live.

```mermaid
flowchart LR
  pr["Pull request"] --> bp1["Blueprints"] --> preview["Preview Flight,<br/>share and Dive"]
  main["Merge to main"] --> link["MotherDuck<br/>GitHub link"] --> flight["Production Flight"]
  main --> bp2["Blueprints"] --> rest["Production shares,<br/>Dives, Guides, roles"]
```

## Is this the right setup?

| You want | Use |
| --- | --- |
| Flight code that goes live on every push, without waiting for a workflow | This page |
| The Flight, its share and its Dive deployed together, in order | Blueprints for everything, the default. No link. |
| Production Flights that change only when someone updates a commit in the manifest | A [pinned GitHub source](blueprint-yml-reference.md#github-flight-sources). No link. |

You give up ordering. After a merge, the link and the Blueprints deployment run separately, and neither waits for the other. A sync also doesn't run the Flight: new code runs on the next schedule, or when you start it.

**Anyone who can push to the linked branch can change code that runs with the Flight owner's access.** Protect that branch and require reviews before you link it.

## Who manages what

| Part | Managed by | Where to edit it |
| --- | --- | --- |
| Production Flight code, requirements and run chart | The link | `main.py`, `requirements.txt` and `chart.mmd` in the linked folder |
| Production Flight config, secret names, token name, timeout and size | The link, with `--include-config` | `flight.metadata.json` |
| Production Flight schedule | The link, with `--include-schedule` | `flight.metadata.json` |
| Preview Flights | Blueprints | `blueprint.yml`, with the same source files |
| Shares, Dives, Guides and roles | Blueprints | `blueprint.yml` and the files it names |
| `run` grants on the production Flight | You, [with SQL](#change-who-can-run-the-flight) | Keep `grants` in `blueprint.yml` so that `verify` can check them |

## Set it up

The steps use the starter's `wikipedia-pageviews-ingest` package. They assume the default setup, where a push to `main` deploys production. If you have a staging target, read [With staging](#with-staging) first.

### 1. Connect GitHub to MotherDuck

An organization admin opens **Settings → GitHub** in the MotherDuck web app, selects **Connect account** and gives the MotherDuck GitHub App access to the repository. If there is no GitHub page, ask MotherDuck support whether the integration is available to your organization.

### 2. Deploy the Flight once with Blueprints

Skip this step if the Flight is already live. Otherwise, merge the package as usual. The first deployment creates the Flight, applies its `run` grants and runs it, which creates the share. Later deployments need that share: with the Flight handed over, Blueprints can no longer run it to create a missing one.

### 3. Prepare the folder

A link reads a folder that contains `main.py` and `flight.metadata.json`. Link the package's `src/` folder, so that edits to `blueprint.yml` don't create new Flight versions.

Only the Flight's owner can link it. For a Flight that Blueprints deployed, that is the deployment service account. Create a short-lived read/write token for that account and use it in your shell for this step and step 5. Keep it out of Git.

```bash
read -rs MOTHERDUCK_TOKEN && export MOTHERDUCK_TOKEN
```

Check that the CLI uses the right account, then find the Flight's ID:

```bash
motherduck status
```

```bash
motherduck flight list
```

On a new branch, rename the source and pull the live Flight into the folder. Replace `FLIGHT_UUID`:

```bash
git mv flights/wikipedia-pageviews-ingest/src/flight.py flights/wikipedia-pageviews-ingest/src/main.py
```

```bash
motherduck flight pull FLIGHT_UUID --dir flights/wikipedia-pageviews-ingest/src --output json
```

Pull overwrites `main.py` and `requirements.txt` with the live version and writes `flight.metadata.json`. Review `git diff`. If the source changed, the live Flight didn't match your branch: settle that before you go on.

The metadata holds the Flight's settings, including fields like these. It lists secrets by name, without their values. Check `config` for anything sensitive before you commit it:

```json
{
  "name": "wikipedia-pageviews",
  "schedule_cron": "17 6 * * *",
  "config": {
    "project": "en.wikipedia.org",
    "articles": "DuckDB,MotherDuck,Wikipedia",
    "access": "all-access",
    "agent": "user",
    "granularity": "daily",
    "days_back": "30",
    "database": "wikipedia_pageviews",
    "schema": "main",
    "share": "wikipedia_pageviews",
    "share_access": "ORGANIZATION",
    "share_visibility": "DISCOVERABLE",
    "user_agent": "motherduck-blueprints-wikipedia-pageviews/1.0 (https://github.com/motherduckdb/motherduck-blueprints)"
  },
  "secret_names": []
}
```

**Check for a paused schedule.** The metadata file records the schedule but not whether it is paused, and syncing it would start the schedule again. If the pull output shows `schedule_status` as `SCHEDULE_STATUS_DISABLED`, set `schedule_cron` to `""` in `flight.metadata.json`. To turn the schedule on later, put the cron back and merge.

### 4. Hand over the production Flight

In `flights/wikipedia-pageviews-ingest/blueprint.yml`, point `source` at the renamed file and turn off production deployment for the Flight. Leave its other fields and the share as they are, because previews still use them:

```yaml
resources:
  flights:
    pageviews_loader:
      source: src/main.py
      targets:
        prod:
          deploy: false # MotherDuck syncs this Flight from GitHub
          id: 00000000-0000-0000-0000-000000000000 # your FLIGHT_UUID
```

The `id` lets `verify` and `flight-usage` find the Flight while Blueprints leaves it alone.

Open a pull request and check the preview. Blueprints deploys a preview Flight from the branch, runs it, and deploys the Dive on the preview share. Then merge. In the production deployment, the Flight appears as `validated_only`. Ignore the note there that suggests `deploy: true`. The live Flight keeps its current version until you link it.

**Merge before you link.** Blueprints stops a deployment when a Flight it still manages has an active link.

### 5. Link the Flight

```bash
motherduck github flight link FLIGHT_UUID acme/analytics@main:flights/wikipedia-pageviews-ingest/src --include-config --include-schedule
```

Replace `acme/analytics` with your repository. The command updates the Flight from `main` before it returns, which can take up to 2 minutes. Without the two flags, only the code syncs, and the config and schedule stay as they are in MotherDuck.

Check the link, then run the Flight once:

```bash
motherduck github flight status FLIGHT_UUID
```

```bash
motherduck flight run --flight FLIGHT_UUID
```

Finish with `make verify NAME=wikipedia-pageviews-ingest`. Then run `unset MOTHERDUCK_TOKEN` and revoke the token you created.

## Make changes

**Flight code.** Edit `main.py` in a pull request, check the preview and merge. MotherDuck syncs the Flight and may post a check named `MotherDuck: <Flight name> (Flight)` on the merged commit. That check never runs on a pull request, so don't make it a required check.

**Flight settings.** Production reads `flight.metadata.json`, and previews read `blueprint.yml`. Change both, and compare them in review. A preview doesn't test the metadata file. With `--include-config`, config keys and secret names that you remove from the metadata are removed from the live Flight.

**Share or database names.** The Flight's config repeats these names. Update `flight.metadata.json` and `blueprint.yml` in the same pull request. For a new share name, the production deployment fails until the synced Flight has run and created that share. Run the Flight, then rerun the deployment.

**A Dive that needs a new column or table.** Use 2 pull requests:

1. Merge the Flight change. Wait until `motherduck github flight status` shows it in sync, then run the Flight.
2. Merge the Dive change.

**Rollback.** Revert the commit on the linked branch. The next sync restores the old code, but not data the Flight has already written.

### Change who can run the Flight

Blueprints doesn't apply `grants` to a Flight with `deploy: false`. Grants from earlier deployments stay in place. To change them, update `grants` in `blueprint.yml` and run the matching SQL as the Flight's owner, for example:

```sql
GRANT RUN ON FLIGHT 'FLIGHT_UUID' TO ORGANIZATION;
```

`make verify` then fails if a declared grant is missing.

## Other starting points

### With staging

With a staging target, a push to `main` deploys staging, and a published release deploys production. A Flight linked to `main` would reach production before the release does. Choose one:

- Link the production Flight to a protected branch, such as `production`, that you update when you publish a release. Blueprints keeps deploying the staging Flight from `main`. Use `targets.prod.deploy: false` as above.
- Skip the link and use a [pinned GitHub source](blueprint-yml-reference.md#github-flight-sources) or a local source, so the release promotes everything together.

### A Flight that is already linked

Check who owns the Flight first. Blueprints can manage its share, and `verify` can find the Flight, only when the owner is your deployment service account. If someone else owns it, treat it like [a Flight in another repository](#a-flight-in-another-repository).

If the deployment account owns it, add a `blueprint.yml` with the Flight, its [share](blueprint-yml-reference.md#shares) and the `prod` override from step 4. Set `deploy: false` under `targets.prod` from the start. With a package at `flights/daily/` and a link to that same folder, each edit to `blueprint.yml` also creates a new Flight version with the same code. To avoid that, move the Flight's files to `flights/daily/src/`, then unlink the Flight and link the new folder.

### A Flight in another repository

This also works for a Flight that another account owns. Leave the Flight out of `blueprint.yml` and mount its share in the Dive by `url`. [Use Terraform-owned data from a package](use-with-terraform.md#use-terraform-owned-data-from-a-package) shows the same pattern with a value per target. Pull requests here then read whichever share you name, and don't preview the Flight.

## Go back to Blueprints

1. Copy the settings from `flight.metadata.json` into `blueprint.yml`. The next deployment replaces the live config and schedule with what the manifest says. To keep a schedule turned off, set `scheduleCron: ""` under `targets.prod`.
2. In a pull request, remove `deploy: false` from `targets.prod` and keep `id`.
3. Unlink the Flight before you merge, or the production deployment stops. The Flight keeps its live version:

   ```bash
   motherduck github flight unlink FLIGHT_UUID
   ```

4. Merge. Blueprints updates the same Flight.

To delete a linked Flight instead, follow [Retire a package](repository-reference.md#retire-a-package). Removing its folder from Git doesn't delete it.

## If something does not work

| What you see | What to do |
| --- | --- |
| `linked to GitHub folder` in a plan | Blueprints still manages this Flight. Set `deploy: false` under `targets.prod`, or [go back to Blueprints](#go-back-to-blueprints). |
| `share is missing and no Flight in this blueprint is configured with runOnDeploy` | The linked Flight hasn't created the share. Run it, check that it succeeded, then rerun the deployment. |
| `sync failed` | Read the error in `motherduck github flight status`. Fix the folder and push, or run `motherduck github flight sync FLIGHT_UUID` to try again. |
| `folder not found` | The folder moved or was deleted. Restore it, or unlink the Flight and link the new folder. |
| `broken` | MotherDuck can no longer read the repository. Ask an admin to check **Settings → GitHub** and the App's repository access. |
| `paused` | Pushes don't update the Flight. Run `motherduck github flight resume FLIGHT_UUID` when you're ready. |
| A push created no new Flight version | Nothing in the linked folder changed. |
| A code change synced but the data is old | A sync doesn't run the Flight. Start a run or wait for the schedule. |
| The link has the wrong folder, branch or flags | Unlink the Flight, then link it again. |
