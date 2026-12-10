# Rules for work on aye-agents

- This repo is public. Never add personal data: names, emails, hosts, home paths, IP addresses, or project secrets. Those belong in the private overlay. The pre-commit hook runs the public guard. Run `aye check-public` before a PR. A deliberate test fixture line carries the marker `aye-public: allow`.
- Python 3.10 or later, standard library only. No third-party packages.
- Keep each module small and single-purpose. The policy engine (`aye/policy.py`) is pure: harness adapters (`aye/hook.py`) only translate input and output.
- A hook bug must fail open (allow and log). A rule violation must fail closed (deny with a reason that tells the agent what to do instead).
- Always-loaded files (`policies/*.md`) must stay short and stable. Put procedures in skills. A test keeps the composed rules under 24 KB.
- Skills use only `name` and `description` frontmatter, so Codex, Claude Code, and Antigravity all accept them.
- Tests: `python3 -m unittest discover -s tests -t .`. Each test name says which rule it protects and why.
- Write docs, comments, and commits in ASD-STE100 Simplified Technical English. No em or en dashes, no emoji.
