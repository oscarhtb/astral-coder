import hashlib
import json
import time
import unittest
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import gui_server  # Adds the app's local dependency directory before importing PyJWT.
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from chatgpt_plan import ISSUER, PLAN_SCOPE, REGISTER, TOKEN, ChatGPTError, ChatGPTPlan, response_text
from coach import Coach


class ChatGPTPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.plan = ChatGPTPlan(Path(folder.name) / "test.sqlite3")
        keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=self.signing_key.public_key()))
        verifier = patch("chatgpt_plan.signing_keys", return_value=(jwt, keys))
        verifier.start()
        self.addCleanup(verifier.stop)

    def begin(self, port=8765, client=""):
        attempt = self.plan.start(port, client)
        return {key: values[0] for key, values in parse_qs(urlsplit(self.plan.authorize_url(attempt)).query).items()}

    def test_sign_in_can_be_reopened_or_canceled_without_using_stale_attempts(self):
        old = self.plan.start(8765)
        url = self.plan.authorize_url(old)
        self.assertEqual(self.plan.authorize_url(old), url)
        self.assertNotIn(url, json.dumps(self.plan.status()))
        current = self.plan.start(8765)
        self.assertIsNone(self.plan.authorize_url(old))
        self.assertEqual(self.plan.cancel(old)["sign_in"]["attempt"], current)
        state = parse_qs(urlsplit(self.plan.authorize_url(current)).query)["state"][0]
        self.assertEqual(self.plan.cancel(current)["sign_in"]["phase"], "idle")
        self.assertIsNone(self.plan.authorize_url(current))
        with patch("chatgpt_plan.oauth_form") as exchange:
            self.assertFalse(self.plan.callback({"state": [state], "code": ["abandoned"]}))
            exchange.assert_not_called()

    def tokens(self, request, client="oaiapp_test", *, subject="account-1", scope=PLAN_SCOPE):
        claims = {"iss": ISSUER, "aud": client, "sub": subject, "nonce": request["nonce"],
                  "exp": int(time.time()) + 300, "email": "local-test@example.invalid"}
        return {"id_token": jwt.encode(claims, self.signing_key, algorithm="RS256"),
                "scope": scope, "access_token": "test-access", "refresh_token": "test-refresh",
                "token_type": "Bearer", "expires_in": 3600}

    def complete(self, request, client="oaiapp_test", **overrides):
        result = self.tokens(request, client, **overrides)
        with patch("chatgpt_plan.oauth_form", return_value=result) as exchange:
            self.assertTrue(self.plan.callback({"state": [request["state"]], "code": ["code"], "client_id": [client]}))
        return exchange

    def test_state_pkce_one_time_callback_and_session_reuse(self):
        request = self.begin()
        self.assertEqual(request["client_id"], REGISTER)
        self.assertEqual(request["redirect_uri"], "http://127.0.0.1:8765/auth/callback")
        with patch("chatgpt_plan.oauth_form") as exchange:
            self.assertFalse(self.plan.callback({"state": ["wrong"], "code": ["code"]}))
            exchange.assert_not_called()
        exchange = self.complete(request)
        endpoint, fields = exchange.call_args.args
        self.assertEqual(endpoint, TOKEN)
        self.assertEqual(fields["client_id"], "oaiapp_test")
        self.assertEqual(fields["redirect_uri"], request["redirect_uri"])
        digest = hashlib.sha256(fields["code_verifier"].encode("ascii")).digest()
        self.assertEqual(urlsafe_b64encode(digest).decode().rstrip("="), request["code_challenge"])
        with patch("chatgpt_plan.oauth_form") as exchange:
            self.assertFalse(self.plan.callback({"state": [request["state"]], "code": ["replay"]}))
            exchange.assert_not_called()
        restored = ChatGPTPlan(self.plan.path)
        self.assertTrue(restored.status()["ready"])
        self.assertNotIn("test-access", json.dumps(restored.status()))
        self.assertEqual(restored.access_token("oaiapp_test"), "test-access")
        next_request = self.begin(port=8766, client="oaiapp_test")
        self.assertEqual(next_request["ext_agent_host_id"], request["ext_agent_host_id"])
        self.assertEqual(next_request["client_id"], "oaiapp_test")
        self.assertNotEqual(next_request["state"], request["state"])

    def test_declined_scope_and_different_identity_cannot_authorize_usage(self):
        self.complete(self.begin(), scope="openid profile email")
        self.assertFalse(self.plan.status()["ready"])
        with self.assertRaises(ChatGPTError):
            self.plan.access_token("oaiapp_test")
        request = self.begin(client="oaiapp_test")
        self.assertEqual(request["prompt"], "consent")
        self.complete(request, subject="account-2")
        self.assertEqual(self.plan.status()["sign_in"]["phase"], "error")
        self.assertFalse(self.plan.status()["ready"])

    def test_rotating_refresh_is_serialized_and_signout_removes_credentials(self):
        self.complete(self.begin())
        with self.plan.storage(write=True) as state:
            state["accounts"]["oaiapp_test"]["expires_at"] = time.time() - 5
        rotated = {"access_token": "second-access", "refresh_token": "second-refresh", "expires_in": 3600}
        second_process = ChatGPTPlan(self.plan.path)
        with patch("chatgpt_plan.oauth_form", return_value=rotated) as exchange, ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.plan.access_token, "oaiapp_test")
            second = pool.submit(second_process.access_token, "oaiapp_test")
            self.assertEqual(first.result(), "second-access")
            self.assertEqual(second.result(), "second-access")
            exchange.assert_called_once()
        with patch("chatgpt_plan.oauth_form") as revoke:
            result = self.plan.sign_out()
            self.assertEqual(revoke.call_args.args[1]["token"], "second-refresh")
        self.assertFalse(result["ready"])
        self.assertEqual(result["selected"], "oaiapp_test")

    def test_stream_must_complete_and_usage_limits_surface(self):
        chunk = b'data: {"type":"response.output_text.delta","delta":"Correct"}\n'
        complete = b'data: {"type":"response.completed"}\n'
        self.assertEqual(response_text([chunk, b"\n", complete, b"\n"]), "Correct")
        with self.assertRaises(ChatGPTError):
            response_text([chunk, b"\n"])
        event = (b'data: {"type":"response.failed","response":{"error":'
                 b'{"code":"subscription_sharing_usage_limit_exceeded"}}}\n')
        with self.assertRaises(ChatGPTError) as raised:
            response_text([event, b"\n"])
        self.assertEqual(raised.exception.status, 429)

    def test_coach_uses_selected_accounts_models_and_plan_stream(self):
        self.complete(self.begin())
        root = self.plan.path.parent
        policy = root / "AGENTS.md"
        policy.write_text("Test coaching protocol", encoding="utf-8")
        coach = Coach(root / "settings.json", policy, self.plan)
        catalog = b'{"models":[{"visibility":"list","slug":"example","display_name":"Example"}]}'
        events = (b'data: {"type":"response.output_text.delta","delta":"Plan reply"}\n\n'
                  b'data: {"type":"response.completed"}\n\n')
        with patch("chatgpt_plan.open_request", side_effect=[BytesIO(catalog), BytesIO(events)]) as remote:
            choice = coach.configure({"provider": "chatgpt", "model": "example", "chatgpt_account": "oaiapp_test"})
            self.assertTrue(choice["ready"])
            reply = coach.reply({"title": "Watermelon", "url": "https://codeforces.com/contest/4/problem/A"},
                                {"message": "Test approach", "statement": "Test statement"})
        self.assertEqual(reply, {"answer": "Plan reply"})
        first, second = (call.args[0] for call in remote.call_args_list)
        self.assertTrue(first.full_url.endswith("/v1/models"))
        self.assertTrue(second.full_url.endswith("/v1/responses"))
        self.assertEqual(second.get_header("Authorization"), "Bearer test-access")
        payload = json.loads(second.data)
        self.assertEqual(set(payload), {"model", "instructions", "input", "store", "stream"})
        self.assertTrue(payload["stream"])
        self.assertFalse(payload["store"])
        self.assertEqual(payload["input"][-1]["content"], "Test approach")
