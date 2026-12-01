from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from appimage_manager.core.icons import MAX_DOWNLOAD_BYTES, fetch_icon_bytes, normalize_icon_png


class FakeResponse:
    def __init__(self, data: bytes, url: str, headers: dict[str, str] | None = None):
        self.data = data
        self.url = url
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self):
        return self.url

    def read(self, size=-1):
        return self.data[:size] if size >= 0 else self.data


class IconDownloadTests(unittest.TestCase):
    def test_rejects_non_http_urls(self):
        with patch("appimage_manager.core.icons.urlopen") as opener:
            with self.assertRaises(ValueError):
                fetch_icon_bytes("file:///etc/passwd")
            opener.assert_not_called()

    def test_downloads_http_image_bytes(self):
        response = FakeResponse(b"image-data", "https://example.test/icon.png")
        with patch("appimage_manager.core.icons.urlopen", return_value=response):
            self.assertEqual(
                fetch_icon_bytes("https://example.test/icon.png"),
                b"image-data",
            )

    def test_rejects_declared_oversized_download(self):
        response = FakeResponse(
            b"",
            "https://example.test/large.png",
            {"Content-Length": str(MAX_DOWNLOAD_BYTES + 1)},
        )
        with patch("appimage_manager.core.icons.urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "12 МБ"):
                fetch_icon_bytes("https://example.test/large.png")

    def test_rejects_download_that_exceeds_limit(self):
        response = FakeResponse(
            b"x" * (MAX_DOWNLOAD_BYTES + 1),
            "https://example.test/large.png",
        )
        with patch("appimage_manager.core.icons.urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "12 МБ"):
                fetch_icon_bytes("https://example.test/large.png")

    def test_normalizes_image_to_square_256px_png(self):
        try:
            import gi

            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf
        except (ImportError, ValueError):
            self.skipTest("GdkPixbuf is not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path = root / "source.png"
            target_path = root / "managed.png"

            source = GdkPixbuf.Pixbuf.new(
                GdkPixbuf.Colorspace.RGB,
                True,
                8,
                80,
                40,
            )
            source.fill(0x336699FF)
            source.savev(str(source_path), "png", [], [])

            normalize_icon_png(source_path.read_bytes(), target_path)
            result = GdkPixbuf.Pixbuf.new_from_file(str(target_path))

            self.assertEqual((result.get_width(), result.get_height()), (256, 256))
            self.assertTrue(result.get_has_alpha())
            self.assertEqual(target_path.read_bytes()[:8], bytes.fromhex("89504e470d0a1a0a"))


if __name__ == "__main__":
    unittest.main()
