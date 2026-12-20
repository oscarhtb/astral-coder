import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import antigravity
from coach import Coach


FAKE_CLI = r"""
import json
import os
import sys
import time
from pathlib import Path

events, signed_in, consent = map(Path, sys.argv[1:])
agent = Path(".agents/agents/astral-coder-coach.md").read_text(encoding="utf-8")
assert "tools: []" in agent and "excludeDefaultComponents: true" in agent
assert "GEMINI_API_KEY" not in os.environ and "AGY_ADC_AUTH" not in os.environ

def emit(**message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)

def update(kind, text):
    emit(method="session/update", params={"sessionId": "session-1", "update": {
        "sessionUpdate": kind, "content": {"type": "text", "text": text},
    }})

for line in sys.stdin:
    request = json.loads(line)
    method = request.get("method")
    params = request.get("params", {})
    request_id = request["id"]
    with events.open("a", encoding="utf-8") as log:
        log.write(json.dumps(request) + "\n")
    if method == "initialize":
        emit(id=request_id, result={
            "protocolVersion": 1,
            "authMethods": [{"id": "oauth-personal"}],
            "agentCapabilities": {"_meta": {"antigravity": {"systemPrompt": {"append": True}}}},
        })
    elif method == "authenticate":
        assert params == {"methodId": "oauth-personal"}
        while not consent.exists():
            time.sleep(0.025)
        signed_in.touch()
        emit(id=request_id, result={})
    elif method == "session/new":
        assert Path(params["cwd"]) == Path.cwd() and params["mcpServers"] == []
        if not signed_in.exists():
            emit(id=request_id, error={"code": -32000, "message": "Authentication required"})
        else:
            emit(id=request_id, result={"sessionId": "session-1", "configOptions": [{
                "id": "model", "currentValue": "flash", "options": [
                    {"name": "Flash", "value": "flash"},
                    {"name": "Other models", "options": [{"name": "Pro", "value": "pro"}]},
                ],
            }]})
    elif method == "session/set_config_option":
        assert params == {"sessionId": "session-1", "configId": "model", "value": "pro"}
        emit(id=request_id, result={})
    elif method == "session/prompt":
        assert "competitive programming coach" in agent
        emit(id="permission", method="session/request_permission", params={"sessionId": "session-1"})
        permission = json.loads(next(sys.stdin))
        assert permission["id"] == "permission"
        assert permission["result"]["outcome"]["outcome"] == "cancelled"
        update("agent_thought_chunk", "Thinking in private")
        update("agent_message_chunk", "Try checking ")
        update("agent_message_chunk", "the smallest input.")
        emit(id=request_id, result={"stopReason": "end_turn"})
"""


class AntigravityTests(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        folder = contexts.enter_context(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.fake = self.root / "fake_cli.py"
        self.fake.write_text(FAKE_CLI, encoding="utf-8")
        self.events = self.root / "events.jsonl"
        self.signed_in = self.root / "signed_in"
        self.consent = self.root / "consent"
        self.provider = antigravity.Antigravity(self.root / "antigravity")
        contexts.enter_context(patch.object(antigravity, "cli_path", return_value="official-agy"))
        contexts.enter_context(patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "AGY_ADC_AUTH": "true"}))
        popen = subprocess.Popen

        def run_fake(command, **kwargs):
            self.assertEqual(command, ["official-agy", "acp", "--gemini-dir", str(self.provider.cli_root),
                                       "--agent", "astral-coder-coach", "--sandbox",
                                       "--include-default-customizations=false"])
            settings = json.loads((self.provider.cli_root / "antigravity-cli" / "settings.json").read_text())
            self.assertEqual(settings["toolPermission"], "strict")
            self.assertIn("command(*)", settings["permissions"]["deny"])
            self.assertFalse(settings["useG1Credits"])
            return popen([sys.executable, self.fake, self.events, self.signed_in, self.consent], **kwargs)

        contexts.enter_context(patch.object(antigravity.subprocess, "Popen", side_effect=run_fake))
        self.addCleanup(self.provider.cancel, wait=True)

    def requests(self):
        if not self.events.exists():
            return []
        return [json.loads(line) for line in self.events.read_text(encoding="utf-8").splitlines()]

    def wait_until(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.025)
        self.fail("Antigravity sign-in did not reach the expected state")

    def test_google_sign_in_model_selection_and_text_only_chat(self):
        self.assertEqual(self.provider.status()["phase"], "signed_out")
        self.assertNotIn("authenticate", [item["method"] for item in self.requests()])
        self.assertEqual(self.provider.sign_in()["phase"], "waiting")
        self.consent.touch()
        self.wait_until(lambda: self.provider.status()["phase"] == "ready")
        self.assertEqual([item["id"] for item in self.provider.status()["models"]], ["flash", "pro"])

        protocol = self.root / "coach.md"
        protocol.write_text("Offer a small hint when the learner asks.", encoding="utf-8")
        coach = Coach(self.root / "settings.json", protocol, antigravity=self.provider)
        connected = coach.configure({"provider": "antigravity", "model": "pro"})
        self.assertTrue(connected["ready"])
        self.assertEqual(connected["model_label"], "Pro")
        reply = coach.reply({"title": "Example", "url": "https://codeforces.com/contest/4/problem/A"}, {
            "action": "hint", "statement": "Split a number into two positive even integers.",
            "history": [{"role": "user", "content": "I tried checking parity."}],
        })
        self.assertEqual(reply["answer"], "Try checking the smallest input.")
        prompt = [item for item in self.requests() if item["method"] == "session/prompt"][0]
        text = prompt["params"]["prompt"][0]["text"]
        self.assertIn("checking parity", text)
        self.assertIn("positive even integers", text)
        sessions = [item["params"] for item in self.requests() if item["method"] == "session/new"]
        self.assertIn("Offer a small hint", sessions[-1]["_meta"]["antigravity"]["systemPrompt"]["append"])

    def test_cancelled_sign_in_can_be_restarted(self):
        self.provider.sign_in()
        self.wait_until(lambda: any(item["method"] == "authenticate" for item in self.requests()))
        self.provider.cancel(wait=True)
        self.assertEqual(self.provider.status()["phase"], "signed_out")
        self.assertFalse(self.signed_in.exists())
        self.provider.sign_in()
        self.consent.touch()
        self.wait_until(lambda: self.provider.status()["phase"] == "ready")

    def test_missing_cli_requires_no_credentials(self):
        with patch.object(antigravity, "cli_path", return_value=None):
            self.assertEqual(self.provider.status()["phase"], "missing")
        self.assertEqual(self.requests(), [])


if __name__ == "__main__":
    unittest.main()
