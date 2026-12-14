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


def note_write(event):
    """Send the PostToolUse event that a Write of the checkpoint makes, as a real save does."""
    path = str(checkpoint.path_for("proj"))
    return run_hook(hook.post_tool, {**event, "tool_name": "Write", "tool_input": {"file_path": path}})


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
        note_write(self.event(212000))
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

    def test_checkpoint_loads_after_clear_because_the_owner_chose_a_fresh_start(self):
        self.assertIn("Next: ship it", self.start("clear"))

    def test_checkpoint_does_not_load_on_a_normal_start(self):
        self.assertNotIn("Next: ship it", self.start("startup"))

    def test_a_stale_checkpoint_is_not_loaded(self):
        old = time.time() - 48 * 3600
        os.utime(self.path, (old, old))
        text = self.start("clear")
        self.assertNotIn("Next: ship it", text)
        self.assertIn("hours old", text)


class ReviewRoundOneTests(unittest.TestCase):
    """Guards from the first review: a bad state file, an early checkpoint, and another session's checkpoint."""

    def setUp(self):
        self.session = f"r{time.time_ns()}"
        self.checkpoint = checkpoint.path_for("proj")
        if self.checkpoint.exists():
            self.checkpoint.unlink()

    def event(self, tokens, **extra):
        return {"session_id": self.session, "cwd": PROJECT_DIR,
                "transcript_path": transcript(claude_line(tokens)), **extra}

    def write_checkpoint(self, mtime=None):
        self.checkpoint.parent.mkdir(parents=True, exist_ok=True)
        self.checkpoint.write_text("# proj checkpoint\\nNext: ship it\\n")
        if mtime:
            os.utime(self.checkpoint, (mtime, mtime))

    def test_a_half_written_state_file_does_not_turn_off_the_reminder(self):
        context.SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        (context.SESSIONS_DIR / f"{self.session}.json").write_text('{"session": ')
        self.assertIsNotNone(run_hook(hook.prompt, self.event(210000)))

    def test_report_skips_unreadable_state_files(self):
        context.SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        (context.SESSIONS_DIR / "broken.json").write_text("")
        run_hook(hook.prompt, self.event(1000))
        self.assertTrue(context.report())

    def test_a_checkpoint_saved_before_the_crossing_does_not_satisfy_the_stop_guard(self):
        self.write_checkpoint(mtime=time.time() - 600)
        self.assertEqual("block", run_hook(hook.stop, self.event(210000))["decision"])

    def start(self, source):
        return run_hook(hook.session_start, {"cwd": PROJECT_DIR, "source": source,
                                             "session_id": self.session})["hookSpecificOutput"]["additionalContext"]

    def test_compaction_does_not_load_another_sessions_checkpoint(self):
        self.write_checkpoint()
        text = self.start("compact")
        self.assertNotIn("Next: ship it", text)
        self.assertIn("may belong to another session", text)

    def test_compaction_loads_the_checkpoint_this_session_saved_after_crossing(self):
        run_hook(hook.prompt, self.event(210000))
        self.write_checkpoint(mtime=time.time() + 1)
        note_write(self.event(212000))
        self.assertIn("Next: ship it", self.start("compact"))


class CompactionTests(unittest.TestCase):
    """The checkpoint must be saved before an automatic compaction, so no work state is lost and no /clear is needed."""

    def setUp(self):
        self.session = f"c{time.time_ns()}"
        self.checkpoint = checkpoint.path_for("proj")
        if self.checkpoint.exists():
            self.checkpoint.unlink()

    def event(self, tokens, session=None, model="claude-opus-5-5", **extra):
        return {"session_id": session or self.session, "cwd": PROJECT_DIR,
                "transcript_path": transcript(claude_line(tokens, model=model)), **extra}

    def compact(self, tokens, trigger="auto", session=None, model="claude-opus-5-5", **extra):
        out = io.StringIO()
        with redirect_stdout(out):
            hook.pre_compact(json.dumps(self.event(tokens, session, model, trigger=trigger, **extra)))
        return out.getvalue()

    def save_checkpoint(self, session=None):
        self.checkpoint.parent.mkdir(parents=True, exist_ok=True)
        self.checkpoint.write_text("# proj checkpoint\nNext: ship it\n")
        later = time.time() + 1
        os.utime(self.checkpoint, (later, later))
        note_write(self.event(212000, session))

    def test_automatic_compaction_is_held_until_this_session_saves_its_checkpoint(self):
        run_hook(hook.prompt, self.event(210000))
        self.assertEqual("block", json.loads(self.compact(220000))["decision"])
        self.save_checkpoint()
        self.assertIn("aye checkpoint format", self.compact(225000))

    def test_a_held_compaction_reminds_the_agent_again_inside_the_turn(self):
        run_hook(hook.prompt, self.event(210000))
        self.compact(220000)
        reminder = run_hook(hook.post_tool, self.event(222000))
        self.assertEqual("PostToolUse", reminder["hookSpecificOutput"]["hookEventName"])
        self.assertIn("checkpoint", reminder["hookSpecificOutput"]["additionalContext"])

    def test_no_repeat_reminder_after_the_checkpoint_is_saved(self):
        run_hook(hook.prompt, self.event(210000))
        self.compact(220000)
        self.save_checkpoint()
        self.assertIsNone(run_hook(hook.post_tool, self.event(222000)))

    def test_manual_compaction_is_never_held_because_the_owner_chose_it(self):
        run_hook(hook.prompt, self.event(210000))
        self.assertIn("aye checkpoint format", self.compact(220000, trigger="manual"))

    def test_the_hold_ends_at_the_ceiling_so_a_request_never_fails_at_the_hard_limit(self):
        run_hook(hook.prompt, self.event(210000))
        ceiling = context.hold_ceiling(1000000, load())
        self.assertLess(ceiling, 1000000)
        self.assertIn("aye checkpoint format", self.compact(ceiling))

    def test_each_compaction_starts_a_new_cycle_so_the_next_crossing_needs_a_new_checkpoint(self):
        run_hook(hook.prompt, self.event(210000))
        self.save_checkpoint()
        self.compact(220000)
        run_hook(hook.post_tool, self.event(30000))
        self.assertEqual(1, context.load_state(self.session)["compactions"])
        self.assertIsNotNone(run_hook(hook.prompt, self.event(210000)), "the second crossing must remind again")
        self.assertEqual("block", json.loads(self.compact(220000))["decision"])

    def test_a_save_by_another_session_does_not_end_this_sessions_hold(self):
        other = f"{self.session}-other"
        run_hook(hook.prompt, self.event(210000))
        self.save_checkpoint(session=other)
        self.assertEqual("block", json.loads(self.compact(220000))["decision"])

    def test_a_checkpoint_that_another_session_overwrote_is_not_loaded_as_this_sessions_state(self):
        run_hook(hook.prompt, self.event(210000))
        self.save_checkpoint()
        self.save_checkpoint(session=f"{self.session}-other")
        os.utime(self.checkpoint, (time.time() + 5, time.time() + 5))
        text = run_hook(hook.session_start, {"cwd": PROJECT_DIR, "source": "compact", "session_id": self.session})
        self.assertNotIn("Next: ship it", text["hookSpecificOutput"]["additionalContext"])

    def test_a_shell_read_of_another_sessions_checkpoint_does_not_count_as_this_sessions_save(self):
        run_hook(hook.prompt, self.event(210000))
        self.save_checkpoint(session=f"{self.session}-other")
        run_hook(hook.post_tool, {**self.event(212000), "tool_name": "Bash",
                                  "tool_input": {"command": f"cat {self.checkpoint}"}})
        self.assertEqual("block", json.loads(self.compact(220000))["decision"])

    def test_a_write_to_a_similar_path_does_not_count_as_a_save(self):
        run_hook(hook.prompt, self.event(210000))
        self.save_checkpoint(session=f"{self.session}-other")
        run_hook(hook.post_tool, {**self.event(212000), "tool_name": "Write",
                                  "tool_input": {"file_path": f"{self.checkpoint}.bak"}})
        self.assertEqual("block", json.loads(self.compact(220000))["decision"])

    def test_a_switch_to_a_larger_window_is_not_counted_as_a_compaction(self):
        run_hook(hook.prompt, self.event(150000, model="claude-haiku"))
        run_hook(hook.prompt, self.event(150000))
        self.assertNotIn("compactions", context.load_state(self.session))

    def test_a_200k_window_is_never_held_because_its_hard_limit_is_too_close(self):
        run_hook(hook.prompt, self.event(150000, model="claude-haiku"))
        self.assertIn("aye checkpoint format", self.compact(170000, model="claude-haiku"))

    def test_the_owners_own_compact_instructions_are_not_replaced(self):
        run_hook(hook.prompt, self.event(210000))
        self.assertEqual("", self.compact(220000, trigger="manual", custom_instructions="keep the SQL"))

    def test_the_report_still_counts_a_session_whose_cycle_was_reset_as_crossed(self):
        run_hook(hook.prompt, self.event(210000))
        run_hook(hook.post_tool, self.event(30000))
        rows = [row for row in context.report() if row[3] == 30000 or row[4] == 210000]
        self.assertTrue(rows and all(row[6] for row in rows))

    def test_a_broken_compaction_event_fails_open(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, hook.pre_compact("{not json"))
        self.assertEqual("", out.getvalue())
