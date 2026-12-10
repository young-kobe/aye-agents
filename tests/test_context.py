import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout

from aye import checkpoint, context, hook
from aye.config import load
from tests import PROJECT_DIR, SANDBOX


def claude_line(tokens, sidechain=False, model="claude-opus-5-5"):
    usage = {"input_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": tokens - 20,
             "output_tokens": 10}
    return json.dumps({"type": "assistant", "isSidechain": sidechain, "message": {"model": model, "usage": usage}})


def codex_line(tokens, window):
    return json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {
        "last_token_usage": {"input_tokens": tokens - 5, "output_tokens": 5}, "model_context_window": window}}})


def transcript(*lines):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", dir=SANDBOX, delete=False)
    handle.write("\n".join(lines) + "\n")
    handle.close()
    return handle.name


def run_hook(handler, event):
    out = io.StringIO()
    with redirect_stdout(out):
        handler(json.dumps(event))
    return json.loads(out.getvalue()) if out.getvalue().strip() else None


class MeasureTests(unittest.TestCase):
    def test_claude_uses_the_last_main_thread_call_and_ignores_subagents(self):
        path = transcript(claude_line(50000), claude_line(90000), claude_line(999999, sidechain=True))
        usage = context.measure(path, load())
        self.assertEqual(90000, usage["tokens"])
        self.assertEqual("claude-opus-5-5", usage["model"])

    def test_codex_reports_its_exact_window(self):
        usage = context.measure(transcript(codex_line(120000, 475000)), load())
        self.assertEqual((120000, 475000), (usage["tokens"], usage["window"]))

    def test_large_transcripts_are_read_from_the_end_only(self):
        filler = json.dumps({"type": "user", "pad": "x" * 1000})
        path = transcript(claude_line(1000), *([filler] * 3000), claude_line(70000))
        self.assertGreater(os.path.getsize(path), context.TAIL_BYTES)
        self.assertEqual(70000, context.measure(path, load())["tokens"])
        self.assertEqual(1000, context.first_call_tokens(path))

    def test_threshold_is_the_lower_of_the_token_cap_and_the_percentage(self):
        config = load()
        self.assertEqual(200000, context.threshold(1000000, config))
        self.assertEqual(100000, context.threshold(200000, config))


class ContextHookTests(unittest.TestCase):
    def setUp(self):
        self.session = f"s{time.time_ns()}"
        path = checkpoint.path_for("proj")
        if path.exists():
            path.unlink()

    def event(self, tokens, **extra):
        return {"session_id": self.session, "cwd": PROJECT_DIR,
                "transcript_path": transcript(claude_line(tokens)), **extra}

    def test_no_reminder_below_the_threshold(self):
        self.assertIsNone(run_hook(hook.prompt, self.event(150000)))

    def test_reminds_once_when_the_threshold_is_passed(self):
        first = run_hook(hook.prompt, self.event(210000))
        self.assertIn("checkpoint", first["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(run_hook(hook.prompt, self.event(220000)))

    def test_stop_is_blocked_once_until_a_checkpoint_is_saved(self):
        self.assertEqual("block", run_hook(hook.stop, self.event(210000))["decision"])
        self.assertIsNone(run_hook(hook.stop, self.event(215000)), "a second block would trap the agent")

    def test_stop_is_not_blocked_when_the_checkpoint_was_saved_after_crossing(self):
        run_hook(hook.prompt, self.event(210000))
        path = checkpoint.path_for("proj")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# checkpoint\n")
        self.assertIsNone(run_hook(hook.stop, self.event(215000)))

    def test_stop_never_blocks_while_a_stop_hook_is_already_active(self):
        self.assertIsNone(run_hook(hook.stop, self.event(210000, stop_hook_active=True)))


class AutoResumeTests(unittest.TestCase):
    def setUp(self):
        self.path = checkpoint.path_for("proj")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("# proj checkpoint\nNext: ship it\n")

    def start(self, source):
        return run_hook(hook.session_start, {"cwd": PROJECT_DIR, "source": source})["hookSpecificOutput"]["additionalContext"]

    def test_checkpoint_loads_after_clear_and_compaction(self):
        for source in ("clear", "compact"):
            self.assertIn("Next: ship it", self.start(source))

    def test_checkpoint_does_not_load_on_a_normal_start(self):
        self.assertNotIn("Next: ship it", self.start("startup"))

    def test_a_stale_checkpoint_is_not_loaded(self):
        old = time.time() - 48 * 3600
        os.utime(self.path, (old, old))
        text = self.start("clear")
        self.assertNotIn("Next: ship it", text)
        self.assertIn("hours old", text)
