"""Parse an index page that links to many articles into a table of contents."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlsplit

from lxml import html as lxml_html

# Index pages label each entry with a group number, e.g. "20 放下遗憾".
_ENTRY_RE = re.compile(r"^(\d{1,3})\s+(\S.*)$")
_ARTICLE_HOSTS = ("mp.weixin.qq.com",)


@dataclass
class OutlineEntry:
    """One article listed on an index page."""

    group: str
    title: str
    url: str
    sn: str = ""

    @property
    def key(self) -> str:
        return self.sn or self.url


@dataclass
class Outline:
    """A parsed index page."""

    title: str
    entries: list[OutlineEntry] = field(default_factory=list)

    @property
    def groups(self) -> list[str]:
        seen: list[str] = []
        for entry in self.entries:
            if entry.group and entry.group not in seen:
                seen.append(entry.group)
        return seen


def _extract_sn(url: str) -> str:
    query = parse_qsl(urlsplit(url).query)
    for key, value in query:
        if key == "sn":
            return value
    return ""


def _page_title(page_html: str) -> str:
    try:
        tree = lxml_html.fromstring(page_html)
    except Exception:
        return ""
    for node in tree.xpath("//meta[@property='og:title'] | //meta[@name='twitter:title']"):
        value = (node.get("content") or "").strip()
        if value:
            return value
    for node in tree.xpath("//h1 | //title"):
        value = re.sub(r"\s+", " ", node.text_content()).strip()
        if value:
            return value
    return ""


def parse_outline(page_html: str, *, base_url: str = "") -> Outline:
    """Extract the article list from an index page.

    Entries are recognised by a leading group number in their link text, which
    is how WeChat index articles label the items of each batch.
    """
    try:
        tree = lxml_html.fromstring(page_html)
    except Exception:
        return Outline(title="")

    entries: list[OutlineEntry] = []
    seen: set[str] = set()
    for anchor in tree.xpath("//a[@href]"):
        href = (anchor.get("href") or "").strip()
        if not href.startswith("http"):
            continue
        host = urlsplit(href).netloc.lower()
        if host not in _ARTICLE_HOSTS:
            continue
        text = re.sub(r"\s+", " ", anchor.text_content()).strip()
        match = _ENTRY_RE.match(text)
        if not match:
            continue
        group, title = match.group(1), match.group(2).strip()
        url = href.split("#")[0]
        sn = _extract_sn(url)
        key = sn or url
        if key in seen:
            continue
        seen.add(key)
        entries.append(OutlineEntry(group=group, title=title, url=url, sn=sn))

    entries.sort(key=lambda item: (int(item.group) if item.group.isdigit() else 0, item.title))
    return Outline(title=_page_title(page_html), entries=entries)
