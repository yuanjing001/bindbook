"""HTTP fetching with browser-like headers and reliable charset detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping

import requests

from .config import DEFAULT_USER_AGENT

FALLBACK_USER_AGENTS = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
)

_META_CHARSET_RE = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?\s*([a-zA-Z0-9_\-]+)""", re.IGNORECASE
)


class FetchError(RuntimeError):
    """Raised when a URL cannot be retrieved as usable HTML."""


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content: bytes
    text: str
    content_type: str
    encoding: str


def _charset_from_meta(content: bytes) -> str | None:
    match = _META_CHARSET_RE.search(content[:4096])
    if not match:
        return None
    charset = match.group(1).decode("ascii", "ignore").lower()
    return charset if charset else None


def _normalize_charset(name: str | None) -> str | None:
    if not name:
        return None
    name = name.strip().strip("\"'").lower()
    if name in {"gb2312", "gbk", "gb18030"}:
        return "gb18030"
    if name in {"utf8", "utf-8"}:
        return "utf-8"
    return name


def decode_content(
    content: bytes, content_type: str, apparent_encoding: str | None = None
) -> tuple[str, str]:
    """Decode HTML bytes, preferring the charset declared by the document itself."""
    declared: str | None = None
    if "charset=" in content_type.lower():
        declared = _normalize_charset(
            content_type.lower().split("charset=", 1)[1].split(";")[0].strip()
        )
    meta = _normalize_charset(_charset_from_meta(content))

    for candidate in (meta, declared):
        if not candidate:
            continue
        try:
            return content.decode(candidate), candidate
        except (LookupError, UnicodeDecodeError):
            continue

    try:
        return content.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    if apparent_encoding:
        try:
            return content.decode(apparent_encoding, errors="replace"), apparent_encoding
        except LookupError:
            pass
    return content.decode("utf-8", errors="replace"), "utf-8"


def fetch(
    url: str,
    *,
    timeout: float = 20.0,
    user_agent: str = DEFAULT_USER_AGENT,
    headers: Mapping[str, str] | None = None,
    session: requests.Session | None = None,
) -> FetchResult:
    """Download a page, retrying once with alternate headers when blocked."""
    if not url.lower().startswith(("http://", "https://")):
        raise FetchError(f"unsupported URL scheme: {url}")

    http = session or requests.Session()
    base_headers = {
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Cache-Control": "no-cache",
    }
    if headers:
        base_headers.update(headers)

    attempts = [(user_agent, base_headers)]
    for fallback in FALLBACK_USER_AGENTS:
        alt = dict(base_headers)
        alt["User-Agent"] = fallback
        attempts.append((fallback, alt))

    last_error: Exception | None = None
    for agent, attempt_headers in attempts:
        try:
            response = http.get(
                url, headers=attempt_headers, timeout=timeout, allow_redirects=True
            )
        except requests.RequestException as exc:
            last_error = exc
            continue

        if response.status_code in (403, 406, 429):
            last_error = FetchError(f"HTTP {response.status_code} for {url}")
            continue
        if response.status_code >= 400:
            raise FetchError(f"HTTP {response.status_code} for {url}")

        content = response.content
        content_type = response.headers.get("Content-Type", "")
        text, encoding = decode_content(
            content, content_type, getattr(response, "apparent_encoding", None)
        )
        return FetchResult(
            url=url,
            final_url=response.url,
            status_code=response.status_code,
            content=content,
            text=text,
            content_type=content_type,
            encoding=encoding,
        )

    raise FetchError(f"could not fetch {url}: {last_error}")
