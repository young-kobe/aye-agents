"""Measure context window use from harness transcripts, and track it per session.

- Claude Code transcript: the last main-thread assistant message has `usage`.
  Context = input + cache creation + cache read + output tokens. The window
  comes from config, because the transcript does not record it.
- Codex rollout: the last `token_count` event has `last_token_usage` and the
  exact `model_context_window`.

Each hook call updates a small state file for the session, so `aye context
report` can compare sessions over time without rescanning large transcripts.
"""
import json
import os
from datetime import datetime, timezone

from aye.config import STATE_DIR

SESSIONS_DIR = STATE_DIR / "context"
TAIL_BYTES = 2 * 1024 * 1024


def measure(transcript, config):
    """Return {"tokens", "window", "model"} for the latest model call, or None."""
    for line in reversed(_tail_lines(transcript)):
        found = _claude_usage(line) or _codex_usage(line)
        if found:
            tokens, window, model = found
            return {"tokens": tokens, "window": window or window_for(model, config), "model": model}
    return None


def first_call_tokens(transcript):
    with open(transcript, errors="replace") as handle:
        for line in handle:
            found = _claude_usage(line) or _codex_usage(line)
            if found:
                return found[0]
    return None


def window_for(model, config):
    windows = config["context"]["windows"]
    matches = [prefix for prefix in windows if model and model.startswith(prefix)]
    return windows[max(matches, key=len)] if matches else config["context"]["default_window"]


def threshold(window, config):
    settings = config["context"]
    return min(settings["checkpoint_at_tokens"], window * settings["checkpoint_at_percent"] // 100)


def hold_ceiling(window, config):
    """Above this size the hooks stop holding a compaction, so a request never fails at the hard window limit.

    At 1.5 times the compaction window, the worst case is close to the harness default (about 367k on a 1M model).
    The measure leaves out the newest tool output, so a quarter of the window stays free. A 200k window
    usually compacts above this ceiling, so it rarely gets a hold.
    """
    return min(config["context"]["compact_window_tokens"] * 3 // 2, window * 3 // 4)


def record(session_id, transcript, harness, project_name, usage):
    """Update the session's state file and return it."""
    state = load_state(session_id) or {
        "session": session_id, "transcript": transcript, "harness": harness, "project": project_name,
        "started": _now(), "peak": 0, "crossed_at": None, "reminded": False, "stop_blocked": False}
    if usage:
        state.update(tokens=usage["tokens"], window=usage["window"], model=usage["model"],
                     peak=max(state["peak"], usage["tokens"]), updated=_now())
    save(state)
    return state


def load_state(session_id):
    """Return the session's state, or None if it is missing or unreadable."""
    return _read(SESSIONS_DIR / f"{session_id}.json")


def save(state):
    """Write the state in one step, so a killed hook never leaves a half-written file."""
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    temporary = SESSIONS_DIR / f".{state['session']}.{os.getpid()}.tmp"
    temporary.write_text(json.dumps(state))
    os.replace(temporary, SESSIONS_DIR / f"{state['session']}.json")


def _all_states():
    states = (_read(p) for p in SESSIONS_DIR.glob("*.json")) if SESSIONS_DIR.exists() else ()
    return [s for s in states if s]


def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def latest_for(project_name):
    states = [s for s in _all_states() if s.get("project") == project_name and "tokens" in s]
    return max(states, key=lambda s: s.get("updated", ""), default=None)


def report():
    rows = []
    for state in _all_states():
        first = first_call_tokens(state["transcript"]) if os.path.exists(state["transcript"]) else None
        rows.append((state["started"][:16], state["harness"], state["project"] or "-", first,
                     state.get("peak", 0), state.get("window"),
                     bool(state.get("crossed_at") or state.get("compactions"))))
    return sorted(rows)


def _tail_lines(path):
    size = os.path.getsize(path)
    with open(path, "rb") as handle:
        handle.seek(max(0, size - TAIL_BYTES))
        lines = handle.read().decode("utf-8", errors="replace").splitlines()
    return lines[1:] if size > TAIL_BYTES else lines


def _claude_usage(line):
    if '"usage"' not in line or '"assistant"' not in line:
        return None
    try:
        event = json.loads(line)
    except ValueError:
        return None
    if event.get("type") != "assistant" or event.get("isSidechain"):
        return None
    message = event.get("message", {})
    usage = message.get("usage") or {}
    tokens = sum(usage.get(key, 0) for key in
                 ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    return (tokens, None, message.get("model")) if tokens else None


def _codex_usage(line):
    if '"token_count"' not in line:
        return None
    try:
        info = json.loads(line).get("payload", {}).get("info") or {}
    except ValueError:
        return None
    last = info.get("last_token_usage")
    if not last:
        return None
    return last["input_tokens"] + last["output_tokens"], info.get("model_context_window"), None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
