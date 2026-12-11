from __future__ import annotations

from reader_helper.store import BookEntry, Store, normalize_url, safe_stem


def test_normalize_url_strips_tracking_params():
    a = normalize_url("http://www.Example.com/path/?utm_source=x&id=7&spm=abc#frag")
    b = normalize_url("https://example.com/path?id=7")
    assert a == b == "https://example.com/path?id=7"


def test_normalize_url_keeps_meaningful_params():
    assert "id=7" in normalize_url("https://example.com/a?id=7")


def test_safe_stem_removes_illegal_chars_and_keeps_chinese():
    stem = safe_stem('书名/带:非法*字符')
    assert "/" not in stem and ":" not in stem and "*" not in stem
    assert "书名" in stem


def test_safe_stem_falls_back_when_empty():
    assert safe_stem("///") == "untitled"


def test_store_manifest_roundtrip(tmp_path):
    store = Store(tmp_path).load()
    store.add(
        BookEntry(
            id="abc",
            url="https://example.com/a",
            normalized_url="https://example.com/a",
            title="标题",
            epub="标题.epub",
        )
    )
    store.save()

    reloaded = Store(tmp_path).load()
    assert len(reloaded.entries) == 1
    assert reloaded.entries[0].title == "标题"
    assert reloaded.find("https://example.com/a") is not None
    assert reloaded.find("https://example.com/other") is None


def test_store_unique_stem_avoids_collisions(tmp_path):
    (tmp_path / "书名.epub").write_text("x")
    store = Store(tmp_path)
    assert store.unique_stem("书名") == "书名-2"


def test_entry_id_is_stable_and_url_derived():
    from reader_helper.store import entry_id

    url = normalize_url("https://example.com/a?utm_source=x")
    assert entry_id(url) == entry_id("https://example.com/a")
    assert entry_id(url) != entry_id("https://example.com/b")
