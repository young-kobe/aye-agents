"""Time-boxed permission grants that only the owner creates.

A grant has a scope (for example merge, push-main, force-push, deploy), an
optional project, and an expiry. Hooks and commands allow guarded actions only
while a matching grant is active. Agents cannot add grants: the pre-tool hook
blocks `aye grant add`.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from aye.config import STATE_DIR

GRANTS_FILE = STATE_DIR / "grants.json"
UNITS = {"m": "minutes", "h": "hours", "d": "days"}


def now():
    return datetime.now(timezone.utc)


def parse_expiry(text, start=None):
    """Accept a duration such as 90m, 4h, 7d, or an ISO date or time."""
    start = start or now()
    match = re.fullmatch(r"(\d+)([mhd])", text)
    if match:
        return start + timedelta(**{UNITS[match.group(2)]: int(match.group(1))})
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def load():
    if not GRANTS_FILE.exists():
        return []
    with open(GRANTS_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def save(grants):
    GRANTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = GRANTS_FILE.with_suffix(".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(grants, handle, indent=2)
    os.replace(temporary, GRANTS_FILE)


def add(scope, expiry, project=None, note=""):
    grants = [g for g in load() if not _same(g, scope, project)]
    grant = {"scope": scope, "project": project, "granted": now().isoformat(timespec="seconds"),
             "expires": expiry.isoformat(timespec="seconds"), "note": note}
    save(grants + [grant])
    return grant


def revoke(scope, project=None):
    grants = load()
    kept = [g for g in grants if not _same(g, scope, project)]
    save(kept)
    return len(grants) - len(kept)


def active(scope, project=None, at=None):
    """Return the active grant for scope, or None. A grant without a project applies everywhere."""
    at = at or now()
    for grant in load():
        if grant["scope"] != scope or grant["project"] not in (None, project):
            continue
        if datetime.fromisoformat(grant["expires"]) > at:
            return grant
    return None


def expiring(within=timedelta(hours=48), at=None):
    at = at or now()
    return [g for g in load() if at < datetime.fromisoformat(g["expires"]) <= at + within]


def _same(grant, scope, project):
    return grant["scope"] == scope and grant["project"] == project
