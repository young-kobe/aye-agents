"""Small git and GitHub helpers shared by worktree, status, and pr commands."""
import json
import os
import subprocess


class CommandError(RuntimeError):
    pass


def sh(*args, cwd=None, check=True, stdin=None):
    result = subprocess.run(list(args), capture_output=True, text=True, cwd=cwd, input=stdin, check=False)
    if check and result.returncode != 0:
        raise CommandError(f"{' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def git(*args, cwd=None, check=True):
    return sh("git", *args, cwd=cwd, check=check)


def main_root(cwd):
    """The main working tree of the repo that contains cwd, also from inside a worktree."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd)
    return os.path.dirname(common)


def graphql(query, cwd, **variables):
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        args += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    return json.loads(sh(*args, cwd=cwd))["data"]


def owner_and_name(cwd):
    full = sh("gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner", cwd=cwd)
    owner, name = full.split("/", 1)
    return owner, name
