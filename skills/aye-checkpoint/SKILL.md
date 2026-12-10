---
name: aye-checkpoint
description: Save or resume exact work state across sessions and harnesses (Claude Code, Codex, Antigravity). Use when the owner says "checkpoint", "update memory so I can compact", "save our place", "resume", or "start here", at each phase boundary, and when the context hook says the threshold is passed.
---

# Checkpoint and resume

The checkpoint file is outside the repo and outside every harness. Any harness can resume from it. Get its path with `aye checkpoint`.

## Save

Overwrite the file. Keep only the current state, in under 150 lines. Git, PRs, and project docs hold the history.

```
# <project> checkpoint, <UTC time>, written by <harness>

## Goal
<the current objective in 2 or 3 sentences, and where the full plan lives>

## State
- Branches, worktrees, PRs with exact head SHAs and CI state
- Deployed version, if the project deploys
- Dirty or untracked files that matter

## In flight
- Running agents, CI runs, background jobs, with their IDs, cursors, and expected end

## Settled decisions
- <pointer to the doc or PR where each is recorded>

## Owner questions
- <each open decision, with your recommendation>

## Next actions
1. <ordered, concrete>

## Do not redo
- <checks that passed and stay valid while the named inputs do not change>
```

Before you save: stop background work at a clean boundary, or record exactly how to resume it. Then tell the owner the file is ready.

## Resume

In Claude Code, after `/clear`, the session-start hook loads a checkpoint that is less than a day old. After a compaction, it loads the checkpoint only if this session saved it. When the checkpoint is already in the context, skip step 1.

1. Read the checkpoint. Do not read old transcripts or archived memory.
2. Check the real state: `aye status`, the PR heads, the CI runs. Trust real state over the file.
3. Continue the next actions. Do not repeat checks listed under "Do not redo" unless their inputs changed.
4. Tell the owner what changed since the checkpoint, in one short paragraph.
