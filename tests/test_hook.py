import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from aye import hook
from tests import PROJECT_DIR


def call(event):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = hook.pre_tool(json.dumps(event) if isinstance(event, dict) else event)
    return code, out.getvalue()


class HookAdapterTests(unittest.TestCase):
    def test_claude_and_codex_get_a_permission_decision_deny(self):
        code, out = call({"tool_name": "Bash", "tool_input": {"command": "git rebase main"}, "cwd": PROJECT_DIR})
        self.assertEqual(0, code)
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual("deny", decision["permissionDecision"])
        self.assertIn("rebase", decision["permissionDecisionReason"])

    def test_antigravity_gets_its_own_deny_shape_because_it_ignores_exit_codes(self):
        event = {"toolCall": {"name": "run_command", "args": {"CommandLine": "git rebase main"}}, "cwd": PROJECT_DIR}
        _, out = call(event)
        self.assertEqual("deny", json.loads(out)["decision"])

    def test_allowed_calls_print_nothing(self):
        _, out = call({"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": PROJECT_DIR})
        self.assertEqual("", out)

    def test_edit_tools_cannot_write_the_grants_file(self):
        from aye.grants import GRANTS_FILE
        _, out = call({"tool_name": "Write", "tool_input": {"file_path": str(GRANTS_FILE)}, "cwd": PROJECT_DIR})
        self.assertEqual("deny", json.loads(out)["hookSpecificOutput"]["permissionDecision"])

    def test_a_broken_event_fails_open_so_a_hook_bug_cannot_block_all_work(self):
        code, out = call("{not json")
        self.assertEqual((0, ""), (code, out))

    def test_session_start_reports_project_grants_and_memory(self):
        out = io.StringIO()
        with redirect_stdout(out):
            hook.session_start(json.dumps({"cwd": PROJECT_DIR}))
        context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
        self.assertIn("project proj", context)
        self.assertIn("Active grants", context)
