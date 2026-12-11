from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

SAMPLE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>测试文章 - 示例站</title>
<meta property="og:title" content="测试文章">
<meta name="author" content="张三">
<meta property="og:site_name" content="示例站">
<meta property="og:image" content="https://example.com/cover.png">
<meta property="article:published_time" content="2026-01-02">
</head>
<body>
<article>
  <h1>测试文章</h1>
  <p>这是第一段正文，用来验证正文提取是否正常工作，内容需要足够长以通过章节合并阈值。</p>
  <h2>第一节</h2>
  <p>第一节的正文内容，同样需要有一定的长度，这样合并短章节的逻辑才不会把它折叠掉。</p>
  <p><img src="/img/a.png" alt="图一"></p>
  <h2>第二节</h2>
  <p>第二节的正文内容，这一段也足够长，用来确保最终的 EPUB 至少包含多个章节文件。</p>
</article>
<script>window.tracker = 1;</script>
</body>
</html>
"""


RENDERED_HTML = """<html><head><title>渲染出来的标题</title>
<meta property="og:title" content="渲染出来的标题"></head>
<body><article><h1>渲染出来的标题</h1>
<p>""" + ("这是浏览器渲染之后才出现的正文内容。" * 40) + """</p>
</article></body></html>"""


@pytest.fixture
def sample_html() -> str:
    return SAMPLE_HTML


@pytest.fixture
def rendered_html() -> str:
    return RENDERED_HTML
