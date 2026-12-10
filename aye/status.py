"""One compact view of repo, PRs, worktrees, machine, grants, and checkpoint.

The owner asks "what is our status" many times a day. This answers the
deterministic part with one GraphQL call and local git reads. The agent adds
its own view of running subagents and pending decisions.
"""
import os

from aye import checkpoint, grants, run
from aye.gitrepo import CommandError, git, graphql, main_root, owner_and_name

PR_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 30, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes {
        number title isDraft headRefName mergeable
        reviewThreads(first: 100) { nodes { isResolved } }
        commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
      }
    }
  }
}"""


def report(config, project, cwd):
    sections = [_repo(config, cwd), _prs(cwd), _machine(config), _grants(project), _checkpoint(project)]
    return "\n\n".join(section for section in sections if section)


def _repo(config, cwd):
    root = main_root(cwd)
    default = config["default_branch"]
    git("fetch", "--quiet", "origin", default, cwd=root, check=False)
    ahead_behind = git("rev-list", "--left-right", "--count", f"{default}...origin/{default}", cwd=root, check=False)
    lines = [f"Repo {root}"]
    if ahead_behind:
        ahead, behind = ahead_behind.split()
        lines.append(f"  local {default}: {ahead} ahead, {behind} behind origin/{default}")
    for path, branch in _worktrees(root):
        if path == root:
            continue
        dirty = git("status", "--porcelain", cwd=path, check=False)
        counts = git("rev-list", "--left-right", "--count", f"HEAD...origin/{default}", cwd=path, check=False)
        ahead, behind = counts.split() if counts else ("?", "?")
        state = "dirty" if dirty else "clean"
        lines.append(f"  worktree {branch or '(detached)'}: {state}, {ahead} ahead, {behind} behind, {os.path.relpath(path, root)}")
    return "\n".join(lines)


def _worktrees(root):
    path, out = None, []
    for line in git("worktree", "list", "--porcelain", cwd=root).splitlines():
        if line.startswith("worktree "):
            path = line.split(" ", 1)[1]
            out.append([path, ""])
        elif line.startswith("branch ") and out:
            out[-1][1] = line.split(" ", 1)[1].removeprefix("refs/heads/")
    return out


def _prs(cwd):
    try:
        owner, name = owner_and_name(cwd)
        nodes = graphql(PR_QUERY, cwd, owner=owner, name=name)["repository"]["pullRequests"]["nodes"]
    except (CommandError, KeyError) as error:
        return f"Open PRs: unavailable ({error})"
    if not nodes:
        return "Open PRs: none"
    lines = ["Open PRs"]
    for pr in nodes:
        rollup = pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"] if pr["commits"]["nodes"] else None
        ci = rollup["state"] if rollup else "NO CHECKS"
        open_threads = sum(1 for t in pr["reviewThreads"]["nodes"] if not t["isResolved"])
        draft = " draft" if pr["isDraft"] else ""
        lines.append(f"  #{pr['number']} {pr['headRefName']}: CI {ci}, {pr['mergeable'].lower()}, "
                     f"{open_threads} open threads{draft}. {pr['title']}")
    return "\n".join(lines)


def _machine(config):
    available = run.mem_available_mib()
    holder = run.lock_holder(config["machine"]["lock"]) or "free"
    return f"Machine: {available} MiB free (floor {config['machine']['min_available_mib']}). Heavy lock: {holder}."


def _grants(project):
    name = project["name"] if project else None
    active = [g for g in grants.load() if g["project"] in (None, name) and grants.active(g["scope"], name)]
    if not active:
        return "Grants: none active"
    return "Grants: " + ", ".join(f"{g['scope']} until {g['expires']}" for g in active)


def _checkpoint(project):
    if not project:
        return ""
    path = checkpoint.path_for(project["name"])
    return f"Checkpoint: {path} ({checkpoint.age(path)} old)" if path.exists() else "Checkpoint: none"
