"""PR merge gate and merge.

The gate checks the exact PR head: CI, conflicts, review threads, authored
text, and commit identity. The merge runs `gh pr merge --merge
--match-head-commit`, so GitHub refuses it if the head moved after the gate.
It runs only while the owner's `merge` grant is active.
"""

from aye import grants, textlint
from aye.config import policy_on
from aye.gitcheck import expected_identity
from aye.gitrepo import CommandError, graphql, owner_and_name, sh

PR_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      number title body state isDraft baseRefName headRefName headRefOid mergeable
      headRepositoryOwner { login }
      commits(last: 100) { nodes { commit { oid message
        author { email } committer { email }
        statusCheckRollup { state } } } }
      comments(last: 100) { nodes { author { login } body } }
      reviews(last: 50) { nodes { author { login } body } }
      reviewThreads(first: 100) { nodes { isResolved } }
    }
  }
}"""


def fetch(number, cwd):
    owner, name = owner_and_name(cwd)
    data = graphql(PR_QUERY, cwd, owner=owner, name=name, number=number)
    pr = data["repository"]["pullRequest"]
    pr["_viewer"] = data["viewer"]["login"]
    pr["_owner"] = owner
    return pr


def gate(pr, config):
    """Return the list of reasons the PR is not ready to merge. Empty means ready."""
    problems = []
    if pr["state"] != "OPEN" or pr["isDraft"]:
        problems.append(f"The PR is {pr['state'].lower()}{' and a draft' if pr['isDraft'] else ''}.")
    if pr["baseRefName"] != config["default_branch"]:
        problems.append(f"The base is {pr['baseRefName']}, not {config['default_branch']}.")
    if pr["mergeable"] == "CONFLICTING":
        problems.append("The PR has merge conflicts. Merge the default branch into it and resolve them.")
    commits = [node["commit"] for node in pr["commits"]["nodes"]]
    head = next((c for c in commits if c["oid"] == pr["headRefOid"]), None)
    rollup = head and head["statusCheckRollup"]
    if not rollup:
        problems.append("The exact head commit has no CI result.")
    elif rollup["state"] != "SUCCESS":
        problems.append(f"CI on the exact head is {rollup['state']}.")
    open_threads = sum(1 for t in pr["reviewThreads"]["nodes"] if not t["isResolved"])
    if open_threads:
        problems.append(f"{open_threads} review threads are unresolved.")
    problems += _text_problems(pr, commits, config)
    if policy_on(config, "identity"):
        problems += _identity_problems(commits)
    return problems


def merge(pr, config, project, cwd, keep_branch=False):
    """Merge on GitHub, but only at the exact head that passed the gate."""
    name = project["name"] if project else None
    if not grants.active("merge", name):
        raise CommandError("Merging needs the owner's grant. Ask the owner to run `! aye grant add merge 2h`.")
    args = ["gh", "pr", "merge", str(pr["number"]), "--merge", "--match-head-commit", pr["headRefOid"]]
    if not keep_branch:
        args.append("--delete-branch")
    sh(*args, cwd=cwd)
    return sh("gh", "pr", "view", str(pr["number"]), "--json", "mergeCommit", "-q", ".mergeCommit.oid", cwd=cwd)


def _text_problems(pr, commits, config):
    policies = config["policies"]
    problems = [f"PR title or body: {e}" for e in textlint.lint_text(f"{pr['title']}\n{pr['body']}", policies)]
    authored = [n for n in pr["comments"]["nodes"] + pr["reviews"]["nodes"]
                if n["author"] and n["author"]["login"] == pr["_viewer"]]
    for node in authored:
        problems += [f"Your PR comment: {e}" for e in textlint.lint_text(node["body"], policies)]
    for commit in commits:
        errors, _ = textlint.lint_commit_message(commit["message"], policies)
        problems += [f"Commit {commit['oid'][:8]}: {e}" for e in errors]
    return problems


def _identity_problems(commits):
    _, email = expected_identity()
    if not email:
        return []
    return [f"Commit {c['oid'][:8]} has author {c['author']['email']} and committer {c['committer']['email']}, "
            f"not only {email}." for c in commits if {c["author"]["email"], c["committer"]["email"]} != {email}]
