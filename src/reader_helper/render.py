"""Render pages with a real browser for sites that only work with JavaScript."""

from __future__ import annotations

import atexit
import importlib.util
from dataclasses import dataclass

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
)

# Images are fetched separately by the assets module, so blocking them here
# keeps rendering fast without losing content.
BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}


# Overlays such as login modals and cookie banners otherwise win the text
# density contest during extraction, so they are removed before capture.
_STRIP_OVERLAYS_JS = """
() => {
  const patterns = /(^|[-_ ])(modal|masks?|overlay|popup|dialog|lightbox|login-?box|login-?mask|backdrop)([-_ ]|$)/i;
  const killed = new Set();
  const selectors = [
    '[role="dialog"]', '[role="alertdialog"]', '[aria-modal="true"]',
    'dialog', 'body > .modal', 'body > .mask', 'body > .overlay'
  ];
  for (const selector of selectors) {
    document.querySelectorAll(selector).forEach(node => killed.add(node));
  }
  document.querySelectorAll('div,section,aside,span').forEach(node => {
    const className = typeof node.className === 'string' ? node.className : '';
    if (className && patterns.test(className)) killed.add(node);
  });
  for (const node of killed) node.remove();
  document.querySelectorAll('script,style,noscript,link[rel="preload"]').forEach(node => node.remove());
}
"""


LAUNCH_ARGS = (
    "--disable-blink-features=AutomationControlled",
    "--disable-features=IsolateOrigins,site-per-process",
)


class RenderUnavailable(RuntimeError):
    """Raised when no browser is available for rendering."""


@dataclass
class RenderResult:
    url: str
    html: str
    status: int | None


class Renderer:
    """A reusable headless browser.

    The browser process is started lazily and kept alive so that importing
    several articles in a row does not pay the startup cost each time.
    """

    def __init__(
        self,
        *,
        headless: bool = True,
        timeout: float = 30.0,
        user_agent: str = DEFAULT_USER_AGENT,
        channel: str | None = "chrome",
        block_resources: bool = True,
    ):
        self.headless = headless
        self.timeout = timeout
        self.user_agent = user_agent
        self.channel = channel
        self.block_resources = block_resources
        self._playwright = None
        self._browser = None

    @staticmethod
    def is_installed() -> bool:
        """True when the Playwright package is importable."""
        return importlib.util.find_spec("playwright.sync_api") is not None

    # -- lifecycle ------------------------------------------------------

    def start(self) -> "Renderer":
        if self._browser is not None:
            return self
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RenderUnavailable(
                "未安装 playwright，无法使用浏览器渲染。执行："
                "./.venv/bin/python -m pip install playwright"
            ) from exc

        self._playwright = sync_playwright().start()
        self._browser = self._launch()
        return self

    def _launch(self):
        attempts: list[tuple[str | None, str]] = []
        if self.channel:
            attempts.append((self.channel, "系统浏览器"))
        attempts.append((None, "内置 Chromium"))

        errors: list[str] = []
        for channel, label in attempts:
            kwargs = {"headless": self.headless, "args": list(LAUNCH_ARGS)}
            if channel:
                kwargs["channel"] = channel
            try:
                return self._playwright.chromium.launch(**kwargs)
            except Exception as exc:
                errors.append(f"{label}({channel or 'bundled'}): {str(exc).splitlines()[0][:120]}")
        raise RenderUnavailable("无法启动浏览器 -> " + " | ".join(errors))

    def close(self) -> None:
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    def __enter__(self) -> "Renderer":
        return self.start()

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- rendering ------------------------------------------------------

    def render(self, url: str) -> RenderResult:
        """Load a URL in the browser and return the resulting HTML."""
        if self._browser is None:
            self.start()

        context = self._browser.new_context(
            user_agent=self.user_agent,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            extra_http_headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
        )
        if self.block_resources:
            def _route(route):
                if route.request.resource_type in BLOCKED_RESOURCE_TYPES:
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", _route)

        page = context.new_page()
        try:
            response = page.goto(
                url, wait_until="domcontentloaded", timeout=int(self.timeout * 1000)
            )
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            page.wait_for_timeout(600)
            try:
                page.evaluate(_STRIP_OVERLAYS_JS)
            except Exception:
                pass
            html = page.content()
            final_url = page.url
            status = response.status if response is not None else None
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                context.close()
            except Exception:
                pass
        return RenderResult(url=final_url, html=html, status=status)


_renderer: Renderer | None = None


def get_renderer(**kwargs) -> Renderer:
    """Return the process-wide renderer, creating it on first use."""
    global _renderer
    if _renderer is None:
        _renderer = Renderer(**kwargs)
        atexit.register(close_renderer)
    return _renderer


def close_renderer() -> None:
    """Shut the process-wide renderer down."""
    global _renderer
    if _renderer is not None:
        _renderer.close()
        _renderer = None
