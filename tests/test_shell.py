import unittest

from aye.shell import segments


class ShellTests(unittest.TestCase):
    def test_compound_commands_split_so_each_part_is_checked(self):
        self.assertEqual([["cd", "x"], ["git", "push"], ["echo", "ok"]],
                         segments("cd x && git push; echo ok"))

    def test_unquoted_newlines_split_but_quoted_newlines_stay(self):
        self.assertEqual([["git", "status"], ["git", "commit", "-m", "a\nb"]],
                         segments('git status\ngit commit -m "a\nb"'))

    def test_wrappers_are_removed_so_they_cannot_hide_a_command(self):
        self.assertEqual([["git", "rebase", "main"]], segments("FOO=1 env -u X sudo timeout 5 git rebase main"))
        self.assertEqual([["dotnet", "test"]], segments("flock -w 9 /tmp/l dotnet test"))

    def test_bash_c_strings_are_parsed(self):
        self.assertEqual([["git", "push", "origin", "main"]], segments("bash -c 'git push origin main'"))
