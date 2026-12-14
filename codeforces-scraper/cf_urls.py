"""Codeforces problem URL parsing shared by the CLI and practice room."""

import re
from urllib.parse import urlparse

INDEX = r"([A-Z]\d*|\d+)"
URL_PATTERNS = (
    re.compile(rf"/problemset/problem/(\d+)/{INDEX}", re.I),
    re.compile(rf"/contest/(\d+)/problem/{INDEX}", re.I),
    re.compile(rf"/gym/(\d+)/problem/{INDEX}", re.I),
)


def parse_problem_url(url: str) -> tuple[str, str, str]:
    parsed = urlparse(url.strip())
    if parsed.netloc and (
        parsed.scheme not in {"", "http", "https"}
        or parsed.netloc.lower() not in {"codeforces.com", "www.codeforces.com"}
    ):
        raise ValueError("Use a Codeforces contest, problemset, or gym problem URL.")

    path = parsed.path.rstrip("/")
    for pattern in URL_PATTERNS:
        match = pattern.fullmatch(path)
        if match:
            kind = "gym" if path.lower().startswith("/gym/") else "contest"
            return kind, match[1], match[2].upper()

    raise ValueError("Use a Codeforces problem URL such as https://codeforces.com/problemset/problem/4/A.")


def build_fetch_url(kind: str, contest_id: str, index: str) -> str:
    return f"https://codeforces.com/{kind}/{contest_id}/problem/{index}"


def normalize_problem_url(url: str) -> str:
    return build_fetch_url(*parse_problem_url(url))
