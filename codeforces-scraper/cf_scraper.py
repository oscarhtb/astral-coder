"""Codeforces problem statement scraper."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag
from curl_cffi import requests

from cf_math import extract_statement_parts, section_to_llm

HEADERS = {
    "Referer": "https://codeforces.com/",
    "Accept-Language": "en-US,en;q=0.9",
}

URL_PATTERNS = (
    re.compile(r"/problemset/problem/(?P<contest_id>\d+)/(?P<index>[A-Z]\d*)", re.I),
    re.compile(r"/contest/(?P<contest_id>\d+)/problem/(?P<index>[A-Z]\d*)", re.I),
    re.compile(r"/gym/(?P<contest_id>\d+)/problem/(?P<index>[A-Z]\d*)", re.I),
)


@dataclass
class ProblemSample:
    input: str
    output: str


@dataclass
class ProblemText:
    title: str
    time_limit: str
    memory_limit: str
    statement: str
    input_spec: str
    output_spec: str
    note: str
    samples: list[ProblemSample] = field(default_factory=list)
    url: str = ""

    def format(self) -> str:
        sections = [
            f"[TITLE]\n{self.title}",
        ]

        limits: list[str] = []
        if self.time_limit:
            limits.append(f"time_limit: {self.time_limit}")
        if self.memory_limit:
            limits.append(f"memory_limit: {self.memory_limit}")
        if limits:
            sections.append("[LIMITS]\n" + "\n".join(limits))

        sections.append(f"[STATEMENT]\n{self.statement}")

        if self.input_spec:
            sections.append(f"[INPUT]\n{self.input_spec}")
        if self.output_spec:
            sections.append(f"[OUTPUT]\n{self.output_spec}")

        for i, sample in enumerate(self.samples, start=1):
            sections.append(f"[SAMPLE_INPUT_{i}]\n{sample.input.rstrip()}")
            sections.append(f"[SAMPLE_OUTPUT_{i}]\n{sample.output.rstrip()}")

        if self.note:
            sections.append(f"[NOTE]\n{self.note}")

        return "\n\n".join(sections).strip()


def parse_problem_url(url: str) -> tuple[str, str, str]:
    """Return (kind, contest_id, index) from a Codeforces problem URL."""
    parsed = urlparse(url.strip())
    if parsed.netloc and "codeforces.com" not in parsed.netloc:
        raise ValueError(f"Invalid URL (not codeforces.com): {url}")

    path = parsed.path.rstrip("/")
    for pattern in URL_PATTERNS:
        match = pattern.search(path)
        if match:
            kind = "gym" if "/gym/" in path else "contest"
            return kind, match.group("contest_id"), match.group("index").upper()

    raise ValueError(
        "Unrecognized URL. Examples:\n"
        "  https://codeforces.com/problemset/problem/4/A\n"
        "  https://codeforces.com/contest/4/problem/A"
    )


def build_fetch_url(kind: str, contest_id: str, index: str) -> str:
    if kind == "gym":
        return f"https://codeforces.com/gym/{contest_id}/problem/{index}"
    return f"https://codeforces.com/contest/{contest_id}/problem/{index}"


def normalize_problem_url(url: str) -> str:
    kind, contest_id, index = parse_problem_url(url)
    return build_fetch_url(kind, contest_id, index)


def _section_text(stmt: Tag, class_name: str) -> str:
    div = stmt.find("div", class_=class_name)
    if not div:
        return ""
    return section_to_llm(div)


def _extract_samples(stmt: Tag) -> list[ProblemSample]:
    samples: list[ProblemSample] = []
    for sample_div in stmt.select("div.sample-test"):
        inp = sample_div.find("div", class_="input")
        out = sample_div.find("div", class_="output")
        inp_pre = inp.find("pre") if inp else None
        out_pre = out.find("pre") if out else None
        if inp_pre and out_pre:
            samples.append(
                ProblemSample(
                    input=inp_pre.get_text(),
                    output=out_pre.get_text(),
                )
            )
    return samples


def parse_problem_html(html: str, url: str = "") -> ProblemText:
    soup = BeautifulSoup(html, "html.parser")
    stmt = soup.find("div", class_="problem-statement")
    if not stmt:
        raise RuntimeError(
            "Problem statement not found in HTML. "
            "Possible Cloudflare block or invalid page."
        )

    header = stmt.find("div", class_="header")
    title_div = header.find("div", class_="title") if header else None
    time_div = header.find("div", class_="time-limit") if header else None
    memory_div = header.find("div", class_="memory-limit") if header else None

    return ProblemText(
        title=title_div.get_text(strip=True) if title_div else "",
        time_limit=time_div.get_text(" ", strip=True) if time_div else "",
        memory_limit=memory_div.get_text(" ", strip=True) if memory_div else "",
        statement=extract_statement_parts(stmt),
        input_spec=_section_text(stmt, "input-specification"),
        output_spec=_section_text(stmt, "output-specification"),
        note=_section_text(stmt, "note"),
        samples=_extract_samples(stmt),
        url=url,
    )


def fetch_problem(url: str, timeout: int = 20) -> ProblemText:
    fetch_url = normalize_problem_url(url)

    response = requests.get(
        fetch_url,
        headers=HEADERS,
        timeout=timeout,
        impersonate="chrome120",
    )
    response.raise_for_status()

    if "problem-statement" not in response.text:
        raise RuntimeError(
            "Response did not include a problem statement. Try again later."
        )

    return parse_problem_html(response.text, fetch_url)
