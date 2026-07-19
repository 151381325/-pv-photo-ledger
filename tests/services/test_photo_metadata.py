import os
from pathlib import Path

import pytest
from PIL import Image

from app.services.photo_metadata import UnsupportedImageError, read_photo_metadata


def _make_jpeg(path: Path, width: int = 800, height: int = 600) -> None:
    img = Image.new("RGB", (width, height), color=(100, 150, 200))
    img.save(path, "JPEG")


def _make_png(path: Path, width: int = 400, height: int = 300) -> None:
    img = Image.new("RGBA", (width, height), color=(255, 0, 0, 128))
    img.save(path, "PNG")


def _make_corrupted_jpeg(path: Path) -> None:
    path.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 100)


class TestSupportedExtensions:
    def test_accepts_lowercase_jpg(self, tmp_path: Path):
        p = tmp_path / "photo.jpg"
        _make_jpeg(p)
        meta = read_photo_metadata(p)
        assert meta.original_file_name == "photo.jpg"

    def test_accepts_uppercase_JPG(self, tmp_path: Path):
        p = tmp_path / "PHOTO.JPG"
        _make_jpeg(p)
        meta = read_photo_metadata(p)
        assert meta.original_file_name == "PHOTO.JPG"

    def test_accepts_mixed_case_JPEG(self, tmp_path: Path):
        p = tmp_path / "img.JPEG"
        _make_jpeg(p)
        meta = read_photo_metadata(p)
        assert meta.original_file_name == "img.JPEG"

    def test_accepts_png(self, tmp_path: Path):
        p = tmp_path / "img.png"
        _make_png(p)
        meta = read_photo_metadata(p)
        assert meta.original_file_name == "img.png"

    def test_accepts_PNG(self, tmp_path: Path):
        p = tmp_path / "IMG.PNG"
        _make_png(p)
        meta = read_photo_metadata(p)
        assert meta.original_file_name == "IMG.PNG"


class TestRejectsUnsupported:
    def test_rejects_txt(self, tmp_path: Path):
        p = tmp_path / "note.txt"
        p.write_text("not an image", encoding="utf-8")
        with pytest.raises(UnsupportedImageError, match="不支持"):
            read_photo_metadata(p)

    def test_rejects_gif(self, tmp_path: Path):
        p = tmp_path / "anim.gif"
        img = Image.new("RGB", (10, 10))
        img.save(p, "GIF")
        with pytest.raises(UnsupportedImageError, match="不支持"):
            read_photo_metadata(p)

    def test_rejects_no_extension(self, tmp_path: Path):
        p = tmp_path / "noext"
        p.write_bytes(b"data")
        with pytest.raises(UnsupportedImageError, match="不支持"):
            read_photo_metadata(p)

    def test_rejects_missing_file(self, tmp_path: Path):
        p = tmp_path / "ghost.jpg"
        with pytest.raises(FileNotFoundError):
            read_photo_metadata(p)


class TestBasicMetadata:
    def test_reads_dimensions(self, tmp_path: Path):
        p = tmp_path / "img.jpg"
        _make_jpeg(p, width=800, height=600)
        meta = read_photo_metadata(p)
        assert meta.width == 800
        assert meta.height == 600

    def test_reads_file_size(self, tmp_path: Path):
        p = tmp_path / "img.jpg"
        _make_jpeg(p)
        meta = read_photo_metadata(p)
        assert meta.file_size == p.stat().st_size
        assert meta.file_size > 0

    def test_reads_original_file_name(self, tmp_path: Path):
        p = tmp_path / "IMG_0001.JPG"
        _make_jpeg(p)
        meta = read_photo_metadata(p)
        assert meta.original_file_name == "IMG_0001.JPG"


class TestCapturedAt:
    def test_uses_exif_datetime_original(self, tmp_path: Path):
        p = tmp_path / "exif.jpg"
        img = Image.new("RGB", (100, 100))
        exif = img.getexif()
        exif[0x9003] = "2026:07:15 10:30:00"  # DateTimeOriginal
        img.save(p, "JPEG", exif=exif.tobytes())
        meta = read_photo_metadata(p)
        assert meta.captured_at == "2026-07-15T10:30:00"

    def test_falls_back_to_file_mtime(self, tmp_path: Path):
        p = tmp_path / "noexif.jpg"
        _make_jpeg(p)
        # Touch file to set a known mtime
        known = 1750000000.0  # some fixed timestamp
        os.utime(p, (known, known))
        meta = read_photo_metadata(p)
        assert meta.captured_at_source == "fileModified"
        assert meta.captured_at != ""

    def test_invalid_exif_date_falls_back_to_mtime(self, tmp_path: Path):
        """EXIF DateTimeOriginal with invalid format must fall back to file mtime."""
        p = tmp_path / "bad_exif.jpg"
        img = Image.new("RGB", (100, 100))
        exif = img.getexif()
        exif[0x9003] = "not-a-valid-date"  # garbage EXIF date
        img.save(p, "JPEG", exif=exif.tobytes())
        known = 1750000000.0
        os.utime(p, (known, known))
        meta = read_photo_metadata(p)
        assert meta.captured_at_source == "fileModified"
        assert meta.captured_at != ""


class TestCorruptedImage:
    def test_raises_on_corrupted_jpeg(self, tmp_path: Path):
        p = tmp_path / "bad.jpg"
        _make_corrupted_jpeg(p)
        with pytest.raises(UnsupportedImageError):
            read_photo_metadata(p)
