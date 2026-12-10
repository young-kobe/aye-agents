---
name: aye-orchestrate
description: Plan, brief, and run subagent work as the primary agent. Use when work should be delegated, when free agent slots should be filled, or when running an implement, review, and fix loop on a change.
---

# Orchestrate subagents

You are the primary agent. You own decisions, integration, pushes, merges, deploys, and the final check. Subagents do narrow work and report back.

## 1. Check capacity

- The session context lists the slot limits and the review cap. `aye status` shows free memory and the heavy lock holder.
- A local builder is any agent that builds or runs tests. Only that many may run at once. Read-only agents (surveys, reviews) use the read-only slots.
- Background jobs (backfills, servers, watchers) count as slots.
- Use cloud agents for heavy work (full suites, end-to-end runs) when the harness can start them. Cloud agents get no secrets and no production access.

## 2. Route the work

| Work | Agent | Notes |
|---|---|---|
| Find precedents, map code, prepare options | `surveyor` | Read-only. Use the `aye-survey` skill. |
| Implement a scoped change | `implementer` | Gets its own worktree. Commits locally. Never pushes. |
| Review a commit or a fix diff | `reviewer` | Read-only. Ranks findings P1, P2, P3. |
| CI fix, docs change, small follow-up | `implementer` | Same loop, smaller brief. |

Run independent items in parallel. Give parallel implementers disjoint files.

## 3. Write a short brief

The agent definition already holds the stable rules (git, writing, machine limits, report format). Do not repeat them in the brief. Repeated rule text wastes context and breaks the cached prefix. A brief holds only this task:

```
Task: <one sentence>
Worktree: <path from `aye worktree <branch>`> (branch <branch>, base <sha>)
Read: <docs and file:line anchors to start from>
Owner decisions (settled, do not reopen): <list>
Items:
1. <change> at <file:line>. Precedent: <file:line>.
Checks: <focused test classes> and <lint commands>
Report: <fields>, under <N> words
```

## 4. Run the loop

1. Create the worktree: `aye worktree <branch>`. Spawn the implementer with the brief.
2. When it reports, read the full diff yourself: `git diff <base>..<sha>`. Check that each added member has a caller, nothing unused is left, and no rule has a second owner.
3. Spawn a reviewer. Give it the diff range, the goal, and the implementer's claims to check.
4. If the review has a P1 or a correctness P2, send the findings to the same implementer with SendMessage. Do not spawn a new one. It keeps its context and its cache.
5. Re-review only the fix diff. Give the reviewer the list of fixes that the implementer claims.
6. Stop when a round finds no P1. If P1 findings remain after the review cap, stop and give the owner the findings and your recommendation.
7. Push the branch, open the PR, and watch CI. The PR body has: what changed, why, verification (what ran and what did not run), and open questions.

## 5. Decisions

When a choice changes a contract, schema shape, lock order, public wording, or workflow behavior, and no settled decision covers it: finish the independent parts, then give the owner lettered options with the precedent, tradeoffs, and a recommendation. Record each owner choice where the project keeps decisions, then in the next brief.

## 6. Report to the owner

Lead with outcomes: merged, ready, blocked. Then list running agents, free slots, and open owner decisions. Say what did not run.
