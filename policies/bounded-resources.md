# Machine resources

This machine is shared by several agents and harnesses, and it has little memory.

- Run heavy builds and tests with `aye run <command>`. It takes the machine lock, checks free memory, and stops the command before the machine runs out of memory.
- Run focused tests locally. Leave full suites, full formatting, and end-to-end runs to CI.
- Start servers and browsers only when needed, and stop them right after use. Leave no background processes.
- Never kill a process that you did not start.
