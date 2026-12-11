from __future__ import annotations

from reader_helper import layout


def test_split_chapters_on_headings():
    root = layout.parse_fragment(
        "<p>引言</p><h2>第一章</h2><p>内容一</p><h2>第二章</h2><p>内容二</p>"
    )
    chapters = layout.split_chapters(root)
    assert [c.title for c in chapters] == ["第一章", "第二章"]
    assert "引言" in chapters[0].body
    assert "内容一" in chapters[0].body
    assert "内容二" in chapters[1].body


def test_untitled_middle_chapter_merges_into_previous():
    root = layout.parse_fragment(
        "<h2>第一章</h2><p>内容一</p><p>无标题续段</p><h2>第二章</h2><p>内容二</p>"
    )
    chapters = layout.split_chapters(root)
    assert [c.title for c in chapters] == ["第一章", "第二章"]
    assert "无标题续段" in chapters[0].body


def test_sanitize_drops_scripts_and_event_handlers():
    root = layout.parse_fragment('<p onclick="x()">正文</p><script>bad()</script>')
    layout.sanitize(root)
    assert "bad" not in layout._inner_html(root)
    assert "onclick" not in layout._inner_html(root)


def test_merge_short_chapters_folds_tiny_sections():
    chapters = [
        layout.Chapter("主章节", "<p>" + "长" * 200 + "</p>"),
        layout.Chapter("小节", "<p>短</p>"),
    ]
    merged = layout.merge_short_chapters(chapters)
    assert len(merged) == 1
    assert "短" in merged[0].body


def test_build_xhtml_is_well_formed():
    from xml.etree import ElementTree

    xhtml = layout.build_xhtml("标题", "<p>正文 &amp; 内容</p>")
    ElementTree.fromstring(xhtml)


def test_sanitize_decodes_cloudflare_email():
    html = (
        '<p>联系 <a href="/cdn-cgi/l/email-protection#ccb5a5aaa9a2abe2beb9ada28caba1ada5a0e2afa3a1">邮件联系</a></p>'
        '<p><a href="/cdn-cgi/l/email-protection" class="__cf_email__" '
        'data-cfemail="7e0717181b1019500c0b1f103e19131f1712501d1113">[email&#160;protected]</a></p>'
    )
    root = layout.parse_fragment(html)
    layout.sanitize(root)
    rendered = layout.serialize(root)
    assert "yifeng.ruan@gmail.com" in rendered
    assert "email&#160;protected" not in rendered
    assert "cdn-cgi" not in rendered


def test_sanitize_applies_one_decoded_email_to_all_cloudflare_links():
    html = (
        '<p>联系 <a href="/cdn-cgi/l/email-protection#ccb5a5aaa9a2abe2beb9ada28caba1ada5a0e2afa3a1">邮件联系</a></p>'
        '<p><a href="/cdn-cgi/l/email-protection">[email&#160;protected]</a></p>'
    )
    root = layout.parse_fragment(html)
    layout.sanitize(root)
    rendered = layout.serialize(root)
    assert rendered.count("yifeng.ruan@gmail.com") == 2
    assert "protected" not in rendered


def test_sanitize_drops_duplicate_adjacent_email():
    html = (
        '<p>联系 <a href="/cdn-cgi/l/email-protection#ccb5a5aaa9a2abe2beb9ada28caba1ada5a0e2afa3a1">邮件联系</a>'
        '（<a href="/cdn-cgi/l/email-protection">[email&#160;protected]</a>）</p>'
    )
    root = layout.parse_fragment(html)
    layout.sanitize(root)
    rendered = layout.serialize(root)
    assert rendered.count("yifeng.ruan@gmail.com") == 1
    assert "protected" not in rendered


def test_sanitize_downgrades_wechat_links_to_plain_text():
    root = layout.parse_fragment(
        '<p>延伸阅读：<a href="https://mp.weixin.qq.com/s?__biz=B&amp;mid=1">另一篇</a>'
        '，以及 <a href="https://example.com/x">外部链接</a></p>'
    )
    layout.sanitize(root)
    rendered = layout.serialize(root)
    assert "mp.weixin.qq.com" not in rendered
    assert "另一篇" in rendered
    assert "https://example.com/x" in rendered


def test_strip_donation_images_removes_reward_code():
    html = (
        "<p>译者注：感谢译者。</p>"
        "<p>读者赞赏，请长按识别</p>"
        "<p><img src='https://mmbiz.qpic.cn/x.jpg'></p>"
        "<p>正文结尾</p>"
    )
    root = layout.parse_fragment(html)
    removed = layout.strip_donation_images(root)
    assert removed == 1
    assert "mmbiz.qpic.cn" not in layout.serialize(root)


def test_strip_donation_images_keeps_article_photos():
    html = (
        "<p>我与妻子和六个孩子住在戴维斯市。</p>"
        "<p><img src='https://mmbiz.qpic.cn/photo.jpg'></p>"
    )
    root = layout.parse_fragment(html)
    assert layout.strip_donation_images(root) == 0
    assert "photo.jpg" in layout.serialize(root)


def test_strip_donation_images_handles_wrapped_span():
    html = (
        "<div><p>“点赞，在看与转发是更好的支持！”</p>"
        "<p><span><img src='https://mmbiz.qpic.cn/code.jpg'></span></p></div>"
    )
    root = layout.parse_fragment(html)
    assert layout.strip_donation_images(root) == 1
    assert "code.jpg" not in layout.serialize(root)
