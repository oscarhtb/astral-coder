"""Convert Codeforces HTML math markup to LaTeX for LLM consumption."""

from __future__ import annotations

import re

from bs4 import NavigableString, Tag

DISPLAY_MATH_RE = re.compile(r"^\s*\${6}(.+?)\${6}\s*$", re.DOTALL)
INLINE_MATH_RE = re.compile(r"\${3}(.+?)\${3}")

UNICODE_TO_LATEX = {
    "\u2009": " ",
    "\u202f": " ",
    "\u00a0": " ",
    "≤": r"\le",
    "≥": r"\ge",
    "≠": r"\ne",
    "×": r"\times",
    "·": r"\cdot",
    "…": r"\ldots",
    "−": "-",
    "—": "---",
    "→": r"\to",
    "∞": r"\infty",
}

TEX_STYLE_MAP = {
    "tex-font-style-bf": r"\textbf",
    "tex-font-style-it": r"\textit",
    "tex-font-style-tt": r"\texttt",
}


def _normalize_unicode(text: str) -> str:
    for src, dst in UNICODE_TO_LATEX.items():
        text = text.replace(src, dst)
    return text


def _collapse_spaces(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _strip_math_delimiters(text: str) -> str:
    return _normalize_unicode(text.strip())


def _tag_classes(tag: Tag) -> set[str]:
    return set(tag.get("class") or [])


def _has_class(tag: Tag, class_name: str) -> bool:
    return class_name in _tag_classes(tag)


def _inner_latex(tag: Tag) -> str:
    """Convert a math fragment to LaTeX without surrounding $ delimiters."""
    if isinstance(tag, NavigableString):
        return _normalize_unicode(str(tag))

    if not isinstance(tag, Tag):
        return ""

    name = tag.name
    classes = _tag_classes(tag)

    if name == "sub" and _has_class(tag, "lower-index"):
        return "_{" + _join_children_latex(tag) + "}"

    if name == "sup" and _has_class(tag, "upper-index"):
        return "^{" + _join_children_latex(tag) + "}"

    if name == "sub":
        return "_{" + _join_children_latex(tag) + "}"

    if name == "sup":
        return "^{" + _join_children_latex(tag) + "}"

    if name == "i":
        return _join_children_latex(tag)

    if name == "br":
        return r" \\ "

    for cls, command in TEX_STYLE_MAP.items():
        if cls in classes:
            return f"{command}{{{_join_children_latex(tag)}}}"

    if name == "span" and "tex-span" in classes:
        return _join_children_latex(tag)

    if name == "span":
        return _join_children_latex(tag)

    if name == "p":
        return _join_children_latex(tag)

    return _join_children_latex(tag)


def _join_children_latex(tag: Tag) -> str:
    return "".join(_inner_latex(child) for child in tag.children)


def _wrap_inline_math(latex: str) -> str:
    latex = _collapse_spaces(latex)
    if not latex:
        return ""
    return f"${latex}$"


def _normalize_dollar_text(text: str) -> str:
    text = DISPLAY_MATH_RE.sub(r"$$\1$$", text)
    text = INLINE_MATH_RE.sub(r"$\1$", text)
    return _normalize_unicode(text)


def _node_to_llm(node) -> str:
    if isinstance(node, NavigableString):
        return _normalize_dollar_text(str(node))

    if not isinstance(node, Tag):
        return ""

    name = node.name
    classes = _tag_classes(node)

    if name == "p":
        return _paragraph_to_llm(node)

    if name in {"ul", "ol"}:
        items = [_paragraph_to_llm(li) for li in node.find_all("li", recursive=False)]
        return "\n".join(f"- {item}" for item in items if item)

    if name == "li":
        return _paragraph_to_llm(node)

    if name == "div" and "section-title" in classes:
        return node.get_text(strip=True)

    if name == "span" and "tex-span" in classes:
        return _wrap_inline_math(_inner_latex(node))

    if name == "span" and classes & set(TEX_STYLE_MAP):
        return _wrap_inline_math(_inner_latex(node))

    if name == "br":
        return "\n"

    return "".join(_node_to_llm(child) for child in node.children)


def _paragraph_to_llm(p: Tag) -> str:
    raw = p.get_text(strip=True)
    display = DISPLAY_MATH_RE.match(raw)
    if display:
        body = _strip_math_delimiters(display.group(1))
        return f"$${body}$$"

    parts: list[str] = []
    for child in p.children:
        if isinstance(child, NavigableString):
            parts.append(_normalize_dollar_text(str(child)))
        elif isinstance(child, Tag):
            classes = _tag_classes(child)
            if child.name == "span" and "tex-span" in classes:
                parts.append(_wrap_inline_math(_inner_latex(child)))
            elif child.name == "span" and classes & set(TEX_STYLE_MAP):
                parts.append(_wrap_inline_math(_inner_latex(child)))
            elif child.name == "br":
                parts.append("\n")
            else:
                parts.append(_node_to_llm(child))

    return _collapse_spaces("".join(parts))


def block_to_llm(tag: Tag) -> str:
    """Convert a problem-statement block (p, div, ul, ...) to LLM text."""
    if tag.name == "p":
        return _paragraph_to_llm(tag)

    if tag.name in {"ul", "ol"}:
        return _node_to_llm(tag)

    if tag.name == "div" and "section-title" in _tag_classes(tag):
        return tag.get_text(strip=True)

    parts: list[str] = []
    for child in tag.children:
        if isinstance(child, NavigableString):
            text = _normalize_dollar_text(str(child))
            if text.strip():
                parts.append(text)
        elif isinstance(child, Tag):
            converted = block_to_llm(child)
            if converted:
                parts.append(converted)

    return _collapse_spaces("\n\n".join(parts))


def section_to_llm(section: Tag) -> str:
    """Convert a full section div (input-spec, output-spec, note, etc.)."""
    parts: list[str] = []
    for child in section.children:
        if isinstance(child, NavigableString):
            continue
        if not isinstance(child, Tag):
            continue
        if "section-title" in _tag_classes(child):
            continue
        converted = block_to_llm(child)
        if converted:
            parts.append(converted)
    return _collapse_spaces("\n\n".join(parts))


def extract_statement_parts(stmt: Tag) -> str:
    stop_classes = {
        "input-specification",
        "output-specification",
        "sample-tests",
        "note",
    }
    parts: list[str] = []

    for child in stmt.find_all(recursive=False):
        if not isinstance(child, Tag):
            continue
        classes = _tag_classes(child)
        if "header" in classes:
            continue
        if classes & stop_classes:
            break
        converted = block_to_llm(child)
        if converted:
            parts.append(converted)

    return _collapse_spaces("\n\n".join(parts))
