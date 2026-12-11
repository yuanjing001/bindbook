"""Render an article as Markdown and as plain text for WeChat Reading."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from markdownify import markdownify

_FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_TABLE_RULE_RE = re.compile(r"^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$")
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_NESTED_LINK_RE = re.compile(r"\[\[([^\]]*)\]\]\(([^)]*)\)")
_CODE_FENCE_RE = re.compile(r"^```[^\n]*$", re.MULTILINE)
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_QUOTE_RE = re.compile(r"^\s{0,3}>\s?", re.MULTILINE)
_BULLET_RE = re.compile(r"^(\s*)[-*+]\s+", re.MULTILINE)
_ORDERED_RE = re.compile(r"^(\s*)(\d+)\.\s+", re.MULTILINE)
_HR_RE = re.compile(r"^\s{0,3}(?:-{3,}|\*{3,}|_{3,})\s*$", re.MULTILINE)
_STRONG_RE = re.compile(r"\*\*([^*]+)\*\*")
_EM_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_STRIKE_RE = re.compile(r"~~([^~]+)~~")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")


def html_to_markdown(html: str) -> str:
    """Convert an article HTML fragment into structured Markdown."""
    if not html.strip():
        return ""
    text = markdownify(
        html,
        heading_style="ATX",
        bullets="-",
        strong_em_symbol="*",
    )
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def _yaml_value(value: str) -> str:
    """Quote a value so YAML front matter stays parseable."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("\n", " ").strip()
    return f'"{escaped}"'


def build_markdown_document(title: str, body: str, **meta: str) -> str:
    """Wrap a Markdown body in YAML front matter."""
    lines = ["---", f"title: {_yaml_value(title)}"]
    for key, value in meta.items():
        if value:
            lines.append(f"{key}: {_yaml_value(value)}")
    lines.append(f"imported_at: {_yaml_value(datetime.now(timezone.utc).isoformat(timespec='seconds'))}")
    lines.extend(["---", ""])
    return "\n".join(lines) + "\n" + body.strip() + "\n"


def _table_to_text(line: str) -> str:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return "  ".join(cell for cell in cells if cell)


def markdown_to_text(markdown: str) -> str:
    """Strip Markdown syntax so the result reads naturally out loud.

    WeChat Reading imports plain text, so headings lose their markers and
    links keep only their label - a URL read aloud is just noise.
    """
    text = _FRONTMATTER_RE.sub("", markdown)

    lines: list[str] = []
    for line in text.splitlines():
        if _TABLE_RULE_RE.match(line):
            continue
        lines.append(line)
    text = "\n".join(lines)

    text = _IMAGE_RE.sub("", text)
    text = _NESTED_LINK_RE.sub(r"[\1](\2)", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _CODE_FENCE_RE.sub("", text)
    text = text.replace("```", "")
    text = _HEADING_RE.sub("", text)
    text = _QUOTE_RE.sub("", text)
    text = _BULLET_RE.sub(r"\1· ", text)
    text = _ORDERED_RE.sub(r"\1\2. ", text)
    text = _HR_RE.sub("", text)
    text = _STRONG_RE.sub(r"\1", text)
    text = _EM_RE.sub(r"\1", text)
    text = _STRIKE_RE.sub(r"\1", text)
    text = _INLINE_CODE_RE.sub(r"\1", text)

    text = "\n".join(
        _table_to_text(line) if line.strip().startswith("|") else line
        for line in text.splitlines()
    )
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def build_text_document(title: str, body: str, **meta: str) -> str:
    """Build the plain-text file that WeChat Reading imports."""
    header = [title]
    details = [
        value
        for key, value in meta.items()
        if key in {"author", "date", "source"} and value
    ]
    if details:
        header.append(" · ".join(details))
    return "\n".join(header) + "\n\n" + body.strip() + "\n"
