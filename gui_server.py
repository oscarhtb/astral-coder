"""Run the Astral Coder practice room on a loopback address."""

import argparse
import json
import random
import re
import socket
import sys
import webbrowser
from dataclasses import asdict
from functools import lru_cache
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import parse_qs, urlsplit

if __package__:
    from .antigravity import Antigravity, AntigravityError
    from .chatgpt_plan import ChatGPTError, ChatGPTPlan
    from .coach import Coach, CoachError, ollama_models
    from .fetch import load_problemset
else:
    from antigravity import Antigravity, AntigravityError
    from chatgpt_plan import ChatGPTError, ChatGPTPlan
    from coach import Coach, CoachError, ollama_models
    from fetch import load_problemset

ROOT = Path(__file__).resolve().parent
SCRAPER = ROOT / "codeforces-scraper"
sys.path[:0] = [str(ROOT / ".vendor"), str(SCRAPER), str(SCRAPER / "vendor")]
from cf_urls import build_fetch_url, parse_problem_url

CHATGPT = ChatGPTPlan()
ANTIGRAVITY = Antigravity(CHATGPT.path.parent / "antigravity")
# Keep existing progress in editable checkouts and out of site-packages in installed copies.
STATE_DIR = ROOT if (ROOT / "pyproject.toml").is_file() else CHATGPT.path.parent
SOLVED_PATH = STATE_DIR / "solved.txt"
SOLVED_LOCK = Lock()
COACH = Coach(STATE_DIR / ".astral-coach.json", ROOT / "AGENTS.md", CHATGPT, ANTIGRAVITY)
DEFAULT_PORT = 8765
ID_PATTERN = r"(?:(gym)/)?(\d+)([A-Z]\d*|/\d+)"
PROBLEM_ID = re.compile(ID_PATTERN, re.I)
SOLVED_ENTRY = re.compile(rf"\s*({ID_PATTERN})\s*-\s*done\s*", re.I)
PAGE_SIZE = 7
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}
QUICK_REFERENCE = {
    "4A": {
        "statement": "Pete and Billy want to split a watermelon weighing w kilograms into two pieces. Each piece must have a positive, even integer weight. The pieces may have different weights. Decide if such a split is possible.",
        "input_spec": "One integer w (1 ≤ w ≤ 100), the weight of the watermelon in kilograms.",
        "output_spec": "Print YES if a valid split exists. Otherwise, print NO.",
        "time_limit": "1 second",
        "memory_limit": "64 MB",
        "samples": [{"input": "8", "output": "YES"}],
        "note": "",
    },
}


@lru_cache(maxsize=1)
def catalog():
    problemset = load_problemset()
    counts = {(p["contestId"], p["index"]): p["solvedCount"]
              for p in problemset["problemStatistics"] if "contestId" in p}
    problems = {}
    rows = [p for p in problemset["problems"] if "contestId" in p]
    rows.sort(key=lambda row: counts.get((row["contestId"], row["index"]), 0), reverse=True)
    for row in rows:
        contest, index = row["contestId"], row["index"]
        key = problem_key("contest", contest, index)
        problems[key] = {
            "id": key, "title": row["name"], "rating": row.get("rating"),
            "tags": row.get("tags", []), "url": build_fetch_url("contest", contest, index),
        }
    return problems, list(problems.values())


def problem_key(kind, contest, index):
    prefix = "gym/" if kind == "gym" else ""
    separator = "/" if index.isdecimal() else ""
    return f"{prefix}{contest}{separator}{index}"


def problem_metadata(reference):
    match = PROBLEM_ID.fullmatch(reference.strip())
    if match:
        kind, contest, index = match.groups()
        kind = "gym" if kind else "contest"
        index = index.lstrip("/")
    else:
        kind, contest, index = parse_problem_url(reference)
    contest, index = str(int(contest)), index.upper()
    key = problem_key(kind, contest, index)
    known, _ = catalog()
    return known.get(key) or {
        "id": key, "title": f"Problem {contest}{index}", "rating": None, "tags": [],
        "url": build_fetch_url(kind, contest, index),
    }


def solved_id(line):
    entry = SOLVED_ENTRY.fullmatch(line)
    return entry[1].upper().replace("GYM/", "gym/") if entry else None


def solved_lines():
    return SOLVED_PATH.read_text(encoding="utf-8-sig").splitlines() if SOLVED_PATH.exists() else []


def solved_ids(lines):
    return {key for line in lines if (key := solved_id(line))}


def update_solved(key, done):
    with SOLVED_LOCK:
        lines = solved_lines()
        current = solved_ids(lines)
        if (key in current) == done:
            return current
        updated = [*lines, f"{key} - done"] if done else [
            line for line in lines if solved_id(line) != key
        ]
        SOLVED_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=SOLVED_PATH.parent,
                                delete=False) as handle:
            temporary = Path(handle.name)
            if updated:
                handle.write("\n".join(updated) + "\n")
        try:
            temporary.replace(SOLVED_PATH)
        finally:
            temporary.unlink(missing_ok=True)
        return solved_ids(updated)


def list_problems(params):
    known, popular = catalog()
    done = solved_ids(solved_lines())
    if params.get("view") == "solved":
        external = sorted(done - known.keys())
        pool = [p for p in popular if p["id"] in done] + [problem_metadata(key) for key in external]
    else:
        pool = popular
    query = params.get("q", "").strip()
    exact = query.upper()
    if exact in known:
        pool = [p for p in pool if p["id"] == exact]
    words = query.lower().split()
    rating = params.get("rating", "")
    low, high = map(int, rating.split("-")) if rating else (0, 10000)
    results = [
        p for p in pool
        if all(word in f'{p["id"]} {p["title"]}'.lower() for word in words)
        and (not rating or (p["rating"] is not None and low <= p["rating"] <= high))
    ]
    pages = max(1, (len(results) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(1, min(int(params.get("page", 1)), pages))
    start = (page - 1) * PAGE_SIZE
    rows = results[start:start + PAGE_SIZE]
    if params.get("shuffle") == "1":
        eligible = [p for p in results if p["id"] != params.get("exclude")]
        rows = [random.choice(eligible)] if eligible else results[:1]
    return {"problems": rows, "count": len(results), "total": len(known),
            "page": page, "pages": pages, "offset": start, "solved": sorted(done)}


@lru_cache(maxsize=128)
def scrape_statement(url):
    from cf_scraper import fetch_problem

    statement = asdict(fetch_problem(url))
    if not statement["statement"]:
        raise RuntimeError("Empty problem statement")
    return statement


def get_problem(reference, refresh):
    problem = problem_metadata(reference)
    preview = QUICK_REFERENCE.get(problem["id"])
    if preview and not refresh:
        return {**problem, **preview, "source": "preview"}
    try:
        statement = scrape_statement(problem["url"])
    except ImportError:
        issue = "Install the scraper dependencies to fetch statements inside Astral Coder."
    except Exception as exc:
        print(f"Codeforces fetch failed for {problem['id']}: {exc}", file=sys.stderr)
        issue = "Codeforces couldn’t load the statement. You can retry or paste it below."
    else:
        return {**problem, **statement, "title": problem["title"] if problem["rating"] is not None
                else statement["title"] or problem["title"], "source": "codeforces"}
    return {**problem, **(preview or {}), "source": "preview" if preview else "unavailable",
            "notice": issue}


class PracticeRoom(BaseHTTPRequestHandler):
    def respond(self, status, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed_hosts(self):
        port = self.server.server_port
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def log_request(self, code="-", size="-"):
        path = getattr(self, "path", "").split("?", 1)[0]
        if path == "/auth/callback" or path.startswith("/auth/start/"):
            route = "/auth/callback" if path == "/auth/callback" else "/auth/start"
            self.log_message('"%s %s %s" %s %s', self.command, route, self.request_version, code, size)
        else:
            super().log_request(code, size)

    def chatgpt_error(self, exc):
        self.respond(exc.status, {"error": str(exc), "code": exc.code, "request_id": exc.request_id})

    def redirect(self, location):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()

    def chatgpt_callback(self, url):
        accepted = CHATGPT.callback(parse_qs(url.query, keep_blank_values=True))
        self.redirect("/auth/result" if accepted else "/auth/result?expired=1")

    def chatgpt_result(self, expired):
        state = CHATGPT.status()
        sign_in = state["sign_in"]
        if expired:
            message = "This sign-in link is no longer active. Start again from Model setup."
        elif sign_in["phase"] == "error":
            message = sign_in["message"]
        elif state["ready"]:
            message = "ChatGPT is connected. Return to Astral Coder to choose a model."
        else:
            message = "Return to Astral Coder to review your ChatGPT account and plan permissions."
        page = (
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>ChatGPT sign-in · Astral Coder</title><link rel="stylesheet" href="/app.css">'
            '<main class="auth-return card"><h1>ChatGPT sign-in</h1>'
            f'<p>{escape(message)}</p><a class="button primary" href="/">Return to Astral Coder</a></main></html>'
        )
        self.respond(HTTPStatus.OK, page.encode("utf-8"), "text/html")

    def do_GET(self):
        if self.headers.get("Host") not in self.allowed_hosts():
            self.respond(HTTPStatus.FORBIDDEN, {"error": "Use the local practice room URL."})
            return
        url = urlsplit(self.path)
        params = {key: values[-1] for key, values in parse_qs(url.query).items()}
        try:
            if url.path.startswith("/auth/start/"):
                self.redirect(CHATGPT.authorize_url(url.path.removeprefix("/auth/start/")) or "/auth/result?expired=1")
                return
            if url.path == "/auth/callback":
                self.chatgpt_callback(url)
                return
            if url.path == "/auth/result":
                self.chatgpt_result(params.get("expired") == "1")
                return
            if url.path in STATIC:
                asset, mime = STATIC[url.path]
                self.respond(HTTPStatus.OK, (ROOT / "gui" / asset).read_bytes(), mime)
                return
            if url.path == "/api/catalog":
                payload = list_problems(params)
            elif url.path == "/api/problem":
                payload = get_problem(params.get("id", "4A"), params.get("refresh") == "1")
            elif url.path == "/api/coach":
                payload = COACH.status()
            elif url.path == "/api/coach/models":
                payload = {"models": ollama_models()}
            elif url.path == "/api/chatgpt":
                payload = CHATGPT.status()
            elif url.path == "/api/chatgpt/models":
                client = CHATGPT.status()["selected"]
                payload = {"account": client, "models": CHATGPT.models(client)}
            elif url.path == "/api/antigravity":
                payload = ANTIGRAVITY.status(refresh=params.get("refresh") == "1")
            else:
                self.respond(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
                return
            self.respond(HTTPStatus.OK, payload)
        except (TypeError, ValueError) as exc:
            self.respond(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except CoachError as exc:
            self.respond(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
        except ChatGPTError as exc:
            self.chatgpt_error(exc)

    def do_POST(self):
        origins = {f"http://{host}" for host in self.allowed_hosts()}
        origin = self.headers.get("Origin")
        if (self.headers.get("Host") not in self.allowed_hosts()
                or (origin and origin not in origins)
                or self.headers.get_content_type() != "application/json"):
            self.respond(HTTPStatus.FORBIDDEN, {"error": "Use the local practice room to make changes."})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 550000:
                raise ValueError("Invalid request size.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/solved":
                if not isinstance(body.get("done"), bool):
                    raise ValueError("Choose a solved status.")
                done = update_solved(problem_metadata(body["id"])["id"], body["done"])
                payload = {"solved": sorted(done)}
            elif self.path == "/api/coach":
                payload = COACH.reply(problem_metadata(body["problem"]), body)
            elif self.path == "/api/coach/settings":
                payload = COACH.configure(body)
            elif self.path == "/api/chatgpt/sign-in":
                CHATGPT.start(self.server.server_port, body.get("account", ""),
                              new_account=body.get("new_account") is True)
                payload = CHATGPT.status()
            elif self.path == "/api/chatgpt/cancel":
                payload = CHATGPT.cancel(body.get("attempt", ""))
            elif self.path == "/api/chatgpt/select":
                payload = CHATGPT.select(body["account"])
            elif self.path == "/api/chatgpt/sign-out":
                payload = CHATGPT.sign_out()
            elif self.path == "/api/antigravity/sign-in":
                payload = ANTIGRAVITY.sign_in()
            elif self.path == "/api/antigravity/cancel":
                ANTIGRAVITY.cancel()
                payload = ANTIGRAVITY.status()
            else:
                self.respond(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
                return
            self.respond(HTTPStatus.OK, payload)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            self.respond(HTTPStatus.BAD_REQUEST, {"error": f"Invalid request. {exc}"})
        except CoachError as exc:
            self.respond(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
        except ChatGPTError as exc:
            self.chatgpt_error(exc)
        except AntigravityError as exc:
            self.respond(HTTPStatus.BAD_GATEWAY, {"error": str(exc), "code": exc.code})
        except OSError:
            self.respond(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Couldn’t save your changes on this computer."})


class PracticeRoomServer(ThreadingHTTPServer):
    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows can let two servers bind the same port with SO_REUSEADDR.
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port, *, open_browser):
    try:
        server = PracticeRoomServer(("127.0.0.1", port), PracticeRoom)
    except (OSError, OverflowError) as exc:
        print(f"Could not start Astral Coder on port {port}: {exc}", file=sys.stderr)
        print("Choose a different port with --port.", file=sys.stderr)
        return 1
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Astral Coder is ready at {url}", flush=True)
        try:
            if open_browser:
                webbrowser.open(url)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            ANTIGRAVITY.cancel(wait=True)
    return 0


def cli():
    parser = argparse.ArgumentParser(prog="astral-coder", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    activate = commands.add_parser("activate", help="Start the practice room and open the browser.")
    activate.add_argument("--port", type=int, default=DEFAULT_PORT)
    return serve(parser.parse_args().port, open_browser=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="Open the practice room in a browser.")
    args = parser.parse_args()
    return serve(args.port, open_browser=args.open)


if __name__ == "__main__":
    raise SystemExit(main())
