from __future__ import annotations

from reader_helper.collection import parse_outline

PAGE = """<html><head><title>译文汇总</title>
<meta property="og:title" content="译文汇总"></head>
<body>
<p><a href="https://mp.weixin.qq.com/s?__biz=B&amp;mid=1&amp;idx=1&amp;sn=aaa">02 第二篇</a></p>
<p><a href="https://mp.weixin.qq.com/s?__biz=B&amp;mid=2&amp;idx=1&amp;sn=bbb">01 第一篇</a></p>
<p><a href="https://mp.weixin.qq.com/s?__biz=B&amp;mid=3&amp;idx=1&amp;sn=ccc">01 第一篇</a></p>
<p><a href="https://mp.weixin.qq.com/s?__biz=B&amp;mid=2&amp;idx=1&amp;sn=bbb">01 第一篇</a></p>
<p><a href="https://example.com/other">03 别的站</a></p>
<p>42. 这是一条有序列表，不该被当成目录条目</p>
<p><a href="https://mp.weixin.qq.com/s?__biz=B&amp;mid=9&amp;idx=1&amp;sn=ddd">没有编号的链接</a></p>
</body></html>"""


def test_parse_outline_extracts_grouped_entries():
    outline = parse_outline(PAGE)
    assert outline.title == "译文汇总"
    assert [(e.group, e.title) for e in outline.entries] == [
        ("01", "第一篇"),
        ("01", "第一篇"),
        ("02", "第二篇"),
    ]


def test_parse_outline_deduplicates_by_sn():
    outline = parse_outline(PAGE)
    assert len(outline.entries) == 3


def test_parse_outline_ignores_other_hosts_and_plain_links():
    outline = parse_outline(PAGE)
    assert all("example.com" not in e.url for e in outline.entries)
    assert all(e.title != "没有编号的链接" for e in outline.entries)


def test_parse_outline_ignores_ordered_list_items():
    outline = parse_outline(PAGE)
    assert all("个顶尖" not in e.title and e.title != "这" for e in outline.entries)
    assert len(outline.entries) == 3


def test_outline_groups_are_ordered():
    outline = parse_outline(PAGE)
    assert outline.groups == ["01", "02"]
