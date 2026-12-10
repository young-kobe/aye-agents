---
name: aye-merge
description: Merge PRs safely when the owner explicitly asks. Use only after an explicit owner request to merge specific PRs or "what is ready".
---

# Merge on request

Merge only when the owner asks in this session. A grant window lets you merge several requested PRs without asking again.

1. Check the grant: `aye grant check merge`. If it fails, ask the owner once to run `! aye grant add merge 2h`.
2. For each PR, run `aye pr gate <number>`. The gate checks green CI on the exact head, conflicts, open review threads, authored text, and commit identity.
3. Fix what you can: merge the default branch into the branch to clear conflicts, fix text problems, and answer review threads. Then let CI run on the new head. Do not resolve a thread that you have not addressed.
4. Run `aye pr merge <number>`. It runs the gate again and merges only at that exact head.
5. After each merge, run `aye status`. Look for PRs that now have conflicts, and merge main into them.
6. Report each merged PR with its merge SHA, and each PR that is still blocked with the reason.
