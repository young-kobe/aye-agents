"""Create a feature worktree from the fresh remote default branch.

The main checkout often goes stale. Agents work in worktrees that start from
origin/<default> so each PR starts from current code and never stacks.
"""
import os

from aye.gitrepo import git, main_root


def create(branch, config, project, cwd, base=None):
    root = main_root(cwd)
    default = config["default_branch"]
    git("fetch", "--quiet", "origin", default, cwd=root)
    base = base or f"origin/{default}"
    folder = (project or {}).get("worktree_dir", config["worktree_dir"])
    path = os.path.join(root, folder, branch)
    git("worktree", "add", "--quiet", "-b", branch, path, base, cwd=root)
    return {"path": path, "branch": branch, "base": base, "base_sha": git("rev-parse", base, cwd=root)}
