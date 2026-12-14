# aye-agents

Guardrails, skills, and helpers for an agentic development workflow. One setup works in Claude Code, OpenAI Codex CLI, and Google Antigravity CLI.

## What it does

- **Enforces git and GitHub rules** with git hooks and agent tool hooks: no rebase, no force push or default-branch push without an owner grant, no AI attribution lines, no em dashes or emoji in authored text, one git identity, and gated merges.
- **Keeps a small machine alive.** `aye run` puts heavy builds and tests behind one machine-wide lock, refuses to start below a memory floor, and stops its own process group before the machine runs out of memory.
- **Gives time-boxed permissions.** The owner grants `merge`, `push-main`, `force-push`, or `deploy` for a fixed time. Agents cannot grant themselves.
- **Runs the orchestrator workflow.** Skills cover delegation to implementer, reviewer, and surveyor subagents, decision briefs, checkpoint and resume across harnesses, status, merges, and deploys.
- **Keeps context cache-friendly.** Stable rules stay short and always loaded. Procedures load on demand. Volatile state lives in a checkpoint file. See `skills/aye-context/SKILL.md`.

## Measured results

One real project: a .NET web app built with agents, with Claude Code sessions from November to December 2026. The numbers come from the harness transcripts (token use for each model call) and from the files that load at session start.

| Measure | Before aye | With aye |
|---|---|---|
| Text loaded at session start: rules, memory index, notes the index said to read first, resume note | 110 KB (about 27k tokens) | 10 KB (about 2.6k tokens), **91% less** |
| Tokens in context at the first model call | 45k to 56k (4 sessions) | 43k (1 session) |
| Tokens in context after 5 model calls | 56k to 74k | 46k |
| Largest session | 955k tokens, 18 compactions | checkpoint reminder at 200k tokens |
| Subagent briefs that repeated the machine rules | about 100 | 0 (the rules live in the agent definitions) |

Limits of these numbers:

- Only one session ran with aye at the time of writing. The start-of-session file sizes are exact. The token figures after the change come from a small sample.
- About 40k tokens at the first call is harness overhead (system prompt and tools). aye does not change it.
- The 200k row is the configured threshold, not a measured result.
- Your gain depends on how much your setup repeated before.

To measure your own sessions, run `aye context report`.

## Layers

| Layer | Where | Holds |
|---|---|---|
| Engine and portable content | this repo (public) | `aye` CLI, hooks, policies, skills, agents, profiles |
| Private overlay | your own private repo | machine profile choice, enabled policies, personal rules, agent models, project bindings, private project notes |
| Project rules | each project repo | architecture and coding conventions (`AGENTS.md`) |
| Runtime state | `~/.local/state/aye/` | grants, checkpoints, install backups, hook error log |

The engine reads every personal value from the overlay. Configuration loads in this order: built-in defaults, then `profiles/<profile>.json`, then the overlay's `config.json`.

## Install

Requirements: Python 3.10 or later, git, and `gh` for PR commands.

```sh
git clone <this repo> ~/aye-agents
cp -r ~/aye-agents/examples/overlay ~/aye-agents-private   # then edit config.json and make it a private repo
~/aye-agents/bin/aye install --overlay ~/aye-agents-private --dry-run
~/aye-agents/bin/aye install --overlay ~/aye-agents-private
```

The installer is idempotent. It backs up every file that it changes to `~/.local/state/aye/backup/<time>/`. It:

- links `aye` into `~/.local/bin`;
- writes the composed rules (enabled policies, then overlay rules, then the harness addendum) to `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, and `~/.gemini/AGENTS.md`;
- links each skill into `~/.claude/skills`, `~/.agents/skills` (Codex), and `~/.gemini/config/skills`;
- renders each agent for each harness: Claude Markdown, Codex TOML, and Antigravity Markdown;
- adds the tool hooks to `~/.claude/settings.json`, `~/.codex/hooks.json`, and `~/.gemini/config/hooks.json`;
- sets `core.hooksPath` in each configured project that does not already have one.

After install, open `/hooks` once in Codex and trust the aye hooks.

## Commands

| Command | Purpose |
|---|---|
| `aye status` | repo, open PRs (CI, conflicts, threads), worktrees, free memory, heavy lock, grants, checkpoint |
| `aye worktree <branch>` | new branch and worktree from fresh `origin/<default>` |
| `aye run [--allow-full] <command>` | run a heavy command under the lock, memory floor, and watchdog |
| `aye grant add <scope> <90m, 4h, 7d, or ISO time>` | owner only: allow a guarded action for a time |
| `aye grant list`, `revoke`, `check` | inspect or end grants |
| `aye pr gate <n>`, `aye pr merge <n>` | merge readiness at the exact head, then a gated merge |
| `aye checkpoint` | print this project's checkpoint path |
| `aye context [report]` | context use of this project's latest session, or a report of all measured sessions |
| `aye lint [file]` | check text against the text policies |
| `aye check-public` | scan tracked files for private data |
| `aye install` | install or update the harness files |

## Policies

Turn policies on in the overlay `policies` list. Each policy adds a short always-loaded rule file and turns on its checks.

| Policy | Checks |
|---|---|
| `git-safety` | rebase, bare stash, hook bypass, default-branch and force pushes, secret files |
| `no-attribution` | co-author, session, and "generated with" lines |
| `plain-text` | em and en dashes, emoji |
| `commit-style` | bare imperative subject, no type prefix, no final period |
| `identity` | author and committer match the configured git user |
| `bounded-resources` | rule text for shared low-memory machines |
| `delegation`, `context-discipline` | rule text that points to the skills |
| `working-rules` | an opt-in preset of general working rules |

Stack packs add resource rules for heavy toolchains. The `dotnet` pack sends heavy `dotnet` commands through `aye run`, adds serial build flags, and requires one focused test class filter.

Projects can add guards: a regex on the command line and the grant that it needs. For example, a production deploy command can need the `deploy` grant.

## Context automation

The owner does not need to type `/clear`. In Claude Code, the context compacts by itself, and an automatic compaction waits until the session saves its checkpoint. Two cases compact without a new checkpoint: a manual `/compact`, and a session that reaches the hold ceiling.

The hooks measure context use from the harness transcript on each prompt, after each tool call, and at each turn end.

- At the threshold (the lower of `checkpoint_at_tokens` and `checkpoint_at_percent` of the window), the agent gets a reminder to save a checkpoint and continue.
- If a turn ends past the threshold with no checkpoint saved since, the Stop hook blocks it once, so the agent saves one.
- `aye install` sets the Claude Code `autoCompactWindow` to `compact_window_tokens` (default 250k). Claude Code compacts a little before that window fills. Keep the window above `checkpoint_at_tokens`, so the agent has room to save the checkpoint first.
- The PreCompact hook holds an automatic compaction until this session saves its checkpoint, and the reminder fires again. Only a save by this session counts: the PostToolUse hook records a Write, Edit, or MultiEdit of the exact checkpoint path, and a later write by another session cancels it. The hold ends at the ceiling, which is the lower of 1.5 times the compaction window and 75% of the model window. So a session that never saves still compacts before the hard limit, and a 200k window rarely gets a hold. A manual `/compact` is never held.
- Each compaction gets summary instructions, so the summary has the checkpoint sections. A manual `/compact` with the owner's own instructions gets none.
- After a compaction, the session-start hook loads the checkpoint that this session saved. After `/clear`, it loads a recent checkpoint. Each compaction starts a new cycle, so the next crossing needs a new checkpoint. A switch to a model with a larger window does not count as a compaction.
- `aye context report` compares sessions: the tokens at the first call, the peak, and whether the threshold was passed.

The compaction window, the hold, and the reminder after each tool call are for Claude Code only. Codex gets the reminder at prompts and the Stop block. Codex may not report `/clear` or a compaction to its session-start hook, so the automatic load is not verified there. The reminder tells the agent to read the checkpoint after a compaction if it is not in the context.

Codex transcripts record the exact window. For Claude Code, map model ids to window sizes in the overlay: `"context": {"windows": {"claude-opus-5-5": 1000000}}`.

## Hooks by harness

| Harness | Tool hook input | Deny output |
|---|---|---|
| Claude Code | `tool_name` "Bash", `tool_input.command` | `hookSpecificOutput.permissionDecision` "deny" |
| Codex | `tool_name` "Bash", `tool_input.command` | same as Claude Code |
| Antigravity | `toolCall.name` "run_command", `toolCall.args.CommandLine` | `{"decision": "deny"}` |

Antigravity allows a call when a hook exits with an error, so the hook always exits 0 and prints the decision. A bug in the hook allows the call and writes `~/.local/state/aye/hook-errors.log`.

## Develop

```sh
python3 -m unittest discover -s tests -t .
```

Read `AGENTS.md` before you change this repo.

## License

MIT
