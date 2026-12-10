# Example private overlay

Copy this folder to a private repo, for example `~/aye-agents-private`, and run `aye install --overlay <path>`.

- `config.json`: profile, enabled policies, agent models, projects, and private words for the public guard.
- `rules/*.md`: personal rules for every harness.
- `harness/<claude|codex|antigravity>.md`: rules for one harness only.
- `skills/<name>/SKILL.md`: private skills.
- `projects/<name>.md`: private project notes (hosts, operator commands, backup steps). Point to them with the project `notes` key.
