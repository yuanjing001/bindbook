from __future__ import annotations

from reader_helper.article import extract_article

HTML = """<html><head>
<title>深入理解事件循环 - 阮一峰的网络日志</title>
<meta property="og:site_name" content="阮一峰的网络日志">
</head><body><article>
<h1>深入理解事件循环</h1>
<p>""" + ("正文内容足够长以通过阈值检查。" * 30) + """</p>
</article></body></html>"""


def test_title_drops_site_suffix():
    article = extract_article(HTML, "https://www.ruanyifeng.com/blog/2024/01/x.html")
    assert article.title == "深入理解事件循环"
    assert article.sitename == "阮一峰的网络日志"


def test_title_falls_back_to_title_tag():
    html = "<html><head><title>只有标题</title></head><body><p>x</p></body></html>"
    article = extract_article(html, "https://example.com/a")
    assert article.title == "只有标题"


def test_missing_body_raises_nothing_but_returns_empty():
    html = "<html><head><title>空页</title></head><body></body></html>"
    article = extract_article(html, "https://example.com/a")
    assert article.title == "空页"
