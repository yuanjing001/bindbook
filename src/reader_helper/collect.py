"""Fetch every article of an index page and assemble them into one book."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import re

from . import assets, layout
from .book import Book, BookChapter, build_epub, build_markdown, make_chapter
from .collection import Outline, OutlineEntry, parse_outline
from .config import Settings
from .net import fetch
from .wechat import WechatSession

ProgressFn = Callable[[str], None]


def _noop(_message: str) -> None:
    return None


@dataclass
class CollectResult:
    """Everything the caller needs after a collection run."""

    book: Book
    markdown_path: Path | None = None
    epub_path: Path | None = None
    fetched: int = 0
    cached: int = 0
    failed: list[str] = None  # type: ignore[assignment]
    image_count: int = 0

    def __post_init__(self) -> None:
        if self.failed is None:
            self.failed = []


class ArticleCache:
    """On-disk cache of fetched articles, so a long run can be resumed."""

    def __init__(self, directory: Path):
        self.directory = directory

    def _path(self, entry: OutlineEntry) -> Path:
        key = entry.key or hashlib.sha1(entry.url.encode("utf-8")).hexdigest()
        return self.directory / f"{key}.json"

    def load(self, entry: OutlineEntry) -> BookChapter | None:
        path = self._path(entry)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, dict) or "html" not in raw:
            return None
        return BookChapter(
            group=raw.get("group", entry.group),
            title=raw.get("title") or entry.title,
            html=raw["html"],
            text=raw.get("text", ""),
            url=raw.get("url", entry.url),
        )

    def store(self, entry: OutlineEntry, chapter: BookChapter) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "group": chapter.group,
            "title": chapter.title,
            "url": chapter.url,
            "text": chapter.text,
            "html": chapter.html,
        }
        self._path(entry).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )


def fetch_outline(url: str, settings: Settings, *, notify: ProgressFn = _noop) -> Outline:
    """Download an index page and parse the article list out of it."""
    notify(f"fetching index page {url}")
    try:
        response = fetch(
            url, timeout=settings.request_timeout, user_agent=settings.user_agent
        )
    except Exception as exc:
        raise RuntimeError(f"could not fetch the index page: {exc}") from exc
    outline = parse_outline(response.text, base_url=response.final_url)
    if not outline.entries:
        raise RuntimeError(
            "no article links found on the index page; the page may not be a "
            "WeChat index article"
        )
    return outline


def collect_articles(
    outline: Outline,
    settings: Settings,
    *,
    cache_dir: Path,
    progress: ProgressFn = _noop,
    limit: int | None = None,
) -> tuple[list[BookChapter], int, int, list[str]]:
    """Fetch (or reuse) every article of the outline."""
    cache = ArticleCache(cache_dir)
    entries = outline.entries[:limit] if limit else outline.entries
    chapters: list[BookChapter] = []
    failed: list[str] = []
    fetched = cached = 0

    session = WechatSession(
        headless=settings.render_headless, delay=1.0
    )
    session_started = False
    try:
        for index, entry in enumerate(entries, start=1):
            chapter = cache.load(entry)
            if chapter is not None:
                cached += 1
                chapters.append(chapter)
                if index % 20 == 0 or index == len(entries):
                    progress(f"  {index}/{len(entries)} (缓存 {cached}，新抓 {fetched})")
                continue

            if not session_started:
                progress("  启动浏览器会话…")
                session.start()
                session_started = True

            article = session.fetch(entry.url)
            if article is None:
                failed.append(entry.title or entry.url)
                progress(f"  {index}/{len(entries)} ✗ {entry.title[:30]}")
                continue

            chapter = make_chapter(entry, article)
            cache.store(entry, chapter)
            chapters.append(chapter)
            fetched += 1
            if index % 10 == 0 or index == len(entries):
                progress(
                    f"  {index}/{len(entries)} (缓存 {cached}，新抓 {fetched}，失败 {len(failed)})"
                )
    finally:
        session.close()

    return chapters, fetched, cached, failed


def download_chapter_images(
    chapters: list[BookChapter], images_dir: Path, settings: Settings
) -> tuple[int, set[str]]:
    """Fetch the images of every chapter into a shared folder.

    Returns the number of image references and the set of files that are
    actually used, so stale ones can be pruned afterwards.
    """
    total = 0
    used: set[str] = set()
    images_dir.mkdir(parents=True, exist_ok=True)
    for chapter in chapters:
        if not chapter.html:
            continue
        root = layout.parse_fragment(chapter.html)
        layout.sanitize(root)
        try:
            downloaded = assets.download_images(
                root,
                chapter.url,
                images_dir,
                timeout=settings.image_timeout,
                max_bytes=settings.max_image_bytes,
                max_width=settings.max_image_width,
            )
        except OSError:
            continue
        total += len(downloaded)
        used.update(asset.filename for asset in downloaded.values())
        chapter.html = layout.serialize(root)
    return total, used


_CACHED_IMAGE_NAME = re.compile(r"^(?:[0-9a-f]{12}|cover-[0-9a-f]{12})\.[a-z0-9]+$")


def prune_images(images_dir: Path, keep: set[str]) -> int:
    """Drop cached images that the book no longer references."""
    if not images_dir.is_dir():
        return 0
    removed = 0
    for path in images_dir.iterdir():
        if not path.is_file() or path.name in keep:
            continue
        if not _CACHED_IMAGE_NAME.match(path.name):
            continue
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def write_book(
    book: Book,
    output_dir: Path,
    *,
    formats: list[str],
    stem: str,
    settings: Settings,
    progress: ProgressFn = _noop,
    images_dir: Path | None = None,
) -> tuple[Path | None, Path | None]:
    """Write the collection out as Markdown and/or EPUB."""
    output_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = None
    epub_path = None

    note = f"共 {len(book.chapters)} 篇"
    if book.groups:
        note += f" · {len(book.groups)} 期"

    if "md" in formats:
        progress("writing Markdown")
        markdown_path = output_dir / f"{stem}.md"
        markdown_path.write_text(
            build_markdown(
                book,
                counts_note=note,
                article_count=len(book.chapters),
                period_count=len(book.groups),
            ),
            encoding="utf-8",
        )
    if "epub" in formats:
        progress("writing EPUB")
        builder = build_epub(
            book,
            css=layout.DEFAULT_CSS,
            description=note,
            images_dir=images_dir,
        )
        epub_path = output_dir / f"{stem}.epub"
        builder.save(epub_path)
    return markdown_path, epub_path
