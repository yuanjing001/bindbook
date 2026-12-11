"""Bookkeeping for imported articles: filenames, duplicates and the manifest."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse

MANIFEST_NAME = "manifest.json"

_ILLEGAL_FILENAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_TRACKING_PARAMS = {
    "from",
    "spm",
    "fbclid",
    "gclid",
    "ref",
    "ref_src",
    "referrer",
    "referer",
    "share_source",
    "share_medium",
    "share_token",
    "source",
    "scene",
    "srcid",
    "exportkey",
    "pass_ticket",
    "wx_header",
    "mpshare",
    "clicktime",
    "enterid",
    "ascene",
    "devicetype",
    "version",
    "nettype",
    "session_us",
    "sessionid",
    "appuid",
    "chksm",
    "key",
    "uin",
}


def normalize_url(url: str) -> str:
    """Normalize a URL so the same article under different tracking params matches."""
    parsed = urlparse(url.strip())
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parsed.path.rstrip("/") or "/"
    kept = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=False)
        if key.lower() not in _TRACKING_PARAMS and not key.lower().startswith("utm_")
    ]
    query = urlencode(sorted(kept))
    return f"https://{netloc}{path}" + (f"?{query}" if query else "")


def safe_stem(title: str, max_length: int = 80) -> str:
    """Build a filesystem-safe file stem that keeps Chinese characters intact."""
    stem = _ILLEGAL_FILENAME.sub("", title or "")
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    if not stem:
        stem = "untitled"
    if len(stem) > max_length:
        stem = stem[:max_length].rstrip(" .")
    return stem


@dataclass
class BookEntry:
    """One imported article."""

    id: str
    url: str
    normalized_url: str
    title: str
    author: str = ""
    sitename: str = ""
    date: str = ""
    epub: str = ""
    markdown: str = ""
    txt: str = ""
    cover: str = ""
    imported_at: str = ""
    word_count: int = 0
    image_count: int = 0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "BookEntry":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in raw.items() if k in known})


def entry_id(normalized_url: str) -> str:
    """A stable identifier for an article, derived from its normalized URL."""
    return hashlib.sha1(normalized_url.encode("utf-8")).hexdigest()[:12]


class Store:
    """A folder of imported books plus a JSON manifest describing them."""

    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)
        self.entries: list[BookEntry] = []

    @property
    def manifest_path(self) -> Path:
        return self.output_dir / MANIFEST_NAME

    def load(self) -> "Store":
        if self.manifest_path.is_file():
            try:
                raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = {}
            books = raw.get("books") if isinstance(raw, dict) else None
            if isinstance(books, list):
                self.entries = [
                    BookEntry.from_dict(item)
                    for item in books
                    if isinstance(item, dict)
                ]
        return self

    def save(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "books": [asdict(entry) for entry in self.entries],
        }
        self.manifest_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def find(self, normalized_url: str) -> BookEntry | None:
        for entry in self.entries:
            if entry.normalized_url == normalized_url:
                return entry
        return None

    def unique_stem(self, stem: str) -> str:
        """Return a stem that does not collide with an existing file."""
        if not self.output_dir.is_dir():
            return stem
        existing = {p.stem for p in self.output_dir.glob("*.epub")}
        existing |= {p.stem for p in self.output_dir.glob("*.md")}
        existing |= {p.stem for p in self.output_dir.glob("*.txt")}
        if stem not in existing:
            return stem
        for index in range(2, 1000):
            candidate = f"{stem}-{index}"
            if candidate not in existing:
                return candidate
        return f"{stem}-{entry_id(stem)[:6]}"

    def add(self, entry: BookEntry) -> BookEntry:
        existing = self.find(entry.normalized_url)
        if existing:
            self.entries[self.entries.index(existing)] = entry
        else:
            self.entries.append(entry)
        entry.imported_at = entry.imported_at or datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )
        return entry
