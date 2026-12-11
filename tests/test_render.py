from __future__ import annotations

from reader_helper.render import Renderer, RenderResult, RenderUnavailable

from .conftest import RENDERED_HTML


class FakeRenderer:
    def __init__(self, html: str = RENDERED_HTML, status: int = 200):
        self.html = html
        self.status = status
        self.calls: list[str] = []

    def render(self, url: str) -> RenderResult:
        self.calls.append(url)
        return RenderResult(url=url, html=self.html, status=self.status)


def test_is_installed_returns_bool():
    assert isinstance(Renderer.is_installed(), bool)


def test_renderer_is_not_started_until_needed():
    renderer = Renderer()
    assert renderer._browser is None
    renderer.close()  # safe to call before start


def test_strip_overlays_script_removes_modals():
    from reader_helper.render import _STRIP_OVERLAYS_JS

    assert "role=\"dialog\"" in _STRIP_OVERLAYS_JS or "role=\\\"dialog\\\"" in _STRIP_OVERLAYS_JS
    assert "modal" in _STRIP_OVERLAYS_JS
    assert "script,style,noscript" in _STRIP_OVERLAYS_JS


def test_render_unavailable_is_exception():
    assert issubclass(RenderUnavailable, RuntimeError)
