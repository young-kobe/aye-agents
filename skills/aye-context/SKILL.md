---
name: aye-context
description: Keep agent sessions cache-friendly and the context window small. Use when planning a long session, writing subagent briefs or agent definitions, editing always-loaded rules or memory, or when a session feels slow, costly, or forgetful.
---

# Context and prompt cache discipline

## How the cache works

Model providers cache the prompt as a prefix. A request reuses the cache only up to the first part that changed. In agent harnesses the prefix is built in this order:

1. tool definitions (built-in tools, MCP servers, skill descriptions);
2. the system prompt and always-loaded files (CLAUDE.md, AGENTS.md, the memory index);
3. the conversation, oldest first.

A change in an early layer makes every later layer a cache miss. Cache entries also expire after some idle minutes. The exact lifetime depends on the provider and plan.

## Rules

**Layer by volatility.** Put each fact in the most stable layer that it fits, and no more stable than that:

| Changes | Where it goes |
|---|---|
| Rarely (working rules, git rules) | Always-loaded rules, kept short |
| Per task type (procedures, playbooks) | Skills, which load only when used |
| Per subagent role (rule block, report format) | Agent definitions |
| Per task (the item list, the decisions) | The brief |
| Per hour (heads, cursors, next actions) | The checkpoint file, read on demand |

Never put dates, grants, status, or "current" notes in always-loaded files. They change often and they go stale.

**Keep the prefix still during a session.** Do not edit always-loaded rules or turn MCP servers on and off in the middle of a session. Collect rule edits and apply them between sessions (`aye install`).

**Give subagents a shared prefix.** The stable rules live in the agent definition. Every spawn of that agent type then starts with the same prefix. The brief holds only the task. Do not paste the rule block into each brief.

**Reuse live agents.** Send fix rounds and follow-ups to the same subagent (SendMessage). A new spawn starts cold and reads the same files again.

**Point, do not paste.** Give file paths and file:line anchors. Ask subagents for conclusions in a fixed report shape with a word cap. Delegate wide reads, and keep the file contents out of the main loop.

**Start fresh at phase boundaries.** Compaction summaries lose decisions. At the end of a phase, or when about half the context is used, save a checkpoint (`aye-checkpoint`) and continue in a new session.

**Keep memory lean.** The memory index loads in every session. Keep it to a short list of pointers. Move rules into rule files or the repo, move state into the checkpoint, and archive superseded notes.

**Do not poll fast.** Short sleep loops fill the context with repeated output. Use the harness's background notifications, or watch with long intervals.

## Check

Before a long session: the rules files are short and current, the memory index is lean, only the needed MCP servers are on, and the checkpoint is fresh.
