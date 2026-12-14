"""Git hook checks. These work in every harness, and for people too.

- commit-msg: text policies on the new message.
- pre-commit: author and committer identity, secret files, public-repo leaks.
- pre-push: grants for the default branch and for force pushes, and a text
  and identity scan of every commit in the push.
"""
import os
import re
import subprocess
import sys

from aye import grants, publiccheck, textlint
from aye.config import policy_on, project_for

ZERO = "0" * 40
CONFIG_FILE_VARS = {"GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM"}
SECRET_FILE = re.compile(r"(^|/)(\.env(\.(?!example$)[^/]+)?|id_(rsa|ed25519|ecdsa)|[^/]+\.(pem|key|p12))$")


def git(*args, cwd=None):
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=False, cwd=cwd)
    return result.stdout.strip()


def expected_identity():
    """Read the identity from config files only. `git -c` and GIT_CONFIG_* overrides must not change it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_") or k in CONFIG_FILE_VARS}
    read = lambda key: subprocess.run(["git", "config", key], capture_output=True, text=True,
                                      check=False, env=env).stdout.strip()
    return read("user.name"), read("user.email")


def commit_msg(path, config):
    with open(path, encoding="utf-8") as handle:
        message = textlint.strip_git_comments(handle.read().split("# ------------------------ >8")[0])
    errors, warnings = textlint.lint_commit_message(message, config["policies"])
    return _report("commit-msg", errors, warnings)


def pre_commit(config):
    errors = []
    if policy_on(config, "identity"):
        errors += _identity_errors()
    staged = git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines()
    if policy_on(config, "git-safety"):
        errors += [f"Do not commit a secret file: {name}" for name in staged if SECRET_FILE.search(name)]
    project = project_for(config, os.getcwd())
    if project and project.get("public"):
        errors += publiccheck.scan_staged(config)
    return _report("pre-commit", errors, [])


def pre_push(lines, config):
    project = project_for(config, os.getcwd())
    name = project["name"] if project else None
    default_ref = f"refs/heads/{config['default_branch']}"
    errors = []
    for line in lines:
        local_ref, local_sha, remote_ref, remote_sha = line.split()
        if remote_ref == default_ref:
            errors += _default_branch_errors(local_sha, name, config)
        if local_sha == ZERO:
            continue
        if remote_sha != ZERO and _is_force(remote_sha, local_sha) and not grants.active("force-push", name):
            errors.append(f"{remote_ref}: this push rewrites history. It needs `aye grant add force-push 30m`.")
        errors += _scan_commits(local_sha, remote_sha, config)
    return _report("pre-push", errors, [])


def _default_branch_errors(local_sha, project_name, config):
    branch = config["default_branch"]
    if local_sha == ZERO:
        return [f"Do not delete {branch}."]
    if grants.active("push-main", project_name):
        return []
    return [f"Pushing to {branch} needs the owner grant `aye grant add push-main 2h`. "
            "To merge a PR, use `aye pr merge <number>`."]


def _is_force(remote_sha, local_sha):
    known = subprocess.run(["git", "cat-file", "-e", remote_sha], capture_output=True, check=False).returncode == 0
    if not known:
        return False
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", remote_sha, local_sha],
                              capture_output=True, check=False)
    return ancestor.returncode != 0


def _scan_commits(local_sha, remote_sha, config):
    # Commits that a remote already holds, such as the merge commits of the default branch, are not this push's commits.
    exclude = ([f"^{remote_sha}"] if remote_sha != ZERO else []) + ["--not", "--remotes"]
    log = git("log", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e", local_sha, *exclude)
    name, email = expected_identity()
    errors = []
    for record in filter(None, (r.strip() for r in log.split("\x1e"))):
        sha, author, author_email, committer, committer_email, message = record.split("\x1f", 5)
        short = sha[:8]
        text_errors, _ = textlint.lint_commit_message(message, config["policies"])
        errors += [f"{short}: {error}" for error in text_errors]
        if policy_on(config, "identity") and email and {author_email, committer_email} != {email}:
            errors.append(f"{short}: author {author} <{author_email}> or committer {committer} "
                          f"<{committer_email}> is not {name} <{email}>.")
    return errors


def _identity_errors():
    name, email = expected_identity()
    if not email:
        return []
    errors = []
    for role in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        ident = git("var", role)
        if f"{name} <{email}>" not in ident:
            errors.append(f"{role} is {ident.rsplit(' ', 2)[0]!r}. Use only {name} <{email}>.")
    return errors


def _report(hook, errors, warnings):
    for warning in warnings:
        print(f"aye {hook} warning: {warning}", file=sys.stderr)
    for error in errors:
        print(f"aye {hook}: {error}", file=sys.stderr)
    return 1 if errors else 0


def run_legacy(hook, args, stdin_text):
    """Run the repo's own .git/hooks/<hook> after ours, so core.hooksPath does not hide it."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    legacy = os.path.join(common, "hooks", hook)
    if not os.access(legacy, os.X_OK):
        return 0
    return subprocess.run([legacy, *args], input=stdin_text, text=True, check=False).returncode
