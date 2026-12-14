import os
import subprocess
import tempfile
import unittest

from aye import grants
from aye.config import REPO
from tests import PROJECT_DIR

ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(repo, *args, check=True):
    return subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, check=check)


class GitHookTests(unittest.TestCase):
    def setUp(self):
        grants.save([])
        self.remote = tempfile.mkdtemp(dir=PROJECT_DIR)
        git(self.remote, "init", "-q", "--bare", "-b", "main")
        self.repo = tempfile.mkdtemp(dir=PROJECT_DIR)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.name", "Owner")
        git(self.repo, "config", "user.email", "owner@example.com")
        git(self.repo, "remote", "add", "origin", self.remote)
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Start the repo")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "config", "core.hooksPath", str(REPO / "githooks"))

    def test_commit_with_attribution_is_rejected(self):
        result = git(self.repo, "commit", "--allow-empty", "-m", "Add x\n\nCo-Authored-By: Bot <b@example.com>",
                     check=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("attribution", result.stderr)

    def test_commit_with_another_identity_is_rejected(self):
        result = git(self.repo, "-c", "user.name=Claude", "commit", "--allow-empty", "-m", "Add x", check=False)
        self.assertNotEqual(0, result.returncode)

    def test_secret_files_cannot_be_committed(self):
        with open(os.path.join(self.repo, ".env"), "w", encoding="utf-8") as handle:
            handle.write("TOKEN=1\n")
        git(self.repo, "add", ".env")
        self.assertNotEqual(0, git(self.repo, "commit", "-m", "Add env", check=False).returncode)

    def test_push_to_main_needs_a_grant_and_feature_push_does_not(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Add x")
        self.assertNotEqual(0, git(self.repo, "push", "origin", "main", check=False).returncode)
        self.assertEqual(0, git(self.repo, "push", "-q", "origin", "main:feature-x", check=False).returncode)
        grants.add("push-main", grants.parse_expiry("1h"), "proj")
        self.assertEqual(0, git(self.repo, "push", "-q", "origin", "main", check=False).returncode)

    def test_force_push_needs_a_grant(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Add x")
        git(self.repo, "push", "-q", "origin", "main:feature-x")
        git(self.repo, "reset", "-q", "--hard", "HEAD~1")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Add y")
        self.assertNotEqual(0, git(self.repo, "push", "-f", "origin", "main:feature-x", check=False).returncode)

    def test_merging_the_default_branch_does_not_scan_its_commits_but_still_scans_ours(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Add x")
        git(self.repo, "push", "-q", "origin", "main:feature-x")
        git(self.repo, "branch", "-q", "feature-x")
        # The hosting service makes merge commits on main with its own identity.
        git(self.repo, "-c", "core.hooksPath=/dev/null", "-c", "user.name=GitHub", "-c", "user.email=noreply@github.com",
            "commit", "-q", "--allow-empty", "-m", "Merge pull request #1")
        git(self.repo, "-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "feature-x")
        git(self.repo, "merge", "-q", "--no-edit", "--no-ff", "main")
        self.assertEqual(0, git(self.repo, "push", "-q", "origin", "feature-x", check=False).returncode)
        git(self.repo, "-c", "core.hooksPath=/dev/null", "-c", "user.name=Claude", "-c", "user.email=claude@example.com", "commit", "-q", "--allow-empty",
            "-m", "Add y")
        self.assertNotEqual(0, git(self.repo, "push", "origin", "feature-x", check=False).returncode)

    def test_push_scans_commits_made_without_hooks(self):
        git(self.repo, "-c", "core.hooksPath=/dev/null", "commit", "-q", "--allow-empty",
            "-m", "Add x — fast")
        result = git(self.repo, "push", "origin", "main:feature-x", check=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("dash", result.stderr)
