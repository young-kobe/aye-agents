---
name: aye-status
description: Give the owner a compact status of PRs, CI, conflicts, worktrees, agents, free slots, grants, and open decisions, with a proposal to fill free slots. Use when the owner asks for status, what is running, what is stuck, or what to do next.
---

# Status

1. Run `aye status`. It reports the repo, open PRs (CI, conflicts, open threads), worktrees, free memory, the heavy lock, grants, and the checkpoint age.
2. Add what only you know: running subagents and their age, stalled agents (no progress since the last check), and open owner decisions.
3. Propose the next work for each free slot, in order of the critical path. Close loops first: open reviews, fixes, and red CI come before new work.

Answer in this shape, and keep it short:

```
Ready to merge: #N, #M (merge only when the owner asks)
Blocked: #K (reason, the fix you propose)
Running: <agent and task>, <age>
Free slots: <local builder, read-only, cloud>
Owner decisions: D1 ..., D2 ...
Next: <proposals for the free slots>
```
