"""Read WeChat public-account articles through a browser session.

WeChat answers plain HTTP clients with a verification page. The page's own
JavaScript settles the challenge, and the session is trusted afterwards, so a
single long-lived browser session can walk through a whole index page.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from lxml import html as lxml_html

CONTENT_XPATHS = (
    "//*[@id='js_content']",
    "//*[contains(@class,'rich_media_content')]",
    "//*[@id='page-content']",
    "//*[@id='img-content']",
)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
)

_BLOCKED_MARKERS = ("secitptpage/verify", "环境异常", "wappoc_appmsgcaptcha")


@dataclass
class FetchedArticle:
    """A single article pulled out of a WeChat page."""

    title: str
    html: str
    text: str
    url: str


class WechatSession:
    """A reusable browser session that can read many articles in a row."""

    def __init__(
        self,
        *,
        headless: bool = True,
        timeout: float = 45_000,
        delay: float = 1.2,
        user_agent: str = DEFAULT_USER_AGENT,
        channel: str | None = "chrome",
    ):
        self.headless = headless
        self.timeout = timeout
        self.delay = delay
        self.user_agent = user_agent
        self.channel = channel
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    # -- lifecycle ------------------------------------------------------

    def start(self) -> "WechatSession":
        if self._page is not None:
            return self
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        launch: dict = {"headless": self.headless, "args": ["--disable-blink-features=AutomationControlled"]}
        if self.channel:
            launch["channel"] = self.channel
        self._browser = self._playwright.chromium.launch(**launch)
        self._context = self._browser.new_context(
            user_agent=self.user_agent,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )
        self._page = self._context.new_page()
        return self

    def close(self) -> None:
        for closer in (self._context, self._browser):
            try:
                if closer is not None:
                    closer.close()
            except Exception:
                pass
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
        self._page = self._context = self._browser = self._playwright = None

    def __enter__(self) -> "WechatSession":
        return self.start()

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- fetching -------------------------------------------------------

    def fetch(self, url: str, *, attempts: int = 4) -> FetchedArticle | None:
        """Load an article, retrying while WeChat is still challenging us."""
        if self._page is None:
            self.start()
        page = self._page
        for _attempt in range(attempts):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            except Exception:
                continue
            # The first visit of a session lands on a verification page that
            # redirects back once its JavaScript has run, so give it a moment
            # and look again before giving up on the article.
            for pause in (2200, 3500, 5000):
                page.wait_for_timeout(pause)
                html = _page_html(page)
                if not html:
                    continue
                article = _parse_article(html, page.url)
                if article is not None:
                    if self.delay:
                        time.sleep(self.delay)
                    return article
        return None



def _page_html(page) -> str:
    """Read the current DOM, tolerating a page that is still navigating."""
    for _ in range(4):
        try:
            page.wait_for_load_state("domcontentloaded", timeout=15_000)
            return page.content()
        except Exception:
            try:
                page.wait_for_timeout(800)
            except Exception:
                break
    try:
        return page.content()
    except Exception:
        return ""


def _is_blocked(page_html: str) -> bool:
    return any(marker in page_html for marker in _BLOCKED_MARKERS)


def _parse_article(page_html: str, url: str) -> FetchedArticle | None:
    """Pull the article body out of a WeChat page."""
    if _is_blocked(page_html):
        return None
    try:
        tree = lxml_html.fromstring(page_html)
    except Exception:
        return None

    content = None
    for xpath in CONTENT_XPATHS:
        found = tree.xpath(xpath)
        if found and found[0].text_content().strip():
            content = found[0]
            break
    if content is None:
        return None

    title = ""
    for node in tree.xpath("//meta[@property='og:title']"):
        title = (node.get("content") or "").strip()
        if title:
            break
    if not title:
        for node in tree.xpath("//*[@id='activity-name'] | //h1"):
            title = re.sub(r"\s+", " ", node.text_content()).strip()
            if title:
                break

    body = "".join(
        lxml_html.tostring(child, method="xml", encoding="unicode") for child in content
    )
    text = re.sub(r"\n{3,}", "\n\n", content.text_content()).strip()
    return FetchedArticle(title=title, html=body, text=text, url=url)
