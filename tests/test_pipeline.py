from __future__ import annotations

import zipfile

import pytest

import reader_helper.pipeline as pipeline
from reader_helper.config import Settings
from reader_helper.net import FetchResult

from .conftest import RENDERED_HTML, SAMPLE_HTML


def _boom():
    raise pipeline.FetchError("HTTP 403 for test")


def _fake_fetch(monkeypatch, html: str = SAMPLE_HTML):
    def _fetch(url, **kwargs):
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content=html.encode("utf-8"),
            text=html,
            content_type="text/html; charset=utf-8",
            encoding="utf-8",
        )

    monkeypatch.setattr(pipeline, "fetch", _fetch)


def test_import_article_writes_markdown_and_text_by_default(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    result = pipeline.import_article("https://example.com/a", settings)

    assert result.markdown_path and result.markdown_path.exists()
    assert result.txt_path and result.txt_path.exists()
    assert result.epub_path is None
    assert result.title == "测试文章"

    markdown = result.markdown_path.read_text(encoding="utf-8")
    assert markdown.startswith("---\n")
    assert 'title: "测试文章"' in markdown
    assert "第一节" in markdown

    plain = result.txt_path.read_text(encoding="utf-8")
    assert plain.startswith("测试文章")
    assert "---" not in plain


def test_import_article_can_write_epub(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False, formats=["epub"])
    result = pipeline.import_article("https://example.com/a", settings)

    assert result.epub_path and result.epub_path.exists()
    assert result.markdown_path is None
    with zipfile.ZipFile(result.epub_path) as archive:
        names = archive.namelist()
        assert names[0] == "mimetype"
        assert any(n.startswith("OEBPS/text/") for n in names)


def test_import_article_is_idempotent(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    pipeline.import_article("https://example.com/a", settings)
    second = pipeline.import_article("https://example.com/a", settings)
    assert second.skipped is True


def test_import_article_force_overwrites(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    pipeline.import_article("https://example.com/a", settings)
    forced = pipeline.import_article("https://example.com/a", settings, force=True)
    assert forced.skipped is False


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    result = pipeline.import_article("https://example.com/a", settings, dry_run=True)
    assert result.title == "测试文章"
    assert list(tmp_path.iterdir()) == []


def test_manifest_is_written(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    pipeline.import_article("https://example.com/a", settings)
    manifest = tmp_path / "manifest.json"
    assert manifest.exists()
    assert "测试文章" in manifest.read_text(encoding="utf-8")


def test_force_regenerates_in_place(tmp_path, monkeypatch):
    _fake_fetch(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    first = pipeline.import_article("https://example.com/a", settings)
    forced = pipeline.import_article("https://example.com/a", settings, force=True)
    assert forced.markdown_path == first.markdown_path
    assert sorted(p.name for p in tmp_path.glob("*.md")) == [first.markdown_path.name]


def _fake_render(monkeypatch, html: str = RENDERED_HTML):
    """Install a stub renderer that records the URLs it was asked to load."""
    from reader_helper.render import RenderResult

    calls: list[str] = []

    class _Renderer:
        def render(self, url: str) -> RenderResult:
            calls.append(url)
            return RenderResult(url=url, html=html, status=200)

    monkeypatch.setattr(pipeline, "get_renderer", lambda **_kwargs: _Renderer())
    return calls


def test_empty_body_triggers_browser_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "fetch", lambda url, **kwargs: _boom())
    calls = _fake_render(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False)
    result = pipeline.import_article("https://example.com/a", settings)
    assert calls == ["https://example.com/a"]
    assert result.title == "渲染出来的标题"
    assert result.markdown_path and result.markdown_path.exists()


def test_no_render_fallback_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "fetch", lambda url, **kwargs: _boom())
    settings = Settings(output_dir=tmp_path, keep_images=False, render_fallback=False)
    with pytest.raises(pipeline.ArticleImportError):
        pipeline.import_article("https://example.com/a", settings)


def test_force_render_skips_http(tmp_path, monkeypatch):
    def _fail(url, **kwargs):
        raise AssertionError("HTTP must not be used when force_render is set")

    monkeypatch.setattr(pipeline, "fetch", _fail)
    calls = _fake_render(monkeypatch)
    settings = Settings(output_dir=tmp_path, keep_images=False, force_render=True)
    pipeline.import_article("https://example.com/a", settings)
    assert calls == ["https://example.com/a"]
