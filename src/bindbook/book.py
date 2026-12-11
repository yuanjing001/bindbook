"""Assemble many articles into a single Markdown document and a single EPUB."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import assets, layout, md
from .collection import OutlineEntry
from .epub import EpubBuilder
from .wechat import FetchedArticle


BOOK_AUTHOR = "翻译"


@dataclass
class BookChapter:
    """One article, cleaned and ready to be placed in a book."""

    group: str
    title: str
    html: str
    text: str
    url: str = ""


@dataclass
class Book:
    """A whole collection of articles."""

    title: str
    source_url: str = ""
    chapters: list[BookChapter] = field(default_factory=list)

    @property
    def groups(self) -> list[str]:
        seen: list[str] = []
        for chapter in self.chapters:
            if chapter.group and chapter.group not in seen:
                seen.append(chapter.group)
        return seen


def make_chapter(entry: OutlineEntry, article: FetchedArticle) -> BookChapter:
    """Clean one article body and prepare it for the book."""
    root = layout.parse_fragment(article.html)
    layout.sanitize(root)
    body = layout.serialize(root)
    return BookChapter(
        group=entry.group,
        title=article.title or entry.title,
        html=body,
        text=article.text,
        url=entry.url,
    )


def _group_label(group: str) -> str:
    return f"第 {group} 期" if group and group.isdigit() else group


def build_markdown(
    book: Book,
    *,
    counts_note: str = "",
    article_count: int = 0,
    period_count: int = 0,
) -> str:
    """Render the whole collection as one Markdown document."""
    parts: list[str] = []
    parts.append(f"# {book.title}\n")
    if counts_note:
        parts.append(f"> {counts_note}\n")

    parts.append("## 目录\n")
    current = None
    for chapter in book.chapters:
        if chapter.group != current:
            current = chapter.group
            if current:
                parts.append(f"- **{_group_label(current)}**\n")
        parts.append(f"  - {chapter.title}\n")
    parts.append("\n---\n")

    current = None
    for chapter in book.chapters:
        if chapter.group != current:
            current = chapter.group
            parts.append(f"\n## {_group_label(current)}\n")
        parts.append(f"\n### {chapter.title}\n")
        root = layout.parse_fragment(chapter.html)
        layout.shift_headings(root, steps=2)
        parts.append(md.html_to_markdown(layout.serialize(root)).strip() + "\n")

    header = md.build_markdown_document(
        book.title,
        "",
        author=BOOK_AUTHOR,
        articles=str(article_count) if article_count else None,
        periods=str(period_count) if period_count else None,
    )
    body = "".join(parts).strip() + "\n"
    # The front matter block already ends with a separator; keep one document.
    return header.rstrip() + "\n\n" + body


def build_epub(
    book: Book,
    *,
    css: str = "",
    description: str = "",
    images_dir: Path | None = None,
) -> EpubBuilder:
    """Render the whole collection as an EPUB."""
    builder = EpubBuilder(
        title=book.title,
        author=BOOK_AUTHOR,
        language="zh-CN",
        publisher="",
        description=description or f"合集：{book.title}",
        css=css or layout.DEFAULT_CSS,
    )
    builder.add_chapter(book.title, layout.build_title_page(book.title))

    if images_dir is not None and images_dir.is_dir():
        for path in sorted(images_dir.iterdir()):
            if not path.is_file():
                continue
            media = assets.sniff_media_type(path.read_bytes()[:16]) or "jpeg"
            builder.add_image(path, media)

    for index, chapter in enumerate(book.chapters, start=1):
        display_title = f"第{index}篇文章：{chapter.title}"
        root = layout.parse_fragment(chapter.html)
        layout.shift_headings(root, steps=1)
        body = layout.serialize(root).strip()
        xhtml = layout.build_xhtml(
            display_title, body, heading=display_title
        )
        builder.add_chapter(display_title, xhtml, group=_group_label(chapter.group))
    return builder
