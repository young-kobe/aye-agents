---
name: aye-deploy
description: Deploy a verified commit to a project's production system through its documented operator path. Use only when the owner asks for a deploy and a deploy grant is active.
---

# Deploy

The project's private notes (named in the session context) hold the host, the operator commands, and the backup step. Read them first. The public repo holds no production details.

## Gates (all required)

1. The owner asked for this deploy, and `aye grant check deploy` passes.
2. The target is a full SHA on the remote default branch. It is not older than the deployed version.
3. CI and the release build are green for that exact SHA. Image provenance verifies, if the project signs images.
4. Tell the owner what you will deploy before you start.
5. A fresh backup exists, by the project's backup procedure.

## Run

1. Stop background data work at a clean boundary, if the project needs that.
2. Deploy with the project's operator command. Wait for a real exit status. A timed-out observer is not a failure: find the same invocation and confirm its end state.
3. Check each service, the running image digests, and the functional and privacy checks.
4. Run the project's final live check last.
5. Report the deployed SHA, each check result, and anything you did not run.

## Never

- Never change credentials, keys, access rules, or sudo rules.
- Never start paid model work as part of a deploy. It needs its own approval.
- Never retry a failed gate by relaxing it.
