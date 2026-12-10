"""Isolate tests from the real state folder and overlay before any aye import."""
import json
import os
import tempfile

SANDBOX = tempfile.mkdtemp(prefix="aye-tests-")
os.environ["XDG_STATE_HOME"] = os.path.join(SANDBOX, "state")
os.environ["XDG_CONFIG_HOME"] = os.path.join(SANDBOX, "config")
OVERLAY = os.path.join(SANDBOX, "overlay")
os.makedirs(OVERLAY)
os.environ["AYE_OVERLAY"] = OVERLAY
PROJECT_DIR = os.path.join(SANDBOX, "proj")
os.makedirs(PROJECT_DIR)
with open(os.path.join(OVERLAY, "config.json"), "w", encoding="utf-8") as handle:
    json.dump({
        "policies": ["git-safety", "no-attribution", "plain-text", "commit-style", "identity"],
        "machine": {"lock": os.path.join(SANDBOX, "heavy.lock"), "min_available_mib": 1000,
                    "kill_below_mib": 300, "cpu": 4},
        "public_guard": {"forbid": ["secrethost"]},
        "context": {"windows": {"claude-opus-5-5": 1000000}},
        "projects": [{"name": "proj", "path": PROJECT_DIR, "packs": ["dotnet"],
                      "heavy_test_filters": ["Publish"],
                      "guards": [{"pattern": r"\bops\s+deploy\b", "grant": "deploy",
                                  "reason": "Deploying changes production."}]}],
    }, handle)
