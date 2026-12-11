from __future__ import annotations

from reader_helper.md import (
    build_markdown_document,
    build_text_document,
    html_to_markdown,
    markdown_to_text,
)

HTML = """
<h1>主标题</h1>
<p>引言段落。</p>
<h2>第一节</h2>
<p>正文带一个<a href="https://example.com/x">链接</a>。</p>
<ul><li>要点一</li><li>要点二</li></ul>
<blockquote><p>引用内容</p></blockquote>
<pre><code>print("hi")</code></pre>
<p><img src="images/abc.jpg" alt="配图"></p>
"""


def test_html_to_markdown_keeps_structure():
    markdown = html_to_markdown(HTML)
    assert "# 主标题" in markdown
    assert "## 第一节" in markdown
    assert "- 要点一" in markdown
    assert "> 引用内容" in markdown
    assert "![配图](images/abc.jpg)" in markdown
    assert "[链接](https://example.com/x)" in markdown


def test_markdown_document_has_front_matter():
    document = build_markdown_document(
        "标题", "正文", author="作者", date="2026-01-01", url="https://example.com"
    )
    assert document.startswith("---\n")
    assert 'title: "标题"' in document
    assert 'author: "作者"' in document
    assert 'url: "https://example.com"' in document
    assert document.rstrip().endswith("正文")


def test_front_matter_escapes_quotes():
    document = build_markdown_document('a "b" \\ c', "x")
    assert 'title: "a \\"b\\" \\\\ c"' in document


def test_markdown_to_text_strips_syntax():
    markdown = (
        "# 标题\n\n"
        "带[链接文字](https://example.com/very/long/url)的段落。\n\n"
        "![图](images/a.jpg)\n\n"
        "> 引用\n\n"
        "- 列表项\n\n"
        "**加粗**和*斜体*\n\n"
        "```\ncode\n```\n\n"
        "| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    )
    text = markdown_to_text(markdown)
    assert "#" not in text
    assert "链接文字" in text
    assert "https://example.com" not in text
    assert "![图]" not in text
    assert "![" not in text
    assert "引用" in text
    assert "· 列表项" in text
    assert "加粗" in text and "斜体" in text
    assert "code" in text
    assert "```" not in text
    assert "| A | B |" not in text
    assert "A  B" in text


def test_build_text_document_has_header():
    document = build_text_document("标题", "正文内容", author="作者", date="2026-01-01")
    assert document.startswith("标题\n作者 · 2026-01-01")
    assert "正文内容" in document


def test_markdown_to_text_handles_nested_links():
    text = markdown_to_text("联系 [[email protected]](https://example.com/cf)")
    assert "https://example.com/cf" not in text
    assert "[" not in text
