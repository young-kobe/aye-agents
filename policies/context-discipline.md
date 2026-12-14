# Context discipline

Keep the cached prompt prefix stable and the working context small. The `aye-context` skill has the details.

- Point to files and file:line anchors. Do not paste large content into briefs or memory.
- Send follow-up rounds to the same live subagent instead of starting a new one.
- Keep volatile state (heads, cursors, next actions) in the resume checkpoint, not in always-loaded memory or rules.
- At a phase boundary, or when the context hook says the threshold is passed, run `aye-checkpoint`, then continue. The context compacts by itself. After a compaction, read the checkpoint if it is not in the context.
