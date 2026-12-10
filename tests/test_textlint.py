import unittest

from aye import textlint

ALL = ["no-attribution", "plain-text", "commit-style"]


class TextLintTests(unittest.TestCase):
    def test_ai_attribution_is_rejected_because_the_owner_is_the_only_author(self):
        for text in ["Fix x\n\nCo-Authored-By: Claude <noreply@anthropic.com>",  # aye-public: allow
                     "Body\n\nGenerated with [Claude Code](https://claude.ai/code)",
                     "Claude-Session: https://example.org/s/1"]:
            self.assertTrue(textlint.lint_text(text, ALL), text)

    def test_dashes_and_emoji_are_rejected_because_plain_text_is_required(self):
        self.assertTrue(textlint.lint_text("A — B", ALL))
        self.assertTrue(textlint.lint_text("Range 1–2", ALL))
        self.assertTrue(textlint.lint_text("Done ✅", ALL))
        self.assertEqual([], textlint.lint_text("Use a hyphen - or a colon: fine.", ALL))

    def test_policies_that_are_off_do_not_reject_text(self):
        self.assertEqual([], textlint.lint_text("A — B", ["no-attribution"]))

    def test_commit_subject_must_be_bare_imperative_without_type_prefix_or_period(self):
        errors, _ = textlint.lint_commit_message("fix: handle nulls", ALL)
        self.assertTrue(errors)
        errors, _ = textlint.lint_commit_message("Docs: update plan", ALL)
        self.assertTrue(errors)
        errors, _ = textlint.lint_commit_message("Handle nulls.", ALL)
        self.assertTrue(errors)
        errors, warnings = textlint.lint_commit_message("Handle null votes in the tally reader", ALL)
        self.assertEqual(([], []), (errors, warnings))

    def test_merge_subjects_follow_git_format_and_skip_style_rules(self):
        errors, _ = textlint.lint_commit_message("Merge pull request #5 from o/b", ALL)
        self.assertEqual([], errors)

    def test_long_subject_only_warns(self):
        errors, warnings = textlint.lint_commit_message("Add " + "x" * 90, ALL)
        self.assertEqual([], errors)
        self.assertTrue(warnings)
