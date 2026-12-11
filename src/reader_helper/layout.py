"""Convert an extracted article body into EPUB-ready XHTML chapters."""

from __future__ import annotations

import re
from dataclasses import dataclass

from lxml import etree, html as lxml_html

DROP_TAGS = ("script", "style", "noscript", "iframe", "object", "embed", "form", "svg")

MIN_CHAPTER_CHARS = 120

_CF_EMAIL_PATH = "/cdn-cgi/l/email-protection"

# Links back into WeChat are navigation noise in a book: they are read out
# loud as URLs and they point at articles the reader already has.
_WECHAT_LINK_RE = re.compile(r"^https?://mp\.weixin\.qq\.com/", re.IGNORECASE)


def _decode_cf_email(value: str) -> str:
    """Decode a Cloudflare-obfuscated email address.

    The first byte is the XOR key, every following byte is masked with it.
    """
    try:
        raw = bytes.fromhex(value.strip())
    except ValueError:
        return ""
    if not raw:
        return ""
    key = raw[0]
    return bytes(byte ^ key for byte in raw[1:]).decode("utf-8", "replace")


@dataclass
class Chapter:
    """One navigable unit of the book."""

    title: str
    body: str  # inner XHTML markup


def parse_fragment(body_html: str) -> etree._Element:
    """Parse an HTML fragment into a detachable tree."""
    if not body_html.strip():
        return lxml_html.fragment_fromstring("<div></div>", create_parent="div")
    try:
        return lxml_html.fragment_fromstring(body_html, create_parent="div")
    except (etree.ParserError, ValueError):
        return lxml_html.fragment_fromstring("<div></div>", create_parent="div")


# WeChat appends a reward QR code to the end of an article. The wording in
# front of it is consistent enough to recognise it.
_DONATION_MARKERS = (
    "赞赏",
    "打赏",
    "长按识别",
    "长按下图",
    "感谢支持",
    "欢迎赞赏",
    "点赞，在看",
    "点赞、在看",
    "点赞、在看、",
    "在看与转发",
    "点赞与转发",
    "点赞转发",
    "点赞、转发",
    "点赞，点赞",
)


def _nearby_text(node: etree._Element) -> str:
    """The wording that introduces an image.

    The wording ("读者赞赏，请长按识别") sits in the paragraph right before
    the image; the image itself is sometimes wrapped in a bare <span> that has
    no siblings, so the search walks up a couple of levels to find it.
    """
    parts: list[str] = []
    block = node.getparent()
    if block is not None:
        parts.append(block.text_content()[:400])
    current = block
    for _ in range(3):
        if current is None:
            break
        previous = current.getprevious()
        if previous is not None:
            parts.append(previous.text_content()[:300])
            break
        current = current.getparent()
    return re.sub(r"\s+", " ", " ".join(parts))


def strip_donation_images(root: etree._Element) -> int:
    """Remove the reward/donation QR codes that trail a WeChat article.

    The wording in front of the code ("读者赞赏，请长按识别") is what
    identifies it, so a photo inside the article is never touched.
    """
    images = list(root.xpath(".//img"))
    if not images:
        return 0
    removed = 0
    for image in images:
        if not any(marker in _nearby_text(image) for marker in _DONATION_MARKERS):
            continue
        block = image.getparent()
        if block is not None and not block.text_content().strip().replace(
            image.text_content(), ""
        ).strip():
            # The block holds nothing but the image; drop the whole block.
            parent = block.getparent()
            if parent is not None:
                parent.remove(block)
                removed += 1
                continue
        parent = image.getparent()
        if parent is not None:
            parent.remove(image)
            removed += 1
    return removed


def sanitize(root: etree._Element) -> etree._Element:
    """Remove scripts, event handlers and presentational leftovers."""
    for node in root.xpath(
        "//script | //style | //noscript | //iframe | //object | //embed | //form | //svg"
    ):
        parent = node.getparent()
        if parent is not None:
            parent.remove(node)

    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        for attribute in list(node.attrib):
            name = attribute.lower()
            if (
                name.startswith("on")
                or name.startswith("data_")  # UEditor leftovers
                or name in {
                    "style",
                    "srcset",
                    "loading",
                    "decoding",
                    "target",
                    "toolmsg",
                    "clicktype",
                    "data-backw",
                    "data-backh",
                }
            ):
                del node.attrib[attribute]
        if node.tag.lower() == "a":
            node.set("href", node.get("href") or "")
        if node.tag.lower() == "img":
            node.set("alt", node.get("alt") or "")

    # Restore Cloudflare-obfuscated email addresses to plain text. Only one
    # of the links carries the encoded payload, so the decoded address is
    # applied to every Cloudflare link in the document.
    cf_links = root.xpath(f'.//a[contains(@href, "{_CF_EMAIL_PATH}")]')
    if cf_links:
        email = ""
        for anchor in cf_links:
            href = anchor.get("href") or ""
            fragment = href.split("#", 1)[1] if "#" in href else ""
            candidate = _decode_cf_email(anchor.get("data-cfemail") or fragment)
            if candidate and "@" in candidate:
                email = candidate
                break
        if email:
            for anchor in cf_links:
                parent = anchor.getparent()
                if parent is None:
                    continue
                previous = anchor.getprevious()
                if previous is not None and (previous.text or "").strip() == email:
                    # The same address was already restored right next to it.
                    parent.remove(anchor)
                    continue
                span = etree.Element("span")
                span.text = email
                parent.replace(anchor, span)

    # Turn links back into WeChat into plain text.
    for anchor in root.xpath(".//a[@href]"):
        href = (anchor.get("href") or "").strip()
        if not _WECHAT_LINK_RE.match(href):
            continue
        anchor.tag = "span"
        del anchor.attrib["href"]

    strip_donation_images(root)

    # Collapse runs of empty paragraphs.
    for paragraph in list(root.xpath(".//p")):
        if not paragraph.text_content().strip() and not paragraph.xpath(".//img"):
            parent = paragraph.getparent()
            if parent is not None:
                parent.remove(paragraph)
    return root


_IMAGE_SRC_RE = re.compile(r'src="(images/[^"]+)"')


def serialize(root: etree._Element) -> str:
    """Serialize a fragment's children back to an HTML string."""
    return _inner_html(root)


def _inner_html(node: etree._Element) -> str:
    parts = []
    for child in node:
        parts.append(lxml_html.tostring(child, method="xml", encoding="unicode"))
    if node.text and node.text.strip():
        parts.insert(0, node.text.strip())
    return "\n".join(p for p in parts if p.strip())


def _heading_title(node: etree._Element) -> str:
    return re.sub(r"\s+", " ", node.text_content()).strip()


def split_chapters(root: etree._Element) -> list[Chapter]:
    """Split the article body on top-level headings."""
    chapters: list[Chapter] = []
    current_title = ""
    current_nodes: list[etree._Element] = []

    def _flush() -> None:
        body = "\n".join(_inner_html(n) for n in current_nodes)
        if body.strip():
            chapters.append(Chapter(title=current_title, body=body))

    for child in list(root):
        tag = child.tag.lower() if isinstance(child.tag, str) else ""
        if tag in {"h1", "h2", "h3"}:
            _flush()
            current_title = _heading_title(child) or current_title
            current_nodes = [child]
        else:
            current_nodes.append(child)
    _flush()

    if not chapters:
        body = _inner_html(root)
        if body.strip():
            chapters.append(Chapter(title="正文", body=body))
    return _attach_untitled(chapters)


def _attach_untitled(chapters: list[Chapter]) -> list[Chapter]:
    """Fold chapters that carry no heading into their neighbours.

    Content before the first heading belongs to the first titled chapter;
    an untitled chapter in the middle belongs to the chapter before it.
    """
    result: list[Chapter] = []
    for chapter in chapters:
        if chapter.title.strip():
            result.append(chapter)
        elif result:
            result[-1].body += "\n" + chapter.body
        else:
            result.append(chapter)

    if len(result) >= 2 and not result[0].title.strip():
        leading, following = result[0], result[1]
        following.body = leading.body + "\n" + following.body
        result.pop(0)
    return result


def merge_short_chapters(chapters: list[Chapter]) -> list[Chapter]:
    """Fold nearly-empty chapters into their predecessor."""
    merged: list[Chapter] = []
    for chapter in chapters:
        text = re.sub(r"<[^>]+>", "", chapter.body).strip()
        if len(text) < MIN_CHAPTER_CHARS and merged:
            merged[-1].body += "\n" + chapter.body
            continue
        merged.append(chapter)
    return merged or chapters



_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")


def shift_headings(root: etree._Element, steps: int = 2) -> etree._Element:
    """Push headings down so a chapter can live under a book/part structure.

    Headings that would fall past h6 become bold paragraphs instead.
    """
    if steps <= 0:
        return root
    for node in root.xpath(".//h1 | .//h2 | .//h3 | .//h4 | .//h5 | .//h6"):
        index = _HEADING_TAGS.index(node.tag.lower())
        target = index + steps
        if target >= len(_HEADING_TAGS):
            paragraph = etree.Element("p")
            strong = etree.SubElement(paragraph, "strong")
            strong.text = node.text_content().strip()
            parent = node.getparent()
            if parent is not None:
                parent.replace(node, paragraph)
            continue
        node.tag = _HEADING_TAGS[target]
    return root


def _escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def build_xhtml(
    title: str,
    body: str,
    *,
    lang: str = "zh-CN",
    css_href: str = "../style.css",
    heading: str | None = None,
) -> str:
    """Wrap chapter markup in a well-formed XHTML 1.1 document."""
    # Images live next to the Markdown file, one directory above the chapter.
    body = _IMAGE_SRC_RE.sub(r'src="../\1"', body)
    if heading:
        body = f"<h1 class='chapter-title'>{_escape(heading)}</h1>\n{body}"
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}">
<head>
<meta charset="utf-8"/>
<title>{_escape(title)}</title>
<link rel="stylesheet" type="text/css" href="{css_href}"/>
</head>
<body>
{body}
</body>
</html>
"""


def build_title_page(
    title: str,
    *,
    author: str = "",
    source_url: str = "",
    date: str = "",
    lang: str = "zh-CN",
    css_href: str = "../style.css",
) -> str:
    """A cover page carrying the title and provenance of the article."""
    lines = [f"<h1 class='book-title'>{_escape(title)}</h1>"]
    if author:
        lines.append(f"<p class='book-author'>{_escape(author)}</p>")
    if date:
        lines.append(f"<p class='book-meta'>{_escape(date)}</p>")
    if source_url:
        lines.append(
            f"<p class='book-meta'>原文链接：<a href=\"{_escape(source_url)}\">{_escape(source_url)}</a></p>"
        )
    return build_xhtml(title, "\n".join(lines), lang=lang, css_href=css_href)


DEFAULT_CSS = """@charset "utf-8";
body {
    margin: 0;
    padding: 1.2em 1.1em 3em;
    font-family: "Songti SC", "Noto Serif CJK SC", "Source Han Serif SC", serif;
    font-size: 1em;
    line-height: 1.85;
    color: #1a1a1a;
    text-align: justify;
    word-wrap: break-word;
}
h1.chapter-title {
    font-size: 1.3em;
    margin: 0 0 1.2em;
    padding-bottom: 0.5em;
    border-bottom: 1px solid #e4e4e4;
    text-indent: 0;
}
h1, h2, h3, h4 {
    font-family: "Heiti SC", "Noto Sans CJK SC", sans-serif;
    line-height: 1.45;
    margin: 1.6em 0 0.7em;
    text-align: left;
}
h1 { font-size: 1.35em; }
h2 { font-size: 1.2em; }
h3 { font-size: 1.08em; }
p { margin: 0 0 1.05em; text-indent: 2em; }
p.book-title, p.book-author, p.book-meta { text-indent: 0; }
.book-title { font-size: 1.6em; margin-bottom: 0.8em; }
.book-author { color: #444; margin-bottom: 0.3em; }
.book-meta { color: #666; font-size: 0.85em; word-break: break-all; }
img { max-width: 100%; height: auto; display: block; margin: 1em auto; }
blockquote {
    margin: 1.2em 0;
    padding: 0.2em 1em;
    border-left: 3px solid #d8d8d8;
    color: #555;
}
blockquote p { text-indent: 0; }
ul, ol { margin: 0 0 1.1em; padding-left: 1.8em; }
li { margin-bottom: 0.4em; }
pre {
    background: #f6f6f6;
    padding: 0.8em 1em;
    overflow-x: auto;
    font-size: 0.85em;
    line-height: 1.5;
}
code, pre { font-family: "SF Mono", Menlo, monospace; }
table { border-collapse: collapse; width: 100%; margin-bottom: 1.2em; font-size: 0.9em; }
th, td { border: 1px solid #dcdcdc; padding: 0.4em 0.6em; text-align: left; }
hr { border: none; border-top: 1px solid #e4e4e4; margin: 2em 0; }
a { color: #2a6fb5; text-decoration: none; }
"""
