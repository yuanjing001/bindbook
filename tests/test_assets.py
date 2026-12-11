from __future__ import annotations

from pathlib import Path

from reader_helper.assets import optimize_image, sniff_media_type

pillow = None
try:
    from PIL import Image as pillow  # noqa: PLC0415
except ImportError:
    pillow = None


def _make_image(path: Path, size=(2400, 1200), mode="RGB", fmt="JPEG"):
    from PIL import Image as PILImage

    PILImage.new(mode, size, (120, 90, 60)).save(path, fmt)


def test_sniff_media_type():
    assert sniff_media_type(b"\xff\xd8\xff\xe0rest") == "jpeg"
    assert sniff_media_type(b"\x89PNG\r\n\x1a\n") == "png"
    assert sniff_media_type(b"not an image") is None


def test_optimize_downsizes_and_keeps_file(tmp_path):
    if pillow is None:
        return
    path = tmp_path / "photo.jpg"
    _make_image(path)
    asset = optimize_image(path, 1400)
    assert asset.path.exists(), "optimized file must still exist on disk"
    assert asset.path.stat().st_size > 0
    with pillow.open(asset.path) as image:
        assert image.size[0] == 1400


def test_optimize_handles_jpeg_source_without_deleting_it(tmp_path):
    """Regression: the candidate path must never collide with the source."""
    if pillow is None:
        return
    path = tmp_path / "photo.jpg"
    _make_image(path, size=(3000, 2000))
    asset = optimize_image(path, 800)
    assert asset.path.exists()
    assert asset.path.suffix == ".jpg"
    with pillow.open(asset.path) as image:
        assert image.size == (800, 533)


def test_optimize_converts_webp_to_jpeg(tmp_path):
    if pillow is None:
        return
    from PIL import Image as PILImage

    path = tmp_path / "pic.webp"
    PILImage.new("RGB", (2000, 1000), (10, 20, 30)).save(path, "WEBP")
    asset = optimize_image(path, 1400)
    assert asset.media_type == "jpeg"
    assert asset.path.suffix == ".jpg"
    assert asset.path.exists()


def test_optimize_preserves_alpha_as_png(tmp_path):
    if pillow is None:
        return
    path = tmp_path / "logo.png"
    _make_image(path, size=(2000, 1000), mode="RGBA", fmt="PNG")
    asset = optimize_image(path, 600)
    assert asset.media_type == "png"
    assert asset.path.suffix == ".png"
    assert asset.path.exists()


def test_optimize_keeps_small_images_untouched(tmp_path):
    if pillow is None:
        return
    path = tmp_path / "small.jpg"
    _make_image(path, size=(400, 300))
    before = path.read_bytes()
    asset = optimize_image(path, 1400)
    assert asset.path.read_bytes() == before
