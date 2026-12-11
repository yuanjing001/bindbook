from __future__ import annotations

import zipfile
from xml.etree import ElementTree

from reader_helper.book import Book, BookChapter, build_epub, build_markdown, make_chapter
from reader_helper.collection import OutlineEntry
from reader_helper.wechat import FetchedArticle


def _chapters() -> list[BookChapter]:
    return [
        BookChapter(
            group="01",
            title="第一篇",
            html="<p>正文一</p><h2>小节</h2><p>内容</p>",
            text="正文一 小节 内容",
            url="https://mp.weixin.qq.com/s?sn=a",
        ),
        BookChapter(
            group="02",
            title="第二篇",
            html="<p>正文二</p>",
            text="正文二",
            url="https://mp.weixin.qq.com/s?sn=b",
        ),
    ]


def _book() -> Book:
    return Book(title="合集", source_url="https://mp.weixin.qq.com/s/index", chapters=_chapters())


def test_build_markdown_structure():
    text = build_markdown(_book(), counts_note="共 2 篇 · 2 期")
    assert text.startswith("---\n")
    assert "# 合集" in text
    assert "共 2 篇 · 2 期" in text
    assert "## 目录" in text
    assert "- **第 01 期**" in text
    assert "  - 第一篇" in text
    assert "## 第 01 期" in text
    assert "### 第一篇" in text


def test_build_markdown_uses_markdown_not_html():
    text = build_markdown(_book())
    assert "<p>正文一</p>" not in text
    assert "正文一" in text


def test_build_markdown_shifts_headings():
    text = build_markdown(_book())
    # The chapter title is an h3, so the body h2 must drop to h4.
    assert "#### 小节" in text


def test_build_epub_nests_chapters_under_groups(tmp_path):
    builder = build_epub(_book())
    path = tmp_path / "book.epub"
    builder.save(path)

    with zipfile.ZipFile(path) as archive:
        ncx = archive.read("OEBPS/toc.ncx").decode()
        for name in archive.namelist():
            if name.endswith((".xml", ".opf", ".ncx", ".xhtml")):
                ElementTree.fromstring(archive.read(name))

    assert "<navLabel><text>第 01 期</text></navLabel>" in ncx
    assert "<navLabel><text>第1篇文章：第一篇</text></navLabel>" in ncx
    assert "<navLabel><text>第2篇文章：第二篇</text></navLabel>" in ncx
    # A group navPoint must contain its chapter navPoints.
    assert ncx.count("<navPoint") == 5  # title page + 2 groups + 2 chapters


def test_make_chapter_sanitizes_body():
    entry = OutlineEntry(group="01", title="标题", url="https://mp.weixin.qq.com/s?sn=a")
    article = FetchedArticle(
        title="真实标题",
        html="<p>正文</p><script>bad()</script>",
        text="正文",
        url=entry.url,
    )
    chapter = make_chapter(entry, article)
    assert "bad()" not in chapter.html
    assert chapter.title == "真实标题"


def test_build_epub_numbers_chapters(tmp_path):
    builder = build_epub(_book())
    path = tmp_path / "book.epub"
    builder.save(path)

    with zipfile.ZipFile(path) as archive:
        ncx = archive.read("OEBPS/toc.ncx").decode()
        chapter = archive.read("OEBPS/text/ch002.xhtml").decode()

    assert "第1篇文章：第一篇" in ncx
    # The title also opens the chapter itself.
    assert "<h1 class='chapter-title'>第1篇文章：第一篇</h1>" in chapter
    assert "第1篇文章：第一篇" in chapter


def test_build_epub_embeds_images(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    (images / "pic.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 32)

    book = Book(
        title="合集",
        chapters=[
            BookChapter(
                group="01",
                title="第一篇",
                html='<p>看图</p><img src="images/pic.jpg" alt="图">',
                text="看图",
            )
        ],
    )
    builder = build_epub(book, images_dir=images)
    path = tmp_path / "book.epub"
    builder.save(path)

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert "OEBPS/images/pic.jpg" in names, "image must be embedded in the EPUB"
        opf = archive.read("OEBPS/content.opf").decode()
        assert 'href="images/pic.jpg"' in opf
        chapter = archive.read("OEBPS/text/ch002.xhtml").decode()
        assert 'src="../images/pic.jpg"' in chapter
