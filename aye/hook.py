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
WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}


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


SUMMARY_INSTRUCTIONS = (
    "Write the summary in the aye checkpoint format, with these sections: Goal, State, In flight, "
    "Settled decisions, Owner questions, Next actions, Do not redo. Keep branch names, PR numbers, commit SHAs, "
    "file paths, and run IDs exact. Leave out tool output that the next actions do not need.")


def prompt(raw):
    """UserPromptSubmit: remind the agent when context passes the checkpoint threshold."""
    return _remind(raw, "UserPromptSubmit")


def post_tool(raw):
    """PostToolUse: note a checkpoint save by this session, and give the reminder inside a long turn."""
    return _remind(raw, "PostToolUse")


def _remind(raw, event_name):
    """Remind once for each crossing. A held compaction arms the reminder again."""
    try:
        event = json.loads(raw)
        state, limit, project = _measure(event)
        if state and project and event_name == "PostToolUse":
            _note_save(event, project, state)
        if not state or not limit or state["reminded"]:
            return 0
        if project and _saved_this_cycle(project, state):
            return 0
        state["reminded"] = True
        context.save(state)
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    _emit_context(event_name, _reminder(state, limit, project))
    return 0


def pre_compact(raw):
    """PreCompact: hold an automatic compaction until this session saved its checkpoint.

    The hold ends at the ceiling, so a session that never saves still compacts before the hard limit.
    A manual /compact is the owner's choice and is never held. A compaction that runs gets the
    summary instructions, so its summary has the checkpoint sections, unless the owner gave their own.
    """
    try:
        event = json.loads(raw)
        state, limit, project = _measure(event)
        owner_text = event.get("trigger") == "manual" and event.get("custom_instructions")
        hold = bool(event.get("trigger") == "auto" and state and limit and project
                    and not _saved_this_cycle(project, state)
                    and state["tokens"] < context.hold_ceiling(state["window"], load()))
        if hold:
            state.update(reminded=False, holds=state.get("holds", 0) + 1)
            context.save(state)
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    if hold:
        print(json.dumps({"decision": "block", "reason": (
            "Compaction is held until this session saves its checkpoint. Save it now to "
            f"{checkpoint.path_for(project['name'])} with the aye-checkpoint skill and the Write tool, then continue the work.")}))
    elif not owner_text:
        print(SUMMARY_INSTRUCTIONS)
    return 0


def stop(raw):
    """Stop: block the end of a turn once if context passed the threshold and no checkpoint was saved since."""
    try:
        event = json.loads(raw)
        state, limit, project = _measure(event)
        if event.get("stop_hook_active") or not state or not limit or state["stop_blocked"] or not project:
            return 0
        if _saved_this_cycle(project, state):
            return 0
        state["stop_blocked"] = True
        context.save(state)
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    print(json.dumps({"decision": "block", "reason": (
        "Context passed the checkpoint threshold and no checkpoint was saved since then. "
        f"Save the checkpoint now to {checkpoint.path_for(project['name'])} with the aye-checkpoint skill. "
        "Then continue the work, or stop if the work is done. " + AFTER_COMPACTION)}))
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
        if state["crossed_at"] and usage["tokens"] < state.get("crossed_limit", limit):
            # The context shrank below the threshold of the crossing, so a compaction ran. Start a new cycle.
            # A switch to a model with a larger window raises the threshold but shrinks nothing, so it does not count.
            state.update(crossed_at=None, reminded=False, stop_blocked=False, saved_mtime=None,
                         compactions=state.get("compactions", 0) + 1)
            context.save(state)
        return state, None, project
    if not state["crossed_at"]:
        state.update(crossed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), crossed_limit=limit)
        context.save(state)
    return state, limit, project


def _reminder(state, limit, project):
    percent = state["tokens"] * 100 // state["window"]
    head = (f"Context is at {state['tokens'] // 1000}k tokens ({percent}% of {state['window'] // 1000}k). "
            f"The checkpoint threshold is {limit // 1000}k. ")
    if not project:
        return head + "Finish the current step, write a short handoff note for the owner, then continue."
    return head + (f"Finish the current step, save a checkpoint to {checkpoint.path_for(project['name'])} "
                   "with the aye-checkpoint skill and the Write tool, then continue. " + AFTER_COMPACTION)


AFTER_COMPACTION = "The context compacts by itself. After a compaction, read the checkpoint if it is not in the context."


def _note_save(event, project, state):
    """Record a checkpoint write by this session, so a save by another session never counts for it.

    Only a file write tool with the exact path counts. A shell command that names the path may only read it.
    """
    path = checkpoint.path_for(project["name"])
    target = (event.get("tool_input") or {}).get("file_path")
    if event.get("tool_name") not in WRITE_TOOLS or not target or not path.exists():
        return
    if os.path.realpath(target) != os.path.realpath(path):
        return
    state["saved_mtime"] = path.stat().st_mtime
    context.save(state)


def _saved_this_cycle(project, state):
    """True when this session wrote the checkpoint after the crossing, and no other session wrote it since.

    Codex has no PostToolUse hook from aye, so for Codex the file time alone counts.
    """
    if state.get("harness") == "codex":
        return _checkpoint_saved_since(project, state.get("crossed_at"))
    path, saved = checkpoint.path_for(project["name"]), state.get("saved_mtime")
    if not saved or not state.get("crossed_at") or not path.exists() or path.stat().st_mtime != saved:
        return False
    return datetime.fromtimestamp(saved, timezone.utc) >= datetime.fromisoformat(state["crossed_at"])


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
        if not state or not _saved_this_cycle(project, state):
            return (f" This session saved no checkpoint before the compaction, or another session wrote the file since. "
                    f"The project checkpoint at {path} may belong to another session, so it was not loaded.")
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
