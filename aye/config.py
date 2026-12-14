"""Load layered configuration and resolve the active project.

Layers, lowest first: built-in defaults, a machine profile from profiles/,
then the private overlay config. The overlay path comes from AYE_OVERLAY or
the link at ~/.config/aye/overlay.
"""
import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "aye"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "aye"

DEFAULTS = {
    "profile": None,
    "policies": ["git-safety", "no-attribution", "plain-text"],
    "machine": {"lock": "/tmp/aye-heavy.lock", "min_available_mib": 1000, "kill_below_mib": 300, "cpu": 4},
    "slots": {"local_builders": 1, "local_readers": 2, "cloud": 6},
    "review": {"max_rounds": 3},
    "context": {"checkpoint_at_tokens": 200000, "checkpoint_at_percent": 50, "resume_max_age_hours": 24,
                "compact_window_tokens": 250000,
                "default_window": 200000, "windows": {}},
    "default_branch": "main",
    "worktree_dir": ".worktrees",
    "public_guard": {"forbid": []},
    "projects": [],
}


def overlay_dir():
    explicit = os.environ.get("AYE_OVERLAY")
    if explicit:
        return Path(explicit)
    link = CONFIG_DIR / "overlay"
    return link if link.exists() else None


def _read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _merge(base, extra):
    merged = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def load():
    overlay = overlay_dir()
    user = _read_json(overlay / "config.json") if overlay and (overlay / "config.json").exists() else {}
    config = dict(DEFAULTS)
    profile = user.get("profile") or DEFAULTS["profile"]
    if profile:
        config = _merge(config, _read_json(REPO / "profiles" / f"{profile}.json"))
    return _merge(config, user)


def project_for(config, cwd):
    """Return the configured project whose path contains cwd, or None.

    Worktrees inside a project folder resolve to that project.
    """
    here = os.path.realpath(cwd)
    best = None
    for project in config["projects"]:
        root = os.path.realpath(os.path.expanduser(project["path"]))
        inside = here == root or here.startswith(root + os.sep)
        if inside and (best is None or len(root) > len(best["_root"])):
            best = {**project, "_root": root}
    return best


def policy_on(config, name):
    return name in config["policies"]
