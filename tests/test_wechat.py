from __future__ import annotations

from reader_helper.wechat import _is_blocked, _parse_article

PAGE = """<html><head><meta property="og:title" content="文章标题"></head>
<body><div id="js_content"><p>第一段</p><h2>小标题</h2><p>第二段</p></div></body></html>"""


def test_parse_article_extracts_title_and_body():
    article = _parse_article(PAGE, "https://mp.weixin.qq.com/s?sn=a")
    assert article is not None
    assert article.title == "文章标题"
    assert "第一段" in article.text
    assert "小标题" in article.text
    assert "第一段" in article.html


def test_parse_article_returns_none_for_blocked_page():
    assert _parse_article("<html>secitptpage/verify</html>", "u") is None


def test_is_blocked_detects_markers():
    assert _is_blocked("环境异常")
    assert _is_blocked("wappoc_appmsgcaptcha")
    assert not _is_blocked("<p>正常内容</p>")


def test_parse_article_returns_none_without_body():
    assert _parse_article("<html><body><p>无正文容器</p></body></html>", "u") is None
