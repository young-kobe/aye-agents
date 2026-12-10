"""Agent harness hooks. One engine, one thin adapter for each harness.

Input shapes (stdin JSON):
- Claude Code and Codex: tool_name "Bash" with tool_input.command.
- Antigravity: toolCall.name "run_command" with toolCall.args.CommandLine.

A deny goes out as exit 0 plus JSON in the shape each harness reads.
Antigravity fails open on exit 2, so this module never relies on exit codes.
A bug in this module must not block all work, so errors allow the call and go to a log.
"""
import json
import os
import sys
import traceback
from datetime import datetime, timezone

from aye import checkpoint, context, grants, run
from aye.config import STATE_DIR, load, project_for
from aye.grants import GRANTS_FILE
from aye.policy import check_command

SHELL_TOOLS = {"Bash", "run_command"}


def pre_tool(raw):
    try:
        event = json.loads(raw)
        config = load()
        harness, tool, args, cwd = _normalize(event)
        findings = _findings(tool, args, cwd, config)
    except Exception:  # noqa: BLE001 - a hook bug must fail open, and the log keeps the trace
        _log_error()
        return 0
    if findings:
        _deny(harness, "\n".join(findings))
    return 0


def session_start(raw):
    try:
        event = json.loads(raw) if raw.strip() else {}
        config = load()
        text = _session_context(config, event.get("cwd") or os.getcwd())
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    try:
        text += _auto_resume(event, config)
    except Exception:  # noqa: BLE001 - the base context still goes out
        _log_error()
    _emit_context("SessionStart", text)
    return 0


def prompt(raw):
    """UserPromptSubmit: remind the agent once when context passes the checkpoint threshold."""
    try:
        state, limit, project = _measure(json.loads(raw))
        if not state or not limit or state["reminded"]:
            return 0
        state["reminded"] = True
        context.save(state)
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    _emit_context("UserPromptSubmit", _reminder(state, limit, project))
    return 0


def stop(raw):
    """Stop: block the end of a turn once if context passed the threshold and no checkpoint was saved since."""
    try:
        event = json.loads(raw)
        state, limit, project = _measure(event)
        if event.get("stop_hook_active") or not state or not limit or state["stop_blocked"] or not project:
            return 0
        if _checkpoint_saved_since(project, state["crossed_at"]):
            return 0
        state["stop_blocked"] = True
        context.save(state)
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    print(json.dumps({"decision": "block", "reason": (
        "Context passed the checkpoint threshold and no checkpoint was saved since then. "
        "Save the checkpoint now with the aye-checkpoint skill, tell the owner to continue in a fresh session, then stop.")}))
    return 0


def _measure(event):
    """Record usage for the session. Return (state, threshold if crossed else None, project)."""
    config = load()
    project = project_for(config, event.get("cwd") or os.getcwd())
    transcript = event.get("transcript_path")
    if not transcript or not os.path.exists(transcript):
        return None, None, project
    usage = context.measure(transcript, config)
    harness = "codex" if "/.codex/" in transcript else "claude"
    state = context.record(event.get("session_id", "unknown"), transcript, harness,
                           project["name"] if project else None, usage)
    if not usage:
        return state, None, project
    limit = context.threshold(usage["window"], config)
    if usage["tokens"] < limit:
        return state, None, project
    if not state["crossed_at"]:
        state["crossed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        context.save(state)
    return state, limit, project


def _reminder(state, limit, project):
    percent = state["tokens"] * 100 // state["window"]
    where = "with the aye-checkpoint skill" if project else "in a short handoff note for the owner"
    return (f"Context is at {state['tokens'] // 1000}k tokens ({percent}% of {state['window'] // 1000}k). "
            f"The checkpoint threshold is {limit // 1000}k. Finish the current step, save a checkpoint {where}, "
            "and tell the owner to continue in a fresh session. After /clear the checkpoint loads by itself.")


def _checkpoint_saved_since(project, moment):
    path = checkpoint.path_for(project["name"])
    if not path.exists() or not moment:
        return False
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) >= datetime.fromisoformat(moment)


def _auto_resume(event, config):
    """After /clear or a compaction, put the recent checkpoint into the new context."""
    source = event.get("source")
    project = project_for(config, event.get("cwd") or os.getcwd())
    if source not in ("clear", "compact") or not project:
        return ""
    path = checkpoint.path_for(project["name"])
    if not path.exists():
        return ""
    if source == "compact":
        state = context.load_state(event.get("session_id", ""))
        if not state or not _checkpoint_saved_since(project, state.get("crossed_at")):
            return (f" This session saved no checkpoint before the compaction. The project checkpoint at {path} "
                    "may belong to another session, so it was not loaded.")
    age_hours = (datetime.now(timezone.utc).timestamp() - path.stat().st_mtime) / 3600
    if age_hours > config["context"]["resume_max_age_hours"]:
        return f" A checkpoint exists but is {int(age_hours)} hours old, so it was not loaded. Read it only if the owner asks."
    return (f"\n\nCheckpoint loaded automatically after {source} (written {checkpoint.age(path)} ago). "
            f"Check the real state before you act on it.\n\n{path.read_text(encoding='utf-8')}")


def _emit_context(event_name, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": text}}))


def _normalize(event):
    if "toolCall" in event:
        call = event["toolCall"]
        return "antigravity", call.get("name", ""), call.get("args", {}), event.get("cwd") or os.getcwd()
    return "claude-or-codex", event.get("tool_name", ""), event.get("tool_input", {}), event.get("cwd") or os.getcwd()


def _findings(tool, args, cwd, config):
    if tool in SHELL_TOOLS:
        command = args.get("command") or args.get("CommandLine") or ""
        return check_command(command, cwd, config)
    if str(GRANTS_FILE) in json.dumps(args):
        return ["Only the owner changes grants. Ask the owner to run `aye grant add ...`."]
    return []


def _deny(harness, reason):
    print(reason, file=sys.stderr)
    if harness == "antigravity":
        print(json.dumps({"decision": "deny", "reason": reason}))
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))


def _session_context(config, cwd):
    project = project_for(config, cwd)
    name = project["name"] if project else None
    lines = [f"aye: project {name or 'none'}."]
    active = [g for g in grants.load() if g["project"] in (None, name)
              and datetime.fromisoformat(g["expires"]) > datetime.now(timezone.utc)]
    lines.append("Active grants: " + (", ".join(f"{g['scope']} until {g['expires']}" for g in active) or "none") + ".")
    soon = grants.expiring()
    if soon:
        lines.append("Grants that expire within 48 hours: " + ", ".join(g["scope"] for g in soon) + ".")
    resume = checkpoint.path_for(name) if name else None
    if resume and resume.exists():
        lines.append(f"Resume checkpoint: {resume} (updated {checkpoint.age(resume)} ago). Read it only when resuming.")
    slots, review = config["slots"], config["review"]
    lines.append(f"Slots: {slots['local_builders']} local builder, {slots['local_readers']} local read-only, "
                 f"{slots['cloud']} cloud. Review cap: {review['max_rounds']} rounds.")
    if project and project.get("notes"):
        lines.append(f"Private project notes: {os.path.expanduser(project['notes'])}. Read them before deploys or production work.")
    available = run.mem_available_mib()
    if available is not None:
        lines.append(f"Free memory: {available} MiB. Machine lock: {run.lock_holder(config['machine']['lock']) or 'free'}.")
    return " ".join(lines)


def _log_error():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STATE_DIR / "hook-errors.log", "a", encoding="utf-8") as handle:
        handle.write(f"{datetime.now(timezone.utc).isoformat()}\n{traceback.format_exc()}\n")
