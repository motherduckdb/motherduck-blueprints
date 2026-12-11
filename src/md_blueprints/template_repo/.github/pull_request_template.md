## What changes for users?

Describe the result and which packages change. Include upstream producers and downstream consumers when relevant.

## What will run?

Record any production writes, schedule changes, new readers or revoked access. For upgrades, mention any manual steps and whether the PR selects every package.

## Before merging

- [ ] I ran `make validate` and built changed Dives with `make preview-smoke NAME=<package>`.
- [ ] I reviewed the plan, preview and verification for affected targets.
- [ ] I checked access to both the dashboard and the data it reads.
- [ ] For adopted resources, I compared IDs, owners and schedules with the export.

Mark any checks that do not apply or could not run, and explain why.
