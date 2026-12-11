"""Clipboard watcher: import any article link the moment it is copied."""

from __future__ import annotations

import re
import subprocess
import time
from typing import Callable

from .config import Settings
from .pipeline import ImportResult, import_article

URL_PATTERN = re.compile(r"https?://[^\s<>\"'`，。；！？、（）【】《》]+")
_TRAILING = ".,;:!?)]}>\"'"


def read_clipboard() -> str:
    """Read the system clipboard text via pbpaste."""
    try:
        completed = subprocess.run(
            ["pbpaste"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout


def extract_urls(text: str) -> list[str]:
    """Pull every http(s) URL out of arbitrary clipboard text."""
    urls: list[str] = []
    seen: set[str] = set()
    for match in URL_PATTERN.finditer(text or ""):
        url = match.group(0).rstrip(_TRAILING)
        if not url or url in seen:
            continue
        seen.add(url)
        urls.append(url)
    return urls


def watch(
    settings: Settings,
    *,
    interval: float = 1.0,
    force: bool = False,
    on_result: Callable[[ImportResult], None] | None = None,
    on_error: Callable[[str, Exception], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> None:
    """Poll the clipboard and import new links until interrupted."""
    last_seen: str | None = None
    processed: set[str] = set()

    while True:
        if should_stop is not None and should_stop():
            return
        current = read_clipboard()
        if current and current != last_seen:
            last_seen = current
            for url in extract_urls(current):
                if url in processed:
                    continue
                processed.add(url)
                try:
                    result = import_article(url, settings, force=force)
                except Exception as exc:  # keep watching after a single failure
                    if on_error:
                        on_error(url, exc)
                    continue
                if on_result:
                    on_result(result)
        time.sleep(interval)
