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

from aye import checkpoint, grants, run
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
        context = _session_context(config, event.get("cwd") or os.getcwd())
    except Exception:  # noqa: BLE001 - see pre_tool
        _log_error()
        return 0
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))
    return 0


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
