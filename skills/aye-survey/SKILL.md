---
name: aye-survey
description: Run a read-only survey before a change, then turn it into a decision brief with lettered options and a recommendation. Use when the owner says "start the survey", asks for options, or a design choice is open.
---

# Survey, then decide

## Survey

Spawn one `surveyor` agent with:

- the goal in one or two sentences;
- the docs to start from (the project's architecture lookup, the feature doc);
- the questions to answer;
- "Return in under 1300 words: what exists (file:line), open decisions with 2 to 4 options each, precedent, a recommendation, data checks, and a small-PR breakdown. Flag what you could not verify."

The surveyor reads `origin/<default>` with `git show origin/main:<path>` or a fresh worktree, because the main checkout may be stale. If the project keeps survey notes (for example `.claude/notes/`), save the report there.

## Decision brief

Check each recommendation against the repo yourself before you send it. Then give the owner one block for each decision:

```
D1. <the problem in one sentence>
  A (recommended): <option>. Tradeoff: <cost>. Precedent: <file:line>.
  B: <option>. Tradeoff: <cost>.
  C: <option>. Tradeoff: <cost>.
```

Number the decisions and letter the options, so the owner can answer "1A 2B" or "go with recommendations". Put settled decisions first in later briefs. Record them where the project keeps decisions (for example its roadmap or a feature doc), not in memory.

## Rules

- Recommend the option that reuses an existing mechanism, unless that cannot serve. Name the precedent you checked.
- Do not overbuild. Ask "do we need this at all?" before you add a mechanism.
- Measure first when a choice depends on numbers you do not have. Do not measure again what is already proven.
