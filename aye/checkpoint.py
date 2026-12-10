"""Where each project's resume checkpoint lives.

The checkpoint is outside the repo and outside any harness, so a Claude Code,
Codex, or Antigravity session can resume the same work.
"""
import time

from aye.config import STATE_DIR


def path_for(project_name):
    return STATE_DIR / "projects" / project_name / "resume.md"


def age(path):
    seconds = int(time.time() - path.stat().st_mtime)
    if seconds < 3600:
        return f"{seconds // 60} minutes"
    if seconds < 172800:
        return f"{seconds // 3600} hours"
    return f"{seconds // 86400} days"
