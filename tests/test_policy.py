import os
import subprocess
import tempfile
import unittest

from aye import grants
from aye.config import load
from aye.policy import check_command, check_write
from tests import PROJECT_DIR


def denied(command, cwd=PROJECT_DIR):
    return check_command(command, cwd, load())


class GitSafetyTests(unittest.TestCase):
    def setUp(self):
        grants.save([])

    def test_rebase_is_denied_because_the_workflow_merges_main_into_branches(self):
        self.assertTrue(denied("git rebase origin/main"))
        self.assertEqual([], denied("git rebase --abort"))

    def test_bare_stash_is_denied_but_named_stash_is_allowed(self):
        self.assertTrue(denied("git stash"))
        self.assertTrue(denied("git stash -u"))
        self.assertEqual([], denied("git stash push -m wip-tests"))
        self.assertEqual([], denied("git stash list"))

    def test_hook_bypass_is_denied_because_hooks_enforce_owner_rules(self):
        self.assertTrue(denied("git commit --no-verify -m x"))
        self.assertTrue(denied("git -c core.hooksPath=/dev/null commit -m x"))

    def test_push_to_main_needs_the_push_main_grant(self):
        self.assertTrue(denied("git push origin main"))
        self.assertTrue(denied("git push origin HEAD:refs/heads/main"))
        self.assertEqual([], denied("git push origin feature-x"))
        grants.add("push-main", grants.parse_expiry("1h"), "proj")
        self.assertEqual([], denied("git push origin main"))

    def test_bare_push_from_main_checkout_needs_the_grant(self):
        repo = tempfile.mkdtemp(dir=PROJECT_DIR)
        subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
        self.assertTrue(denied("git push", cwd=repo))

    def test_force_push_needs_the_force_push_grant(self):
        self.assertTrue(denied("git push --force-with-lease origin feature-x"))
        self.assertTrue(denied("git push origin +feature-x"))
        grants.add("force-push", grants.parse_expiry("30m"), "proj")
        self.assertEqual([], denied("git push -f origin feature-x"))

    def test_expired_grant_does_not_allow(self):
        grants.add("push-main", grants.parse_expiry("2000-01-01T00:00:00Z"), "proj")
        self.assertTrue(denied("git push origin main"))


class GitHubTests(unittest.TestCase):
    def test_direct_merge_is_denied_so_every_merge_passes_the_gate(self):
        self.assertTrue(denied("gh pr merge 12 --merge"))
        self.assertTrue(denied("gh api -X PUT repos/o/r/pulls/12/merge"))

    def test_run_watch_needs_a_slow_interval_to_protect_the_rate_limit(self):
        self.assertTrue(denied("gh run watch 123"))
        self.assertTrue(denied("gh run watch 123 --interval 3"))
        self.assertEqual([], denied("gh run watch 123 --interval 60"))

    def test_pr_text_is_linted_before_it_reaches_github(self):
        self.assertTrue(denied('gh pr create --title "Add x" --body "Done — ship it"'))
        self.assertTrue(denied('gh pr comment 4 -b "Generated with [Claude Code](https://claude.ai/code)"'))
        body = os.path.join(PROJECT_DIR, "body.md")
        with open(body, "w", encoding="utf-8") as handle:
            handle.write("Co-Authored-By: Bot <b@example.com>\n")
        self.assertTrue(denied("gh pr edit 4 --body-file body.md"))
        self.assertEqual([], denied('gh pr create --title "Add x" --body "Adds x. Verification: tests pass."'))


class OwnerOnlyAndProjectTests(unittest.TestCase):
    def setUp(self):
        grants.save([])

    def test_agents_cannot_grant_themselves_permissions(self):
        self.assertTrue(denied("aye grant add merge 2h"))
        self.assertTrue(denied(f"echo [] > {grants.GRANTS_FILE}"))
        self.assertTrue(check_write(str(grants.GRANTS_FILE), load()))
        self.assertEqual([], denied("aye grant list"))

    def test_heavy_dotnet_must_go_through_the_bounded_runner_in_dotnet_projects(self):
        self.assertTrue(denied("dotnet test Some.sln"))
        self.assertEqual([], denied("aye run dotnet test --filter FullyQualifiedName~X"))
        self.assertEqual([], denied("dotnet --info"))
        self.assertEqual([], denied("dotnet test x.sln", cwd=tempfile.gettempdir()))

    def test_project_guards_need_their_grant(self):
        command = "ssh -i key agent@host ops deploy abc123"
        self.assertTrue(denied(command))
        grants.add("deploy", grants.parse_expiry("1h"), "proj")
        self.assertEqual([], denied(command))
        self.assertEqual([], denied("ssh agent@host ops status"))
