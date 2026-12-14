"""Command line entry point: `aye <command>`."""
import argparse
import json
import os
import sys

from aye import checkpoint, context, gitcheck, grants, hook, install, pr, publiccheck, run, status, textlint, worktree
from aye.config import load, project_for
from aye.gitrepo import CommandError


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        return args.handler(args) or 0
    except CommandError as error:
        print(f"aye: {error}", file=sys.stderr)
        return 1


def _context():
    config = load()
    return config, project_for(config, os.getcwd())


def cmd_run(args):
    config, project = _context()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    return run.run(command, config, project, allow_full=args.allow_full)


def cmd_grant(args):
    _, project = _context()
    name = args.project or (project["name"] if project else None)
    if args.action == "add":
        grant = grants.add(args.scope, grants.parse_expiry(args.duration), None if args.everywhere else name, args.note)
        print(f"Granted {grant['scope']} for {grant['project'] or 'all projects'} until {grant['expires']}.")
    elif args.action == "revoke":
        print(f"Removed {grants.revoke(args.scope, None if args.everywhere else name)} grant(s).")
    elif args.action == "check":
        return 0 if grants.active(args.scope, name) else 1
    else:
        for grant in grants.load():
            print(f"{grant['scope']:<12} {grant['project'] or '*':<16} until {grant['expires']}  {grant['note']}")
    return 0


def cmd_worktree(args):
    config, project = _context()
    print(json.dumps(worktree.create(args.branch, config, project, os.getcwd(), args.base), indent=2))


def cmd_status(_args):
    config, project = _context()
    print(status.report(config, project, os.getcwd()))


def cmd_pr(args):
    config, project = _context()
    data = pr.fetch(args.number, os.getcwd())
    problems = pr.gate(data, config)
    for problem in problems:
        print(f"not ready: {problem}")
    if problems:
        return 1
    if args.action == "gate":
        print(f"#{args.number} is ready to merge at {data['headRefOid'][:8]}.")
        return 0
    sha = pr.merge(data, config, project, os.getcwd(), keep_branch=args.keep_branch)
    print(f"Merged #{args.number} as {sha[:8]}.")
    return 0


def cmd_lint(args):
    config, _ = _context()
    text = open(args.file, encoding="utf-8").read() if args.file else sys.stdin.read()
    errors = textlint.lint_text(text, config["policies"])
    for error in errors:
        print(error)
    return 1 if errors else 0


def cmd_check_public(_args):
    config, _ = _context()
    findings = publiccheck.scan_tracked(config)
    for finding in findings:
        print(finding)
    return 1 if findings else 0


def cmd_checkpoint(_args):
    _, project = _context()
    if not project:
        raise CommandError("This folder is not a configured project.")
    print(checkpoint.path_for(project["name"]))


def cmd_context(args):
    config, project = _context()
    if args.action == "report":
        print(f"{'started':16} {'harness':7} {'project':14} {'call 1':>8} {'peak':>8} {'window':>8} crossed")
        for started, harness, name, first, peak, window, crossed in context.report():
            print(f"{started:16} {harness:7} {name:14} {first or '-':>8} {peak:>8} {window or '-':>8} {'yes' if crossed else 'no'}")
        return 0
    state = context.latest_for(project["name"] if project else None)
    if not state:
        raise CommandError("No measured session for this project yet. The hooks record one on each prompt.")
    limit = context.threshold(state["window"], config)
    print(f"{state['tokens']:,} tokens of {state['window']:,} ({state['tokens'] * 100 // state['window']}%). "
          f"Checkpoint threshold: {limit:,}. Session {state['session'][:8]} ({state['harness']}).")
    return 0


def cmd_hook(args):
    raw = sys.stdin.read()
    handlers = {"pre-tool": hook.pre_tool, "session-start": hook.session_start, "prompt": hook.prompt, "stop": hook.stop,
                "post-tool": hook.post_tool, "pre-compact": hook.pre_compact}
    return handlers[args.event](raw)


def cmd_githook(args):
    config = load()
    stdin_text = "" if sys.stdin.isatty() else sys.stdin.read()
    if args.name == "commit-msg":
        code = gitcheck.commit_msg(args.args[0], config)
    elif args.name == "pre-commit":
        code = gitcheck.pre_commit(config)
    else:
        code = gitcheck.pre_push(stdin_text.splitlines(), config)
    return code or gitcheck.run_legacy(args.name, args.args, stdin_text)


def cmd_install(args):
    harnesses = args.harness.split(",") if args.harness else list(install.HARNESSES)
    for line in install.Installer(args.dry_run).run(args.overlay, harnesses):
        print(line)


def _parser():
    parser = argparse.ArgumentParser(prog="aye", description="Agent workflow guardrails and helpers.")
    sub = parser.add_subparsers(required=True, metavar="command")

    p = sub.add_parser("run", help="run a heavy command under the machine lock and memory guard")
    p.add_argument("--allow-full", action="store_true", help="allow a full test suite (owner approval)")
    p.add_argument("command", nargs=argparse.REMAINDER)
    p.set_defaults(handler=cmd_run)

    p = sub.add_parser("grant", help="owner-only time-boxed permissions")
    p.add_argument("action", choices=["add", "list", "revoke", "check"])
    p.add_argument("scope", nargs="?")
    p.add_argument("duration", nargs="?", help="90m, 4h, 7d, or an ISO time")
    p.add_argument("--project")
    p.add_argument("--everywhere", action="store_true", help="apply to all projects")
    p.add_argument("--note", default="")
    p.set_defaults(handler=cmd_grant)

    p = sub.add_parser("worktree", help="create a worktree for a new branch from origin/<default>")
    p.add_argument("branch")
    p.add_argument("--base")
    p.set_defaults(handler=cmd_worktree)

    sub.add_parser("status", help="repo, PRs, worktrees, machine, grants").set_defaults(handler=cmd_status)

    p = sub.add_parser("pr", help="merge gate and merge")
    p.add_argument("action", choices=["gate", "merge"])
    p.add_argument("number", type=int)
    p.add_argument("--keep-branch", action="store_true")
    p.set_defaults(handler=cmd_pr)

    p = sub.add_parser("lint", help="check text against the text policies")
    p.add_argument("file", nargs="?")
    p.set_defaults(handler=cmd_lint)

    sub.add_parser("check-public", help="scan tracked files for private data").set_defaults(handler=cmd_check_public)
    sub.add_parser("checkpoint", help="print this project's resume checkpoint path").set_defaults(handler=cmd_checkpoint)

    p = sub.add_parser("context", help="context window use for this project's latest session, or a report")
    p.add_argument("action", nargs="?", choices=["report"])
    p.set_defaults(handler=cmd_context)

    p = sub.add_parser("hook", help="agent harness hook entry point")
    p.add_argument("event", choices=["pre-tool", "session-start", "prompt", "stop", "post-tool", "pre-compact"])
    p.set_defaults(handler=cmd_hook)

    p = sub.add_parser("githook", help="git hook entry point")
    p.add_argument("name", choices=["commit-msg", "pre-commit", "pre-push"])
    p.add_argument("args", nargs="*")
    p.set_defaults(handler=cmd_githook)

    p = sub.add_parser("install", help="link aye into each harness")
    p.add_argument("--overlay", help="path to the private overlay repo")
    p.add_argument("--harness", help="comma list: claude,codex,antigravity")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(handler=cmd_install)
    return parser
