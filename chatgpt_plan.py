"""Local Sign in with ChatGPT and plan-authorized Responses requests."""

import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

ISSUER = "https://auth.openai.com"
AUTHORIZE = f"{ISSUER}/api/accounts/authorize"
TOKEN = f"{ISSUER}/api/accounts/oauth/token"
REVOKE = f"{ISSUER}/api/accounts/oauth/revoke"
JWKS = f"{ISSUER}/.well-known/jwks.json"
RESOURCE = "https://api.openai.com/v1"
REGISTER = "dynamic_agent_client"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
TERMINAL_REFRESH_ERRORS = {
    "invalid_grant", "token_expired", "refresh_token_expired", "refresh_token_invalidated",
    "refresh_token_reused",
}
USAGE_LIMIT = "subscription_sharing_usage_limit_exceeded"


class ChatGPTError(RuntimeError):
    def __init__(self, message, *, status=400, code="", request_id=""):
        super().__init__(message)
        self.status = status
        self.code = code
        self.request_id = request_id


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def safe_identifier(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w.:-]{1,200}", value, re.ASCII) else ""


def remote_error(status, body, request_id=""):
    detail = body.get("error") if isinstance(body, dict) else None
    code = safe_identifier(detail.get("code") if isinstance(detail, dict) else detail)
    by_code = {
        USAGE_LIMIT: "The ChatGPT plan usage limit was reached.",
        "subscription_sharing_user_not_eligible": "ChatGPT plan usage is unavailable for this account or workspace.",
        "subscription_sharing_unsupported_capability": "This model or request is unavailable through ChatGPT plan usage.",
        "chatpass_v2_scope_not_authorized": "Approve ChatGPT plan usage in Model setup to use this account.",
        "subscription_sharing_invalid_user": "ChatGPT couldn’t validate this account. Reconnect it in Model setup.",
        "invalid_client": "ChatGPT rejected this registration. You can add the account again in Model setup.",
    }
    by_status = {
        401: "ChatGPT couldn’t verify your session. Reconnect it in Model setup.",
        403: "ChatGPT plan usage is restricted for this account or request.",
        429: "ChatGPT has reached a usage or rate limit. Check Manage usage.",
        503: "ChatGPT plan usage is temporarily unavailable. Try again later.",
    }
    message = by_code.get(code) or by_status.get(status) or f"ChatGPT returned an error (HTTP {status})."
    return ChatGPTError(message, status=status, code=code, request_id=safe_identifier(request_id))


def open_request(request, timeout=15):
    try:
        return build_opener(NoRedirect()).open(request, timeout=timeout)
    except HTTPError as exc:
        with exc:
            try:
                payload = json.loads(exc.read(64000))
            except (ValueError, OSError):
                payload = {}
        raise remote_error(exc.code, payload, exc.headers.get("x-request-id", "")) from None
    except (URLError, TimeoutError, OSError):
        raise ChatGPTError("Can’t reach ChatGPT. Check your connection and try again.", status=502) from None


def oauth_form(url, fields):
    request = Request(url, data=urlencode(fields).encode("ascii"),
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    with open_request(request) as response:
        raw = response.read()
    return json.loads(raw) if raw else {}


@lru_cache(maxsize=1)
def signing_keys():
    try:
        import jwt
    except ModuleNotFoundError:
        raise ChatGPTError("Install the Sign in with ChatGPT packages from the README first.") from None
    if not jwt.algorithms.has_crypto:
        raise ChatGPTError("Install the OpenID signature verification packages from the README first.")
    return jwt, jwt.PyJWKClient(JWKS, timeout=8)


def validate_identity(id_token, client, nonce):
    jwt, jwks = signing_keys()
    try:
        key = jwks.get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(id_token, key, algorithms=["RS256"], issuer=ISSUER, audience=client,
                            leeway=30, options={"require": ["iss", "aud", "exp", "sub", "nonce"]})
    except jwt.PyJWTError:
        raise ChatGPTError("The ChatGPT identity could not be verified. Start a new sign-in.") from None
    if (claims.get("nonce") != nonce or claims.get("azp", client) != client
            or not isinstance(claims.get("sub"), str) or not claims["sub"]):
        raise ChatGPTError("The ChatGPT identity didn’t match this sign-in. Start a new sign-in.")
    return claims


def local_storage():
    if os.name == "nt":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "AstralCoder" / "chatgpt.sqlite3"
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "astral-coder" / "chatgpt.sqlite3"


def update_tokens(account, tokens):
    try:
        scope = tokens.get("scope")
        scopes = scope.split() if isinstance(scope, str) else account.get("scopes", [])
        access = tokens["access_token"]
        refresh = tokens.get("refresh_token", account.get("refresh_token", ""))
        lifetime = int(tokens["expires_in"])
        if not (isinstance(access, str) and access and isinstance(refresh, str) and lifetime > 0
                and tokens.get("token_type", "Bearer").lower() == "bearer"):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ChatGPTError("ChatGPT returned an incomplete session. Reconnect in Model setup.", status=502) from None
    account.update(access_token=access, refresh_token=refresh, expires_at=time.time() + lifetime, scopes=scopes)


def clear_tokens(account):
    for field in ("access_token", "refresh_token", "id_token", "expires_at"):
        account.pop(field, None)


def can_use_plan(account):
    return bool(account and PLAN_SCOPE in account.get("scopes", []) and (
        account.get("refresh_token") or (
            account.get("access_token") and account.get("expires_at", 0) > time.time()
        )
    ))


def response_text(lines):
    chunks, data = [], []
    for line in lines:
        if line.startswith(b"data:"):
            data.append(line[5:].lstrip())
        if line.strip() or not data:
            continue
        event = json.loads(b"\n".join(data))
        data.clear()
        kind = event.get("type")
        if kind in {"response.output_text.delta", "response.refusal.delta"}:
            chunks.append(event.get("delta", ""))
        if kind in {"response.failed", "response.incomplete", "error"}:
            error = event.get("response", {}).get("error") or event.get("error") or event
            error = error if isinstance(error, dict) else {}
            raise remote_error(429 if error.get("code") == USAGE_LIMIT else 502, {"error": error})
        if kind == "response.completed":
            reply = "".join(chunks).strip()
            if reply:
                return reply
            break
    raise ChatGPTError("ChatGPT didn’t return a complete reply. Try again.", status=502)


class ChatGPTPlan:
    def __init__(self, path=None):
        self.path = Path(path) if path else local_storage()
        self.lock = Lock()
        self.pending = None
        self.sign_in = {"phase": "idle", "message": ""}

    @contextmanager
    def storage(self, write=False):
        empty = {"host": "", "selected": "", "accounts": {}}
        if not write and not self.path.exists():
            yield empty
            return
        if write:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            os.close(fd)
        try:
            with closing(sqlite3.connect(self.path, timeout=20)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS local_state (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
                if write:
                    db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT data FROM local_state WHERE id = 1").fetchone()
                state = json.loads(row[0]) if row else empty
                yield state
                if write:
                    encoded = json.dumps(state)
                    if not row or encoded != row[0]:
                        db.execute("INSERT OR REPLACE INTO local_state VALUES (1, ?)", (encoded,))
        except (sqlite3.Error, json.JSONDecodeError):
            raise ChatGPTError("Couldn’t access the local ChatGPT connection store.", status=500) from None

    def status(self):
        with self.lock:
            self._expire_attempt()
            sign_in = self.sign_in.copy()
        with self.storage() as state:
            selected = state["selected"]
            accounts = [{"id": key, "label": f"{account['label']} ({index})",
                         "sharing": can_use_plan(account), "signed_in": bool(account.get("access_token"))}
                        for index, (key, account) in enumerate(state["accounts"].items(), start=1)]
        return {"accounts": accounts, "selected": selected, "sign_in": sign_in,
                "ready": any(item["id"] == selected and item["sharing"] for item in accounts)}

    def _expire_attempt(self):
        if self.pending and time.monotonic() >= self.pending["deadline"]:
            self.pending = None
            self.sign_in = {"phase": "error", "message": "Sign-in timed out. Continue with ChatGPT again."}

    def start(self, port, profile_id="", *, new_account=False):
        signing_keys()
        with self.lock:
            if self.sign_in["phase"] == "exchanging":
                raise ChatGPTError("The current sign-in is finishing. Try again in a moment.")
            with self.storage(write=True) as state:
                account = state["accounts"].get(profile_id, {})
                if profile_id and not account:
                    raise ChatGPTError("Choose a saved ChatGPT account again.")
                if not state["host"]:
                    state["host"] = f"urn:uuid:{uuid4()}"
                host = state["host"]
                client_id = profile_id or ("" if new_account else state.get("unverified_client", ""))
            attempt = secrets.token_urlsafe(24)
            pending = {"attempt": attempt, "client": client_id, "state": secrets.token_urlsafe(32),
                       "nonce": secrets.token_urlsafe(32),
                       "verifier": secrets.token_urlsafe(64), "redirect": f"http://127.0.0.1:{port}/auth/callback",
                       "deadline": time.monotonic() + 600, "subject": account.get("subject")}
            query = {
                "client_id": client_id or REGISTER, "ext_agent_host_id": host, "response_type": "code",
                "redirect_uri": pending["redirect"], "scope": SCOPES, "resource": RESOURCE,
                "state": pending["state"], "nonce": pending["nonce"], "code_challenge_method": "S256",
                "code_challenge": base64.urlsafe_b64encode(
                    hashlib.sha256(pending["verifier"].encode("ascii")).digest()).decode("ascii").rstrip("="),
            }
            if not client_id:
                query["agent_name_hint"] = "Astral Coder"
            elif account and PLAN_SCOPE not in account.get("scopes", []):
                query["prompt"] = "consent"
            if account.get("id_token"):
                query["id_token_hint"] = account["id_token"]
            pending["authorize_url"] = f"{AUTHORIZE}?{urlencode(query)}"
            self.pending = pending
            self.sign_in = {"phase": "waiting", "message": "", "attempt": attempt}
            return attempt

    def authorize_url(self, attempt):
        with self.lock:
            self._expire_attempt()
            if self.pending and attempt == self.pending["attempt"]:
                return self.pending["authorize_url"]
            return None

    def cancel(self, attempt):
        with self.lock:
            self._expire_attempt()
            if self.pending and attempt == self.pending["attempt"]:
                self.pending = None
                self.sign_in = {"phase": "idle", "message": ""}
        return self.status()

    def sign_in_failed(self, message):
        with self.lock:
            self.pending = None
            self.sign_in = {"phase": "error", "message": message}

    def callback(self, params):
        with self.lock:
            pending = self.pending
            supplied = params.get("state", [""])
            if (not pending or time.monotonic() >= pending["deadline"] or len(supplied) != 1
                    or not supplied[0].isascii() or not secrets.compare_digest(supplied[0], pending["state"])):
                return False
            self.pending = None
            self.sign_in = {"phase": "exchanging", "message": ""}
        try:
            if "error" in params:
                raise ChatGPTError("ChatGPT plan authorization didn’t finish. You can try signing in again.")
            codes = params.get("code", [])
            ids = params.get("client_id", [])
            client = (ids or [pending["client"]])[0]
            if (len(codes) != 1 or not codes[0] or len(ids) > 1 or not safe_identifier(client) or client == REGISTER
                    or (pending["client"] and client != pending["client"])):
                raise ChatGPTError("The ChatGPT sign-in response was incomplete. Start a new sign-in.")
            if not pending["client"]:
                with self.storage(write=True) as state:
                    state["unverified_client"] = client
            tokens = oauth_form(TOKEN, {
                "grant_type": "authorization_code", "client_id": client, "code": codes[0],
                "code_verifier": pending["verifier"], "redirect_uri": pending["redirect"], "resource": RESOURCE,
            })
            id_token = tokens.get("id_token")
            if not isinstance(id_token, str) or not id_token:
                raise ChatGPTError("ChatGPT didn’t return an identity. Try signing in again.")
            identity = validate_identity(id_token, client, pending["nonce"])
            if pending["subject"] and pending["subject"] != identity["sub"]:
                raise ChatGPTError("This sign-in did not match the saved ChatGPT account.")
            with self.storage(write=True) as state:
                previous = state["accounts"].get(client, {})
                if previous and previous["subject"] != identity["sub"]:
                    raise ChatGPTError("This registration belongs to a different ChatGPT account.")
                account = {"subject": identity["sub"], "label": identity.get("email") or identity.get("name")
                           or "ChatGPT account", "id_token": id_token}
                update_tokens(account, tokens)
                state["accounts"][client] = account
                state["selected"] = client
                if state.get("unverified_client") == client:
                    state.pop("unverified_client")
        except ChatGPTError as exc:
            self.sign_in_failed(str(exc))
        except (OSError, ValueError, AttributeError):
            self.sign_in_failed("Couldn’t finish ChatGPT sign-in. Try again from Model setup.")
        else:
            with self.lock:
                self.sign_in = {"phase": "completed", "message": ""}
        return True

    def select(self, profile_id):
        with self.storage(write=True) as state:
            if profile_id not in state["accounts"]:
                raise ChatGPTError("Choose a saved ChatGPT account again.")
            state["selected"] = profile_id
        with self.lock:
            if self.sign_in["phase"] == "error":
                self.sign_in = {"phase": "idle", "message": ""}
        return self.status()

    def sign_out(self):
        warning = ""
        with self.storage(write=True) as state:
            client = state["selected"]
            account = state["accounts"].get(client)
            if account and account.get("refresh_token"):
                for attempt in range(2):
                    try:
                        oauth_form(REVOKE, {"client_id": client, "token": account["refresh_token"],
                                            "token_type_hint": "refresh_token"})
                        break
                    except ChatGPTError as exc:
                        if not attempt and exc.status >= 500:
                            time.sleep(0.3)
                            continue
                    except ValueError:
                        pass
                    warning = "Signed out locally. Use ChatGPT Settings to disconnect the session there."
                    break
            if account:
                clear_tokens(account)
        return {**self.status(), "warning": warning}

    def access_token(self, client):
        error = None
        with self.storage(write=True) as state:
            if not client or client != state["selected"]:
                raise ChatGPTError("Choose a ChatGPT account and model in Model setup.")
            account = state["accounts"].get(client)
            if not can_use_plan(account):
                raise ChatGPTError("Sign in and allow ChatGPT plan usage in Model setup.")
            if account.get("refresh_token") and account.get("expires_at", 0) <= time.time() + 60:
                try:
                    replacement = oauth_form(TOKEN, {"grant_type": "refresh_token", "client_id": client,
                                                     "refresh_token": account["refresh_token"], "resource": RESOURCE})
                    update_tokens(account, replacement)
                except ChatGPTError as exc:
                    if exc.code not in TERMINAL_REFRESH_ERRORS:
                        raise
                    clear_tokens(account)
                    error = ChatGPTError("Your ChatGPT session expired. Reconnect it in Model setup.", status=401)
                except (ValueError, AttributeError):
                    raise ChatGPTError("ChatGPT returned an incomplete refresh. Try again.", status=502) from None
            key = account.get("access_token")
            if not error and (not key or PLAN_SCOPE not in account["scopes"]):
                error = ChatGPTError("Allow ChatGPT plan usage before sending a message.")
        if error:
            raise error
        return key

    def models(self, client):
        request = Request(f"{RESOURCE}/models", headers={"Authorization": f"Bearer {self.access_token(client)}"})
        try:
            with open_request(request) as stream:
                result = json.load(stream)
            choices = [{"id": row["slug"], "label": row.get("display_name") or row["slug"]}
                       for row in result["models"] if row.get("visibility") == "list" and isinstance(row.get("slug"), str)]
        except (KeyError, TypeError, AttributeError, ValueError, OSError):
            raise ChatGPTError("ChatGPT couldn’t provide the model list. Try refreshing it.", status=502) from None
        return choices

    def reply(self, client, model, instructions, messages):
        payload = {"model": model, "instructions": instructions, "input": messages, "store": False, "stream": True}
        request = Request(f"{RESOURCE}/responses", data=json.dumps(payload).encode("utf-8"),
                          headers={"Authorization": f"Bearer {self.access_token(client)}",
                                   "Content-Type": "application/json", "Accept": "text/event-stream"})
        try:
            with open_request(request, timeout=180) as stream:
                return response_text(stream)
        except (ValueError, OSError):
            raise ChatGPTError("The ChatGPT response was interrupted. Try again.", status=502) from None
