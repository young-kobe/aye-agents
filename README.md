# aye-agents

Guardrails, skills, and helpers for an agentic development workflow. One setup works in Claude Code, OpenAI Codex CLI, and Google Antigravity CLI.

"Aye, aye" means "I understand and I will comply". The agents get a clear order, act inside clear limits, and report back.

## What it does

- **Enforces git and GitHub rules** with git hooks and agent tool hooks: no rebase, no force push or default-branch push without an owner grant, no AI attribution lines, no em dashes or emoji in authored text, one git identity, and gated merges.
- **Keeps a small machine alive.** `aye run` puts heavy builds and tests behind one machine-wide lock, refuses to start below a memory floor, and stops its own process group before the machine runs out of memory.
- **Gives time-boxed permissions.** The owner grants `merge`, `push-main`, `force-push`, or `deploy` for a fixed time. Agents cannot grant themselves.
- **Runs the orchestrator workflow.** Skills cover delegation to implementer, reviewer, and surveyor subagents, decision briefs, checkpoint and resume across harnesses, status, merges, and deploys.
- **Keeps context cache-friendly.** Stable rules stay short and always loaded. Procedures load on demand. Volatile state lives in a checkpoint file. See `skills/aye-context/SKILL.md`.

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

The hooks measure context use from the harness transcript on each prompt and at each turn end.

- At the threshold (the lower of `checkpoint_at_tokens` and `checkpoint_at_percent` of the window), the agent gets one reminder to save a checkpoint.
- If a turn ends past the threshold with no checkpoint saved since, the Stop hook blocks it once, so the agent saves one.
- After `/clear` or a compaction, the session-start hook loads a recent checkpoint into the new context.
- `aye context report` compares sessions: the tokens at the first call, the peak, and whether the threshold was passed.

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
