# Git and GitHub

The `aye` git hooks and tool hooks enforce these rules. When a hook blocks a command, fix the cause. Do not look for a way around it.

- Every change reaches the default branch through a PR. Push only feature branches. A push-main grant is for an exception the owner names, such as the first publish of a repo.
- Start each branch from the fresh remote default branch: `aye worktree <branch>`. Work in that worktree, not in the main checkout.
- Do not stack PRs unless the owner asks. For an approved stack, keep the base on main and write "Stacked on #N, merge after #N" in the body.
- Merge the default branch into a feature branch. Never rebase. Never use a bare `git stash`.
- Never push the default branch, force push, or rewrite pushed history without an active owner grant.
- Merge a PR only when the owner asks, with `aye pr merge <number>`. It runs the gate: green CI on the exact head, no conflicts, no open threads, clean text and identity.
- After a push, compare the PR head with local HEAD before you report.
- Watch CI with `gh run watch <id> --interval 60 --exit-status`. Run at most two watches.
- Grants are the owner's. Ask the owner to run `! aye grant add <scope> <duration>` when you need one. Never ask twice for the same action in one grant window.
