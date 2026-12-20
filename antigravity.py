"""Use the official Antigravity CLI as a local ACP agent."""

import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import monotonic


DEFAULT_MODEL = "default"
SIGN_IN_REQUIRED = "antigravity_sign_in_required"
GOOGLE_METHOD = "oauth-personal"
AGENT_NAME = "astral-coder-coach"
ACP_SETTINGS = {
    "agentMode": "",
    "toolPermission": "strict",
    "allowNonWorkspaceAccess": False,
    "useG1Credits": False,
    "permissions": {"deny": [
        "read_file(*)", "write_file(*)", "command(*)", "unsandboxed(*)",
        "read_url(*)", "execute_url(*)", "download_url(*)", "mcp(*)",
    ]},
}
AGENT_CONFIG = """---
name: astral-coder-coach
description: Competitive programming coach that responds in the chat.
mainAgent: true
subagent: false
model: inherit
tools: []
excludeDefaultComponents: true
commandExecutionPolicy: "off"
---
You are Astral Coder, a competitive programming coach.
Use only the problem and conversation supplied by the client. Reply directly in chat.
"""
CHILD_ENV_NAMES = {
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "PROGRAMFILES",
    "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "USERNAME", "USER",
    "TMP", "TEMP", "TMPDIR", "LANG", "LANGUAGE", "DISPLAY", "WAYLAND_DISPLAY", "BROWSER",
    "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    "XDG_RUNTIME_DIR", "XDG_CACHE_HOME", "XDG_STATE_HOME", "HTTPS_PROXY", "HTTP_PROXY",
    "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
}


class AntigravityError(Exception):
    def __init__(self, message, code="antigravity_error"):
        super().__init__(message)
        self.code = code


def cli_path():
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        installed = local / "agy" / "bin" / "agy.exe"
        name = "agy.exe"
    else:
        installed = Path.home() / ".local" / "bin" / "agy"
        name = "agy"
    return str(installed) if installed.is_file() else shutil.which(name)


def child_environment():
    return {key: value for key, value in os.environ.items()
            if key.upper() in CHILD_ENV_NAMES or key.upper().startswith("LC_")}


def rpc_error(error):
    detail = str(error.get("message", "")).lower()
    if error.get("code") == -32000 or "authentication required" in detail:
        return AntigravityError("Continue with Google in Model setup to use Antigravity.", SIGN_IN_REQUIRED)
    if any(word in detail for word in ("quota", "rate limit", "resource_exhausted")):
        return AntigravityError("Antigravity’s usage limit was reached. Check your plan or choose another model.")
    return AntigravityError("Antigravity didn’t complete the request. Try again or check the CLI.")


class ACP:
    def __init__(self, process, cancelled):
        self.process = process
        self.cancelled = cancelled
        self.inbox = Queue()
        self.next_id = 0
        self.reader = Thread(target=self.read_output, daemon=True)
        self.reader.start()

    def read_output(self):
        try:
            for line in self.process.stdout:
                self.inbox.put(line)
        finally:
            self.inbox.put(None)

    def send(self, message):
        try:
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
            self.process.stdin.flush()
        except OSError as exc:
            raise AntigravityError("The Antigravity CLI stopped. Update it and try again.") from exc

    def call(self, method, params, *, timeout=25, on_update=None):
        self.next_id += 1
        request_id = self.next_id
        self.send({"id": request_id, "method": method, "params": params})
        deadline = monotonic() + timeout
        while True:
            if self.cancelled.is_set():
                raise AntigravityError("Google sign-in cancelled.", "antigravity_cancelled")
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise AntigravityError("Antigravity took too long. Try again.")
            try:
                line = self.inbox.get(timeout=min(remaining, 0.2))
            except Empty:
                continue
            if line is None:
                raise AntigravityError(
                    "Antigravity closed the connection. Check that agy is up to date and uses Google sign-in."
                )
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if "method" in message:
                if "id" in message:
                    # This client offers no file, terminal, or tool permissions.
                    if message["method"] == "session/request_permission":
                        response = {"result": {"outcome": {"outcome": "cancelled"}}}
                    else:
                        response = {"error": {"code": -32601, "message": "Client method unavailable"}}
                    self.send({"id": message["id"], **response})
                elif on_update and message["method"] == "session/update":
                    on_update(message.get("params", {}))
                continue
            if message.get("id") == request_id:
                if isinstance(message.get("error"), dict):
                    raise rpc_error(message["error"])
                result = message.get("result")
                if isinstance(result, dict):
                    return result
                if "result" in message and result is None:
                    return {}
                raise AntigravityError("Antigravity returned an unexpected response. Update the CLI and try again.")


def model_options(session):
    for option in session.get("configOptions") or []:
        if option.get("id") == "model" or option.get("category") == "model":
            choices = []
            for entry in option.get("options", []):
                choices.extend(entry.get("options", [entry]))
            return option["id"], option.get("currentValue"), [
                {"id": item["value"], "label": item["name"]}
                for item in choices if isinstance(item.get("value"), str) and isinstance(item.get("name"), str)
            ]
    legacy = session.get("models") or {}
    return None, legacy.get("currentModelId"), [
        {"id": item["modelId"], "label": item["name"]}
        for item in legacy.get("availableModels", [])
        if isinstance(item.get("modelId"), str) and isinstance(item.get("name"), str)
    ]


@contextmanager
def connection(executable, cancelled, cli_root):
    with TemporaryDirectory(prefix="astral-antigravity-", ignore_cleanup_errors=True) as scratch:
        folder = Path(scratch) / "workspace"
        agents = folder / ".agents" / "agents"
        agents.mkdir(parents=True)
        (agents / f"{AGENT_NAME}.md").write_text(AGENT_CONFIG, encoding="utf-8")
        try:
            process = subprocess.Popen(
                [executable, "acp", "--gemini-dir", str(cli_root), "--agent", AGENT_NAME, "--sandbox",
                 "--include-default-customizations=false"],
                cwd=folder, env=child_environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise AntigravityError("Couldn’t start the Antigravity CLI. Reinstall or update agy.") from exc
        with process:
            client = ACP(process, cancelled)
            try:
                init = client.call("initialize", {
                    "protocolVersion": 1, "clientCapabilities": {},
                    "clientInfo": {"name": "astral-coder", "title": "Astral Coder", "version": "0.1.0"},
                })
                if init.get("protocolVersion") != 1:
                    raise AntigravityError("This Antigravity CLI uses an unsupported ACP version.")
                yield client, init, {"cwd": str(folder), "mcpServers": []}
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                client.reader.join(timeout=1)


class Antigravity:
    def __init__(self, cli_root):
        self.cli_root = cli_root.resolve()
        self.settings_lock = Lock()
        self.settings_ready = False
        self.lock = Lock()
        self.pending = None
        self.snapshot = None

    def config_directory(self):
        with self.settings_lock:
            if not self.settings_ready:
                settings = self.cli_root / "antigravity-cli" / "settings.json"
                settings.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                settings.write_text(json.dumps(ACP_SETTINGS), encoding="utf-8")
                self.settings_ready = True
        return self.cli_root

    def status(self, *, refresh=False):
        with self.lock:
            if self.pending:
                return {"phase": "waiting", "message": "Finish signing in in the Google window."}
            if refresh or self.snapshot is None:
                self.snapshot = self.inspect(Event())
            return self.snapshot

    def sign_in(self):
        with self.lock:
            if not self.pending:
                cancelled = Event()
                worker = Thread(target=self.finish_sign_in, args=(cancelled,), daemon=True)
                self.pending = cancelled, worker
                worker.start()
        return self.status()

    def cancel(self, *, wait=False):
        with self.lock:
            pending = self.pending
            if pending:
                pending[0].set()
        if pending and wait:
            pending[1].join(timeout=3)

    def finish_sign_in(self, cancelled):
        snapshot = None
        try:
            snapshot = self.inspect(cancelled, sign_in=True)
        finally:
            with self.lock:
                self.snapshot = snapshot
                self.pending = None

    def inspect(self, cancelled, *, sign_in=False):
        executable = cli_path()
        if not executable:
            return {"phase": "missing", "message": "Install the Antigravity CLI (agy), then check again."}
        try:
            with connection(executable, cancelled, self.config_directory()) as (client, init, workspace):
                try:
                    session = client.call("session/new", workspace)
                except AntigravityError as exc:
                    if not sign_in or exc.code != SIGN_IN_REQUIRED:
                        raise
                    methods = init.get("authMethods") or []
                    if not any(item.get("id") == GOOGLE_METHOD and item.get("type", "agent") == "agent"
                               for item in methods):
                        raise AntigravityError("Update agy or sign in once by running agy in a terminal.")
                    client.call("authenticate", {"methodId": GOOGLE_METHOD}, timeout=240)
                    session = client.call("session/new", workspace)
                _, current_model, models = model_options(session)
                return {"phase": "ready", "current_model": current_model, "models": models,
                        "message": "Connected to your Antigravity account."}
        except AntigravityError as exc:
            phase = "signed_out" if exc.code in {SIGN_IN_REQUIRED, "antigravity_cancelled"} else "error"
            return {"phase": phase, "message": str(exc)}
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return {"phase": "error", "message": "Couldn’t check Antigravity. Update agy and try again."}

    def reply(self, model, instructions, messages):
        executable = cli_path()
        if not executable:
            raise AntigravityError("Install the Antigravity CLI (agy) to use this model.")
        chunks = []

        def collect(params):
            update = params.get("update", {})
            if params.get("sessionId") != session_id:
                return
            kind = update.get("sessionUpdate")
            if kind == "tool_call":
                client.send({"method": "session/cancel", "params": {"sessionId": session_id}})
                raise AntigravityError("Antigravity tried to use a tool. Coaching only uses the chat text.")
            if kind == "agent_message_chunk":
                content = update.get("content", {})
                if content.get("type") == "text" and isinstance(content.get("text"), str):
                    chunks.append(content["text"])

        try:
            with connection(executable, Event(), self.config_directory()) as (client, init, workspace):
                capabilities = init.get("agentCapabilities", {}).get("_meta", {}).get("antigravity", {})
                can_append = capabilities.get("systemPrompt", {}).get("append")
                if can_append:
                    workspace["_meta"] = {"antigravity": {"systemPrompt": {"append": instructions}}}
                session = client.call("session/new", workspace)
                session_id = session["sessionId"]
                option, current, available = model_options(session)
                if model != DEFAULT_MODEL and model != current:
                    if model not in {choice["id"] for choice in available}:
                        raise AntigravityError("This Antigravity model is no longer available. Choose another in Model setup.")
                    if option:
                        client.call("session/set_config_option",
                                    {"sessionId": session_id, "configId": option, "value": model})
                    else:
                        client.call("session/set_model", {"sessionId": session_id, "modelId": model})
                transcript = json.dumps(messages, ensure_ascii=False)
                prompt = "Use the following JSON as context. Respond to the latest learner request.\n" + transcript
                if not can_append:
                    prompt = instructions + "\n\n" + prompt
                turn = client.call("session/prompt", {"sessionId": session_id, "prompt": [
                    {"type": "text", "text": prompt},
                ]}, timeout=180, on_update=collect)
                answer = "".join(chunks).strip()
                if not answer or turn.get("stopReason") not in {"end_turn", "max_tokens"}:
                    raise AntigravityError("Antigravity returned no completed reply. Try again or choose another model.")
                return answer
        except AntigravityError as exc:
            if exc.code == SIGN_IN_REQUIRED:
                with self.lock:
                    self.snapshot = {"phase": "signed_out", "message": str(exc)}
            raise
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
            raise AntigravityError("Couldn’t read Antigravity’s reply. Update agy and try again.") from exc
