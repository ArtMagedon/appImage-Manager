from __future__ import annotations

import unittest
from unittest.mock import patch

from appimage_manager.core.icons import MAX_DOWNLOAD_BYTES, fetch_icon_bytes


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


if __name__ == "__main__":
    unittest.main()
