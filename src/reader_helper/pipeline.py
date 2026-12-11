"""The import pipeline: URL -> fetched page -> article -> files on disk."""

from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import assets, layout, md
from .article import Article, extract_article
from .config import Settings
from .epub import EpubBuilder
from .net import FetchError, fetch
from .render import RenderUnavailable, Renderer, get_renderer
from .store import BookEntry, Store, entry_id, normalize_url, safe_stem


class ArticleImportError(RuntimeError):
    """Raised when an article cannot be turned into a book."""


@dataclass
class ImportResult:
    url: str
    title: str = ""
    markdown_path: Path | None = None
    txt_path: Path | None = None
    epub_path: Path | None = None
    image_count: int = 0
    word_count: int = 0
    skipped: bool = False
    reason: str = ""
    formats: list[str] = field(default_factory=list)


ProgressFn = Callable[[str], None]


def _noop(_message: str) -> None:
    return None


def _count_words(text: str) -> int:
    chinese = len(re.findall(r"[一-鿿]", text))
    latin = len(re.findall(r"[A-Za-z0-9]+", text))
    return chinese + latin


def _article_meta(article: Article) -> dict[str, str]:
    return {
        "author": article.author,
        "date": article.date,
        "source": article.sitename,
        "url": article.url,
    }


def _render_article(
    url: str,
    settings: Settings,
    notify: ProgressFn,
    http_error: Exception | None,
):
    """Load the page in a real browser and extract the article from it."""
    if not settings.render_fallback:
        if http_error is not None:
            raise ArticleImportError(str(http_error)) from http_error
        raise ArticleImportError("could not extract an article body from the page")

    if not Renderer.is_installed():
        message = "浏览器渲染不可用（未安装 playwright）"
        if http_error is not None:
            message = f"{http_error}；{message}"
        raise ArticleImportError(
            message + "。执行 ./.venv/bin/python -m pip install playwright "
            "&& ./.venv/bin/python -m playwright install chromium"
        )

    notify("rendering in browser")
    try:
        renderer = get_renderer(
            headless=settings.render_headless,
            timeout=settings.render_timeout,
            user_agent=settings.user_agent,
        )
        rendered = renderer.render(url)
    except RenderUnavailable as exc:
        raise ArticleImportError(str(exc)) from exc
    except Exception as exc:
        message = f"browser rendering failed: {exc}"
        if http_error is not None:
            message = f"{http_error}; {message}"
        raise ArticleImportError(message) from exc

    article = extract_article(rendered.html, rendered.url or url)
    if not article.html.strip():
        message = "browser rendered the page but no article body was found"
        if http_error is not None:
            message = f"{http_error}; {message}"
        raise ArticleImportError(message)
    return article


def import_article(
    url: str,
    settings: Settings,
    *,
    force: bool = False,
    dry_run: bool = False,
    title_override: str | None = None,
    progress: ProgressFn | None = None,
) -> ImportResult:
    """Fetch, extract and store one article as Markdown, plain text and EPUB."""
    notify = progress or _noop
    store = Store(settings.output_dir).load()
    normalized = normalize_url(url)
    formats = list(dict.fromkeys(settings.formats)) or ["md"]

    existing = store.find(normalized)
    if existing and not force:
        return ImportResult(
            url=url,
            title=existing.title,
            markdown_path=store.output_dir / existing.markdown if existing.markdown else None,
            txt_path=store.output_dir / existing.txt if existing.txt else None,
            epub_path=store.output_dir / existing.epub if existing.epub else None,
            skipped=True,
            reason="already imported",
            formats=formats,
        )

    notify(f"fetching {url}")
    html = ""
    final_url = url
    http_error: Exception | None = None
    if not settings.force_render:
        try:
            response = fetch(
                url, timeout=settings.request_timeout, user_agent=settings.user_agent
            )
            html, final_url = response.text, response.final_url
        except FetchError as exc:
            http_error = exc

    article = extract_article(html, final_url) if html else None
    if article is None or not article.html.strip():
        article = _render_article(url, settings, notify, http_error)

    if title_override:
        article.title = title_override
    if not article.html.strip():
        raise ArticleImportError("could not extract an article body from the page")

    root = layout.parse_fragment(article.html)
    layout.sanitize(root)

    with tempfile.TemporaryDirectory(prefix="reader-helper-") as staging:
        downloaded: dict[str, assets.ImageAsset] = {}
        if settings.keep_images:
            notify("downloading images")
            try:
                downloaded = assets.download_images(
                    root,
                    final_url,
                    Path(staging),
                    timeout=settings.image_timeout,
                    max_bytes=settings.max_image_bytes,
                    max_width=settings.max_image_width,
                )
            except OSError as exc:
                notify(f"image download skipped: {exc}")
        else:
            for img in root.xpath(".//img"):
                parent = img.getparent()
                if parent is not None:
                    parent.remove(img)

        chapters = layout.merge_short_chapters(layout.split_chapters(root))
        if not chapters:
            raise ArticleImportError("article body is empty after cleanup")

        word_count = _count_words(article.text)

        if dry_run:
            return ImportResult(
                url=url,
                title=article.title,
                image_count=len(downloaded),
                word_count=word_count,
                reason="dry run",
                formats=formats,
            )

        notify("writing files")
        try:
            store.output_dir.mkdir(parents=True, exist_ok=True)
        except PermissionError as exc:
            raise ArticleImportError(
                f"permission denied writing to {store.output_dir}: {exc}. "
                "Grant your terminal 'Files and Folders -> iCloud Drive' access, "
                "or pass --out with a different directory."
            ) from exc

        # Images are kept out of the output directory until the documents are
        # ready, so an interrupted run cannot leave orphaned files behind.
        if downloaded:
            images_dir = store.output_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)
            moved: dict[str, assets.ImageAsset] = {}
            for url_key, asset in downloaded.items():
                target = images_dir / asset.filename
                try:
                    target.write_bytes(asset.path.read_bytes())
                except OSError as exc:
                    notify(f"could not store image {asset.filename}: {exc}")
                    continue
                moved[url_key] = assets.ImageAsset(
                    target.name, asset.media_type, target
                )
            downloaded = moved

        stem = safe_stem(article.title)
        if existing and existing.markdown and (store.output_dir / existing.markdown).exists():
            # Regenerating: reuse the previous file name so no orphan is left.
            stem = Path(existing.markdown).stem
        else:
            stem = store.unique_stem(stem)

        # --- Markdown -------------------------------------------------
        body_md = md.html_to_markdown(layout.serialize(root))
        if not body_md.lstrip().startswith("#"):
            body_md = f"# {article.title}\n\n" + body_md
        markdown_text = md.build_markdown_document(
            article.title,
            body_md,
            **{
                key: value
                for key, value in _article_meta(article).items()
                if key != "url"
            },
        )
        markdown_text += f"\n---\n\n原文链接：{article.url}\n"

        # --- Plain text (what WeChat Reading imports) -------------------
        body_for_text = re.sub(r"^#\s+.*\n+", "", body_md, count=1)
        text_document = md.build_text_document(
            article.title,
            md.markdown_to_text(body_for_text),
            **_article_meta(article),
        )

        written: dict[str, Path] = {}
        if "md" in formats:
            path = store.output_dir / f"{stem}.md"
            path.write_text(markdown_text, encoding="utf-8")
            written["md"] = path
        if "txt" in formats:
            path = store.output_dir / f"{stem}.txt"
            path.write_text(text_document, encoding="utf-8")
            written["txt"] = path

        # --- EPUB (optional) -------------------------------------------
        cover_name = ""
        if "epub" in formats:
            builder = EpubBuilder(
                title=article.title,
                author=article.author,
                language=article.language,
                publisher=article.sitename,
                description=f"原文链接：{article.url}",
                css=layout.DEFAULT_CSS,
            )
            builder.add_chapter(
                article.title or "标题页",
                layout.build_title_page(
                    article.title,
                    author=article.author,
                    source_url=article.url,
                    date=article.date,
                    lang=article.language,
                ),
            )
            if article.cover_url:
                cover = assets.download_cover(
                    article.cover_url,
                    Path(staging),
                    timeout=settings.image_timeout,
                    max_width=settings.max_image_width,
                )
                if cover is not None:
                    target = store.output_dir / "images" / cover.filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(cover.path.read_bytes())
                    builder.cover = (target.name, cover.media_type, target)
                    cover_name = target.name
            for asset in downloaded.values():
                builder.add_image(asset.path, asset.media_type, asset.filename)
            for chapter in chapters:
                builder.add_chapter(
                    chapter.title or article.title,
                    layout.build_xhtml(
                        chapter.title or article.title, chapter.body, lang=article.language
                    ),
                )
            epub_path = store.output_dir / f"{stem}.epub"
            try:
                builder.save(epub_path)
            except PermissionError as exc:
                raise ArticleImportError(f"permission denied writing {epub_path}: {exc}") from exc
            written["epub"] = epub_path

    store.add(
        BookEntry(
            id=entry_id(normalized),
            url=url,
            normalized_url=normalized,
            title=article.title,
            author=article.author,
            sitename=article.sitename,
            date=article.date,
            epub=written["epub"].name if "epub" in written else "",
            markdown=written["md"].name if "md" in written else "",
            txt=written["txt"].name if "txt" in written else "",
            cover=cover_name,
            word_count=word_count,
            image_count=len(downloaded),
        )
    )
    store.save()

    return ImportResult(
        url=url,
        title=article.title,
        markdown_path=written.get("md"),
        txt_path=written.get("txt"),
        epub_path=written.get("epub"),
        image_count=len(downloaded),
        word_count=word_count,
        formats=list(written),
    )
