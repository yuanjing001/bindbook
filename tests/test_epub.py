from __future__ import annotations

import zipfile
from xml.etree import ElementTree

from reader_helper.epub import EpubBuilder
from reader_helper.layout import build_xhtml, build_title_page


def _builder() -> EpubBuilder:
    builder = EpubBuilder(title="测试书", author="作者", language="zh-CN", css="body{}")
    builder.add_chapter("标题页", build_title_page("测试书", author="作者"))
    builder.add_chapter("第一章", build_xhtml("第一章", "<p>正文</p>"))
    return builder


def test_epub_structure_and_mimetype_first(tmp_path):
    path = tmp_path / "book.epub"
    _builder().save(path)

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert names[0] == "mimetype"
        assert archive.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert archive.read("mimetype") == b"application/epub+zip"
        assert "META-INF/container.xml" in names
        assert "OEBPS/content.opf" in names
        assert "OEBPS/toc.ncx" in names
        assert "OEBPS/text/ch001.xhtml" in names
        assert "OEBPS/text/ch002.xhtml" in names


def test_epub_xml_parts_are_well_formed(tmp_path):
    path = tmp_path / "book.epub"
    _builder().save(path)
    with zipfile.ZipFile(path) as archive:
        for name in ("META-INF/container.xml", "OEBPS/content.opf", "OEBPS/toc.ncx", "OEBPS/nav.xhtml"):
            ElementTree.fromstring(archive.read(name))
        for name in archive.namelist():
            if name.startswith("OEBPS/text/"):
                ElementTree.fromstring(archive.read(name))


def test_opf_manifest_lists_every_chapter(tmp_path):
    path = tmp_path / "book.epub"
    _builder().save(path)
    with zipfile.ZipFile(path) as archive:
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
    assert 'href="text/ch001.xhtml"' in opf
    assert 'href="text/ch002.xhtml"' in opf
    assert 'idref="ch002"' in opf


def test_cover_is_declared_only_once(tmp_path):
    cover = tmp_path / "cover.jpg"
    cover.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 32)
    builder = _builder()
    builder.cover = ("cover.jpg", "image/jpeg", cover)
    path = tmp_path / "book.epub"
    builder.save(path)

    with zipfile.ZipFile(path) as archive:
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        assert opf.count('href="images/cover.jpg"') == 1
        assert "cover-image" in opf
