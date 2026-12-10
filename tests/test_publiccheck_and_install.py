import unittest
from pathlib import Path

from aye import install, publiccheck


class PublicCheckTests(unittest.TestCase):
    def test_private_data_is_found(self):
        text = "mail me@corp.io, path /home/alice/x, host 192.168.1.20, alias secrethost"  # aye-public: allow
        found = " ".join(publiccheck.scan_text(text, ["secrethost"]))
        for label in ("email", "home path", "IPv4", "secrethost"):
            self.assertIn(label, found)

    def test_marked_fixture_lines_are_skipped_but_unmarked_lines_are_not(self):
        marker = "aye-public" + ": allow"
        self.assertEqual([], publiccheck.scan_text(f"host 10.0.0.1 {marker}", []))  # aye-public: allow
        self.assertTrue(publiccheck.scan_text(f"host 10.0.0.1 {marker}\nhost 10.0.0.2", []))  # aye-public: allow

    def test_placeholders_are_allowed(self):
        self.assertEqual([], publiccheck.scan_text("user@example.com in /home/user/repo", []))


class AgentRenderTests(unittest.TestCase):
    def test_every_agent_renders_for_every_harness(self):
        for source in sorted((install.REPO / "agents").glob("*.md")):
            meta, body = install.read_frontmatter(source)
            self.assertTrue(meta["name"] and meta["description"], source)
            claude = install.markdown_agent(meta, body, meta.get("claude_model"))
            self.assertTrue(claude.startswith("---\n"), "frontmatter must start on line 1")
            codex = install.codex_agent(meta, body, {"model_reasoning_effort": "high"})
            self.assertIn(f'name = "{meta["name"]}"', codex)

    def test_read_only_agents_get_read_only_tools_in_claude(self):
        meta = {"name": "r", "description": "d", "read_only": "true"}
        self.assertIn("tools: Read, Grep, Glob, Bash", install.markdown_agent(meta, "x\n", "opus"))


class RulesTests(unittest.TestCase):
    def test_always_loaded_rules_stay_small_for_the_prompt_cache_and_file_limits(self):
        config = {"policies": [p.stem for p in (install.REPO / "policies").glob("*.md")]}
        self.assertLess(len(install.compose_rules(config, "codex").encode()), 24 * 1024)
