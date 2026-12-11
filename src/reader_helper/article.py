"""Turn a raw HTML page into a structured article (title, author, body HTML)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import trafilatura
from lxml import etree, html as lxml_html

_TITLE_TAG_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


@dataclass
class Article:
    """A normalized article ready to be laid out as an EPUB."""

    url: str
    title: str
    author: str = ""
    date: str = ""
    sitename: str = ""
    html: str = ""
    text: str = ""
    cover_url: str = ""
    language: str = "zh-CN"


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


_TITLE_SEPARATORS = (" - ", " | ", " – ", " — ", " -", " |", "－", "_")


def _strip_site_suffix(title: str, sitename: str, hostname: str) -> str:
    """Turn "文章标题 - 阮一峰的网络日志" into "文章标题"."""
    if not title:
        return ""
    for separator in _TITLE_SEPARATORS:
        for suffix in (sitename, hostname):
            if suffix and title.endswith(separator + suffix):
                return title[: -len(separator + suffix)].strip()
    return title.strip()


def _pick_title(
    candidates: list[str], sitename: str, hostname: str
) -> str:
    """Choose the most informative title among the available candidates."""
    fallback = ""
    for candidate in candidates:
        candidate = (candidate or "").strip()
        if not candidate:
            continue
        if not fallback:
            fallback = candidate
        cleaned = _strip_site_suffix(candidate, sitename, hostname)
        if cleaned and cleaned != sitename:
            return cleaned
    return fallback


def _page_metadata(page_html: str, url: str) -> dict[str, str]:
    """Read OpenGraph / meta tags that trafilatura does not surface."""
    meta: dict[str, str] = {}
    try:
        tree = lxml_html.fromstring(page_html)
    except (etree.ParserError, ValueError):
        return meta

    def _content(node: Any) -> str:
        return _clean_text(node.get("content") or node.get("value") or "")

    for node in tree.xpath("//meta[@property] | //meta[@name]"):
        key = (node.get("property") or node.get("name") or "").strip().lower()
        if not key or key in meta:
            continue
        value = _content(node)
        if value:
            meta[key] = value

    for node in tree.xpath("//link[@rel='canonical'] | //link[@rel='Canonical']"):
        href = (node.get("href") or "").strip()
        if href:
            meta.setdefault("canonical", urljoin(url, href))
            break

    og_image = meta.get("og:image") or meta.get("twitter:image") or meta.get("twitter:image:src")
    if og_image:
        meta["cover_url"] = urljoin(url, og_image)
    return meta


def _fallback_extract(page_html: str, url: str) -> tuple[str, str]:
    """Density-based extraction used when trafilatura finds no article body."""
    try:
        tree = lxml_html.fromstring(page_html)
    except (etree.ParserError, ValueError):
        return "", ""

    for tag in tree.xpath("//script | //style | //noscript | //iframe"):
        tag.getparent().remove(tag)

    candidates = tree.xpath("//article | //main | //*[contains(@class,'content')]"
                            " | //*[contains(@class,'article')] | //*[contains(@class,'post')]")
    best = None
    best_score = 0.0
    for node in candidates:
        text = node.text_content()
        paragraphs = len(node.xpath(".//p"))
        score = len(text.strip()) + paragraphs * 120
        if score > best_score:
            best, best_score = node, score

    if best is None:
        best = tree.xpath("//body")
        best = best[0] if best else tree

    parts = []
    for node in best.xpath(".//p | .//h1 | .//h2 | .//h3 | .//h4 | .//li | .//blockquote"):
        text = _clean_text(node.text_content())
        if text:
            tag = node.tag.lower()
            if tag.startswith("h"):
                level = int(tag[1]) if tag[1:].isdigit() else 2
                parts.append(f"<h{level}>{text}</h{level}>")
            elif tag == "li":
                parts.append(f"<ul><li>{text}</li></ul>")
            elif tag == "blockquote":
                parts.append(f"<blockquote><p>{text}</p></blockquote>")
            else:
                parts.append(f"<p>{text}</p>")

    body = "\n".join(parts)
    text = _clean_text(best.text_content())
    return body, text


def extract_article(page_html: str, url: str) -> Article:
    """Extract the main article body plus metadata from a fetched page."""
    page_meta = _page_metadata(page_html, url)

    body_html = ""
    text = ""
    metadata: dict[str, str] = {}

    try:
        raw = trafilatura.extract(
            page_html,
            url=url,
            output_format="html",
            include_images=True,
            include_links=True,
            include_tables=True,
            include_formatting=True,
            favor_precision=True,
            with_metadata=False,
        )
        if raw:
            body_html = raw
        plain = trafilatura.extract(
            page_html,
            url=url,
            output_format="txt",
            include_images=False,
            include_links=False,
            include_tables=True,
            include_formatting=False,
            favor_precision=True,
        )
        if plain:
            text = plain
    except Exception:  # trafilatura is best-effort; fall back below
        body_html = ""

    if not body_html:
        body_html, fallback_text = _fallback_extract(page_html, url)
        text = text or fallback_text

    try:
        document = trafilatura.bare_extraction(page_html, url=url)
        metadata = {
            "title": _clean_text(document.title),
            "author": _clean_text(document.author),
            "date": _clean_text(document.date),
            "sitename": _clean_text(document.sitename),
        }
    except Exception:
        metadata = {}

    title_tag = ""
    match = _TITLE_TAG_RE.search(page_html)
    if match:
        title_tag = _clean_text(match.group(1))

    author = metadata.get("author") or page_meta.get("author") or page_meta.get("og:article:author") or ""
    sitename = metadata.get("sitename") or page_meta.get("og:site_name") or ""
    hostname = urlparse(url).netloc.lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]

    # og:title carries the canonical article title, so it wins over the
    # <title> tag, which sites often pad with the site name and description.
    title = _pick_title(
        [
            page_meta.get("og:title", ""),
            metadata.get("title", ""),
            page_meta.get("twitter:title", ""),
            title_tag,
        ],
        sitename,
        hostname,
    )
    if not title:
        title = "未命名文章"
    date = metadata.get("date") or page_meta.get("article:published_time") or page_meta.get("og:published_time") or ""
    language = (page_meta.get("og:locale") or page_meta.get("language") or "zh-CN").split("-")[0]
    if language not in {"zh", "en", "ja", "ko", "fr", "de", "es", "ru", "pt", "it"}:
        language = "zh"

    return Article(
        url=url,
        title=title,
        author=author,
        date=date,
        sitename=sitename,
        html=body_html,
        text=text,
        cover_url=page_meta.get("cover_url", ""),
        language=language,
    )
