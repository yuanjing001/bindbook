"""Runtime configuration: output location, network limits and defaults."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ICLOUD_DRIVE_ROOT = (
    Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
)
DEFAULT_OUTPUT_DIRNAME = "微信读书"

CONFIG_DIR = Path(
    os.environ.get("READER_HELPER_HOME", Path.home() / ".config" / "reader-helper")
)
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}


def _env_flag(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    value = raw.strip().lower()
    if value in _TRUTHY:
        return True
    if value in _FALSY:
        return False
    return None


@dataclass
class Settings:
    """Everything the pipeline needs that a user may reasonably want to change."""

    output_dir: Path
    keep_images: bool = True
    formats: list[str] = field(default_factory=lambda: ["md", "txt"])
    max_image_bytes: int = 10 * 1024 * 1024
    max_image_width: int = 1400
    request_timeout: float = 20.0
    render_fallback: bool = True
    force_render: bool = False
    render_timeout: float = 30.0
    render_headless: bool = True
    image_timeout: float = 15.0
    user_agent: str = DEFAULT_USER_AGENT

    @classmethod
    def load(cls, config_path: Path | None = None) -> "Settings":
        path = config_path or CONFIG_PATH
        raw: dict[str, Any] = {}
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                loaded = {}
            if isinstance(loaded, dict):
                raw = loaded

        output_dir = raw.get("output_dir")
        if isinstance(output_dir, str) and output_dir.strip():
            base = Path(output_dir).expanduser()
        else:
            env_out = os.environ.get("READER_HELPER_OUT")
            if env_out and env_out.strip():
                base = Path(env_out).expanduser()
            else:
                base = ICLOUD_DRIVE_ROOT / DEFAULT_OUTPUT_DIRNAME

        formats = raw.get("formats")
        if not isinstance(formats, list) or not formats:
            formats = ["md", "txt"]
        formats = [str(item).lower() for item in formats if str(item).lower() in {"md", "txt", "epub"}]
        if not formats:
            formats = ["md", "txt"]

        keep_images = raw.get("keep_images")
        if not isinstance(keep_images, bool):
            keep_images = True
        env_flag = _env_flag("READER_HELPER_NO_IMAGES")
        if env_flag is not None:
            keep_images = not env_flag

        user_agent = raw.get("user_agent")
        if not isinstance(user_agent, str) or not user_agent.strip():
            user_agent = DEFAULT_USER_AGENT

        return cls(
            output_dir=base,
            keep_images=keep_images,
            formats=formats,
            max_image_bytes=int(raw.get("max_image_bytes", 10 * 1024 * 1024)),
            max_image_width=int(raw.get("max_image_width", 1400)),
            request_timeout=float(raw.get("request_timeout", 20.0)),
            render_fallback=bool(raw.get("render_fallback", True)),
            force_render=bool(raw.get("force_render", False)),
            render_timeout=float(raw.get("render_timeout", 30.0)),
            render_headless=bool(raw.get("render_headless", True)),
            image_timeout=float(raw.get("image_timeout", 15.0)),
            user_agent=user_agent,
        )
