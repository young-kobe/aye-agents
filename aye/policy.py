"""Decide whether an agent tool call is allowed. Harness adapters call this.

Each check returns a list of findings. A finding is a short reason that the
hook shows to the model. An empty list means the call is allowed.
"""
import os
import re
import subprocess

from aye import grants, packs, textlint
from aye.config import policy_on, project_for
from aye.grants import GRANTS_FILE
from aye.shell import segments

GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
GH_TEXT_FLAGS = {"--title": "text", "-t": "text", "--body": "text", "-b": "text",
                 "--body-file": "file", "-F": "file"}
GH_TEXT_COMMANDS = {("pr", "create"), ("pr", "edit"), ("pr", "comment"), ("pr", "review"),
                    ("issue", "create"), ("issue", "edit"), ("issue", "comment")}
GRANT_FILE_WRITE = re.compile(r"(>|\btee\b|\bcp\b|\bmv\b)[^|;&]*grants\.json")
MIN_WATCH_INTERVAL = 60


def check_command(command, cwd, config):
    project = project_for(config, cwd)
    findings = []
    for argv in segments(command):
        findings += _check_segment(argv, cwd, config, project)
    findings += _check_project_guards(command, project)
    if GRANT_FILE_WRITE.search(command):
        findings.append("Only the owner changes grants. Ask the owner to run `aye grant add ...`.")
    return findings


def check_write(path, config):
    if os.path.realpath(path) == os.path.realpath(GRANTS_FILE):
        return ["Only the owner changes grants. Ask the owner to run `aye grant add ...`."]
    return []


def _check_segment(argv, cwd, config, project):
    name = os.path.basename(argv[0])
    if name == "git" and policy_on(config, "git-safety"):
        return _check_git(argv[1:], cwd, config, project)
    if name == "gh":
        return _check_gh(argv[1:], cwd, config)
    if name == "aye" and argv[1:3] == ["grant", "add"]:
        return ["Only the owner adds grants. Ask the owner to run this command with the `!` prefix."]
    return packs.check_direct(argv, project)


def _check_git(args, cwd, config, project):
    configs, index = [], 0
    while index < len(args) and args[index].startswith("-"):
        if args[index] in GIT_OPTIONS_WITH_VALUE and index + 1 < len(args):
            if args[index] == "-c":
                configs.append(args[index + 1])
            if args[index] == "-C":
                cwd = os.path.join(cwd, args[index + 1])
            index += 2
        else:
            index += 1
    if any(c.lower().startswith("core.hookspath") for c in configs):
        return ["Do not override core.hooksPath. The git hooks enforce the owner's rules."]
    if index >= len(args):
        return []
    sub, rest = args[index], args[index + 1:]
    if "--no-verify" in rest or (sub == "commit" and "-n" in rest):
        return ["Do not skip git hooks with --no-verify. Fix what the hook reports."]
    if sub == "rebase" and not {"--abort", "--quit"} & set(rest):
        return ["Do not rebase. Merge the default branch into the feature branch instead."]
    if sub == "stash" and _is_bare_stash(rest):
        return ["Do not use a bare git stash. Commit work in progress, or use a worktree."]
    if sub == "push":
        return _check_push(rest, cwd, config, project)
    return []


def _is_bare_stash(rest):
    if "-m" in rest or "--message" in rest:
        return False
    return not rest or rest[0] in ("push", "save") or rest[0].startswith("-")


def _check_push(rest, cwd, config, project):
    name = project["name"] if project else None
    findings = []
    forced = any(a in ("-f", "--force") or a.startswith("--force-with-lease") for a in rest)
    positional = [a for a in rest if not a.startswith("-")]
    refspecs = positional[1:]
    if forced or any(r.startswith("+") for r in refspecs):
        if not grants.active("force-push", name):
            findings.append("Force push needs an owner grant: `aye grant add force-push 30m`.")
    if "--all" in rest or "--mirror" in rest:
        findings.append("Push one branch at a time. Do not use --all or --mirror.")
    default = config["default_branch"]
    targets = [_push_target(r) for r in refspecs] or [_current_branch(cwd)]
    if default in targets and not grants.active("push-main", name):
        findings.append(f"Pushing to {default} needs an owner grant: `aye grant add push-main 4h`. "
                        f"To merge a PR, use `aye pr merge <number>`.")
    return findings


def _push_target(refspec):
    target = refspec.lstrip("+").split(":")[-1]
    return target.removeprefix("refs/heads/")


def _current_branch(cwd):
    result = subprocess.run(["git", "-C", cwd, "branch", "--show-current"],
                            capture_output=True, text=True, check=False)
    return result.stdout.strip()


def _check_gh(args, cwd, config):
    pair = tuple(args[:2])
    if pair == ("pr", "merge") or (args[:1] == ["api"] and _is_merge_api(args)):
        return ["Merge with `aye pr merge <number>`. It runs the merge gate first and needs the owner's `merge` grant."]
    if pair == ("run", "watch") and _watch_interval(args) < MIN_WATCH_INTERVAL:
        return [f"Use `gh run watch --interval {MIN_WATCH_INTERVAL}` or more. Fast polling uses up the API rate limit."]
    if pair in GH_TEXT_COMMANDS:
        return _lint_gh_text(args[2:], cwd, config)
    return []


def _is_merge_api(args):
    joined = " ".join(args)
    return bool(re.search(r"/merges?\b", joined)) or "mergePullRequest" in joined


def _watch_interval(args):
    for flag in ("--interval", "-i"):
        if flag in args and args.index(flag) + 1 < len(args):
            value = args[args.index(flag) + 1]
            return int(value) if value.isdigit() else 0
        for arg in args:
            if arg.startswith(flag + "="):
                value = arg.split("=", 1)[1]
                return int(value) if value.isdigit() else 0
    return 0


def _lint_gh_text(args, cwd, config):
    texts = []
    for index, arg in enumerate(args):
        flag, _, inline = arg.partition("=")
        kind = GH_TEXT_FLAGS.get(flag)
        if not kind:
            continue
        value = inline if inline else (args[index + 1] if index + 1 < len(args) else "")
        if kind == "file" and value not in ("", "-"):
            path = os.path.join(cwd, os.path.expanduser(value))
            value = _read_file(path)
        texts.append(value)
    return textlint.lint_text("\n".join(texts), config["policies"])


def _read_file(path):
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _check_project_guards(command, project):
    findings = []
    for guard in (project or {}).get("guards", []):
        if re.search(guard["pattern"], command) and not grants.active(guard["grant"], project["name"]):
            findings.append(f"{guard['reason']} This needs an owner grant: "
                            f"`aye grant add {guard['grant']} <duration> --project {project['name']}`.")
    return findings
