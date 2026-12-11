"""Download inline images and rewrite them to local EPUB-relative paths."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urljoin

import requests
from lxml import etree

from .net import FetchError

_MAGIC = (
    (b"\xff\xd8\xff", "jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)
_EXTENSIONS = {
    "jpeg": "jpg",
    "png": "png",
    "gif": "gif",
    "webp": "webp",
    "svg": "svg",
    "bmp": "bmp",
}


class ImageAsset(NamedTuple):
    """An image that lives on disk and is about to be embedded in an EPUB."""

    filename: str
    media_type: str
    path: Path


def sniff_media_type(data: bytes) -> str | None:
    """Identify an image format from its magic bytes."""
    for prefix, media in _MAGIC:
        if data.startswith(prefix):
            return media
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    head = data[:256].lstrip()
    if head.startswith(b"<?xml") or head.startswith(b"<svg"):
        return "svg"
    if data.startswith(b"BM"):
        return "bmp"
    return None


def _extension_for(media_type: str) -> str:
    return _EXTENSIONS.get(media_type, "jpg")


def _pillow():
    """Return the Pillow Image module, or None when it is not installed."""
    try:
        from PIL import Image  # noqa: PLC0415
    except ImportError:
        return None
    return Image


def optimize_image(path: Path, max_width: int) -> ImageAsset:
    """Downscale and normalize an image for EPUB compatibility.

    Readers that rely on WebKit handle JPEG and PNG reliably, so images are
    converted to one of those and capped at ``max_width`` pixels wide. When
    Pillow is unavailable the original bytes are kept.
    """
    media = sniff_media_type(path.read_bytes()[:16]) or "jpeg"
    pillow = _pillow()
    if pillow is None or max_width <= 0:
        return ImageAsset(path.name, media, path)

    resampling = getattr(getattr(pillow, "Resampling", pillow), "LANCZOS", pillow.LANCZOS)
    try:
        with pillow.open(path) as image:
            has_alpha = image.mode in {"RGBA", "LA"} or (
                image.mode == "P" and "transparency" in image.info
            )
            width, height = image.size
            needs_resize = width > max_width
            needs_convert = media not in {"jpeg", "png"}
            if not needs_resize and not needs_convert:
                return ImageAsset(path.name, media, path)

            target_width = min(width, max_width)
            target_height = max(1, round(height * target_width / width))
            resized = image.convert("RGBA" if has_alpha else "RGB").resize(
                (target_width, target_height), resampling
            )
            suffix = ".png" if has_alpha else ".jpg"
            # A distinct temporary name avoids overwriting the source file.
            candidate = path.with_name(path.stem + ".opt" + suffix)
            if has_alpha:
                resized.save(candidate, "PNG", optimize=True)
                new_media = "png"
            else:
                resized.save(candidate, "JPEG", quality=85, optimize=True, progressive=True)
                new_media = "jpeg"
    except Exception:
        return ImageAsset(path.name, media, path)

    # Keeping the original only makes sense for a pure resize; a format change
    # is worth the extra bytes because readers handle JPEG/PNG far better.
    converted = new_media != media
    try:
        if not converted and candidate.stat().st_size >= path.stat().st_size:
            candidate.unlink(missing_ok=True)
            return ImageAsset(path.name, media, path)
    except OSError:
        candidate.unlink(missing_ok=True)
        return ImageAsset(path.name, media, path)

    path.unlink(missing_ok=True)
    final = path.with_name(path.stem + "." + candidate.suffix.lstrip("."))
    candidate.rename(final)
    return ImageAsset(final.name, new_media, final)


def _img_source(img: etree._Element) -> str:
    """Pick the real image URL, preferring lazy-loading attributes."""
    for attribute in ("data-src", "data-original", "data-lazy-src", "data-actualsrc"):
        value = (img.get(attribute) or "").strip()
        if value and not value.startswith("data:"):
            return value
    return (img.get("src") or "").strip()


def download_images(
    root: etree._Element,
    base_url: str,
    dest_dir: Path,
    *,
    timeout: float = 15.0,
    max_bytes: int = 10 * 1024 * 1024,
    max_width: int = 1400,
    max_workers: int = 6,
    session: requests.Session | None = None,
) -> dict[str, ImageAsset]:
    """Fetch every image and point the <img> elements at the local copies.

    Returns a mapping of remote URL to the downloaded asset. Images that fail
    to download are removed from the tree so the EPUB never references a
    missing resource.
    """
    http = session or requests.Session()
    dest_dir.mkdir(parents=True, exist_ok=True)

    targets: list[tuple[etree._Element, str]] = []
    for img in root.xpath(".//img"):
        src = _img_source(img)
        if not src or src.startswith("data:"):
            continue
        targets.append((img, urljoin(base_url, src)))

    if not targets:
        return {}

    def _download(item: tuple[etree._Element, str]) -> tuple[str, ImageAsset | None]:
        _, absolute = item
        try:
            response = http.get(
                absolute,
                timeout=timeout,
                headers={"Referer": base_url, "User-Agent": http.headers.get("User-Agent", "")},
            )
            if response.status_code >= 400:
                return absolute, None
            data = response.content
            if len(data) > max_bytes:
                return absolute, None
            media = sniff_media_type(data)
            if media is None:
                return absolute, None
            digest = hashlib.sha1(absolute.encode("utf-8")).hexdigest()[:12]
            name = f"{digest}.{_extension_for(media)}"
            path = dest_dir / name
            path.write_bytes(data)
            asset = optimize_image(path, max_width)
            return absolute, asset
        except (requests.RequestException, FetchError, OSError):
            return absolute, None

    results: dict[str, ImageAsset] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for absolute, asset in pool.map(_download, targets):
            if asset is not None:
                results[absolute] = asset

    for img, absolute in targets:
        asset = results.get(absolute)
        if asset is not None:
            img.set("src", f"images/{asset.filename}")
            # The lazy-loading attributes are meaningless once the image is local.
            for attribute in [name for name in img.attrib if name.lower().startswith("data-")]:
                del img.attrib[attribute]
        else:
            parent = img.getparent()
            if parent is not None:
                parent.remove(img)

    return results


def download_cover(
    url: str,
    dest_dir: Path,
    *,
    timeout: float = 15.0,
    max_bytes: int = 5 * 1024 * 1024,
    max_width: int = 1400,
) -> ImageAsset | None:
    """Download a cover image."""
    if not url:
        return None
    http = requests.Session()
    try:
        response = http.get(url, timeout=timeout, headers={"User-Agent": ""})
    except requests.RequestException:
        return None
    if response.status_code >= 400:
        return None
    data = response.content
    if len(data) > max_bytes:
        return None
    media = sniff_media_type(data)
    if media is None:
        return None
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    name = f"cover-{digest}.{_extension_for(media)}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / name
    path.write_bytes(data)
    return optimize_image(path, max_width)
