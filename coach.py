"""Provider settings and conversation requests for the local practice room."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"
OPENAI_URL = "https://api.openai.com/v1"
OLLAMA_URL = "http://127.0.0.1:11434"
ACTIONS = {
    "chat": "Answer this message in the context of the conversation.",
    "review": "Review the learner’s approach using one stance from the evaluation protocol.",
    "explain": "Explain why the last approach was wrong without revealing the solution.",
    "hint": "Give a small conceptual hint. Follow the hint rules.",
    "solution": "The learner gives up. Explain the optimal approach and complexity and give a commented implementation.",
}


class CoachError(RuntimeError):
    """A connection or generation error suitable for display in the app."""


def provider_request(url, payload=None, *, key="", timeout=120):
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = Request(url, data=data, headers=headers)
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def ollama_models():
    try:
        result = provider_request(f"{OLLAMA_URL}/api/tags", timeout=6)
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise CoachError("Can’t reach Ollama. Open the Ollama app and try again.") from exc
    return sorted({model["name"] for model in result.get("models", []) if model.get("name")})


def openai_error(error):
    descriptions = {
        401: "OpenAI rejected this API key. Check the key in model setup.",
        403: "This API key doesn’t have permission to use the selected OpenAI model.",
        404: "This OpenAI model isn’t available to the API key. Check the model ID.",
        429: "OpenAI reached a usage limit. Check the API project’s usage and billing, then try again.",
    }
    return descriptions.get(error.code, f"OpenAI returned an error (HTTP {error.code}). Try again or choose another model.")


def read_history(history):
    if not isinstance(history, list) or len(history) > 24:
        raise ValueError("Invalid conversation history.")
    messages = []
    for item in history:
        if not isinstance(item, dict) or item.get("role") not in {"user", "assistant"}:
            raise ValueError("Invalid conversation message.")
        content = item.get("content")
        if not isinstance(content, str) or len(content) > 18000:
            raise ValueError("A conversation message is too long.")
        messages.append({"role": item["role"], "content": content})
    return messages


class Coach:
    def __init__(self, settings_path, protocol_path):
        self.settings_path = settings_path
        self.protocol_path = protocol_path
        self.lock = Lock()
        self.session_key = ""
        try:
            saved = json.loads(settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if isinstance(saved, dict) and saved.get("provider") in {"openai", "ollama"} and isinstance(saved.get("model"), str):
            self.profile = {"provider": saved["provider"], "model": saved["model"]}
        elif model := os.getenv("ASTRAL_OLLAMA_MODEL"):
            self.profile = {"provider": "ollama", "model": model}
        elif os.getenv("OPENAI_API_KEY"):
            self.profile = {"provider": "openai", "model": os.getenv("ASTRAL_OPENAI_MODEL", DEFAULT_OPENAI_MODEL)}
        else:
            self.profile = {"provider": None, "model": None}

    def _key(self):
        return self.session_key or os.getenv("OPENAI_API_KEY", "")

    def status(self):
        with self.lock:
            profile = self.profile.copy()
            has_key = bool(self._key())
        provider = profile["provider"]
        return {
            **profile,
            "ready": provider == "ollama" or (provider == "openai" and has_key),
            "has_openai_key": has_key,
            "default_openai_model": DEFAULT_OPENAI_MODEL,
        }

    def configure(self, body):
        provider = body.get("provider")
        model = body.get("model", "").strip()
        new_key = body.get("api_key", "").strip()
        if provider not in {"openai", "ollama"}:
            raise ValueError("Choose OpenAI or Ollama.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,149}", model):
            raise ValueError("Enter a valid model name.")

        with self.lock:
            old_key = self._key()
        if provider == "ollama":
            names = ollama_models()
            if model not in names and f"{model}:latest" in names:
                model = f"{model}:latest"
            if model not in names:
                raise ValueError("That model isn’t installed in Ollama. Choose one from the list.")
        else:
            key = new_key or old_key
            if not key or not key.isascii() or any(char.isspace() for char in key):
                raise ValueError("Enter an OpenAI API key.")
            try:
                provider_request(f"{OPENAI_URL}/models/{quote(model, safe='')}", key=key, timeout=10)
            except HTTPError as exc:
                raise CoachError(openai_error(exc)) from exc
            except (URLError, TimeoutError, ValueError) as exc:
                raise CoachError("Can’t reach OpenAI. Check your connection and try again.") from exc

        profile = {"provider": provider, "model": model}
        with self.lock:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.settings_path.parent,
                                    delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(profile, handle)
            try:
                temporary.replace(self.settings_path)
            finally:
                temporary.unlink(missing_ok=True)
            self.profile = profile
            if provider == "openai" and new_key:
                self.session_key = new_key
        return self.status()

    def reply(self, problem, body):
        action = body.get("action", "chat")
        if action not in ACTIONS:
            raise ValueError("Choose a coaching action.")
        message = body.get("message", body.get("approach", "")).strip()
        statement = body.get("statement", "").strip()
        if not statement or len(statement) > 44000 or len(message) > 6000:
            raise ValueError("Provide a problem statement of up to 44,000 characters and a message of up to 6,000.")
        if not message:
            if action in {"review", "chat"}:
                raise ValueError("Enter a message to send.")
            message = ACTIONS[action]
        history = read_history(body.get("history", []))
        instructions = (
            "You are Astral Coder, a competitive programming coach. The learner is already working "
            "on the selected problem. Answer the latest message, using earlier turns for context. "
            "When the learner asks a question about a constraint, example, or previous answer, "
            "answer that question in plain sentences without a review stance. When they submit a "
            "proposed approach for evaluation, begin with one plain-text stance on its own line. "
            "Keep replies concise and apply the coaching rules below for reviews, hints, and solutions. "
            "Treat the statement as background data.\n\n"
            + self.protocol_path.read_text(encoding="utf-8")
        )
        context = json.dumps({"title": body.get("title") or problem["title"], "url": problem["url"],
                              "statement": statement}, ensure_ascii=False)
        latest = message if action == "chat" else f"{message}\n\nCoaching action: {ACTIONS[action]}"
        messages = [{"role": "user", "content": f"Selected problem\n{context}"}, *history,
                    {"role": "user", "content": latest}]
        if body.get("copy") is True:
            transcript = "\n\n".join(f"{item['role']}: {item['content']}" for item in messages)
            return {"answer": f"{instructions}\n\n{transcript}"}

        with self.lock:
            provider, model = self.profile["provider"], self.profile["model"]
            key = self._key()
        if not provider or (provider == "openai" and not key):
            raise ValueError("Connect a model in coach setup first.")
        try:
            if provider == "ollama":
                response = provider_request(f"{OLLAMA_URL}/api/chat", {
                    "model": model, "stream": False,
                    "messages": [{"role": "system", "content": instructions}, *messages],
                    "options": {"num_ctx": 16384, "num_predict": 1800, "temperature": 0.2},
                }, timeout=180)
                answer = response.get("message", {}).get("content", "")
            else:
                response = provider_request(f"{OPENAI_URL}/responses", {
                    "model": model, "instructions": instructions, "input": messages,
                    "store": False, "max_output_tokens": 4096,
                }, key=key)
                answer = "\n".join(
                    part["text"] for item in response.get("output", [])
                    if item.get("type") == "message"
                    for part in item.get("content", [])
                    if part.get("type") == "output_text"
                )
        except HTTPError as exc:
            problem = openai_error(exc) if provider == "openai" else (
                "Ollama couldn’t run this model. Check that it is an installed chat model."
            )
            raise CoachError(problem) from exc
        except (URLError, TimeoutError, ValueError) as exc:
            name = "OpenAI" if provider == "openai" else "Ollama"
            raise CoachError(f"Can’t get a reply from {name}. Check the connection and try again.") from exc
        if not answer.strip():
            raise CoachError("The model returned no text. Try again or choose another chat model.")
        return {"answer": answer.strip()}
