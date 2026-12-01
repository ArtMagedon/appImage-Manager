from __future__ import annotations

import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from appimage_manager.core.transfer import AppImageTransfer


def appimage_bytes(marker: bytes = b"demo") -> bytes:
    return b"\x7fELF" + marker + bytes(8192)


class TransferTests(unittest.TestCase):
    def test_import_moves_file_into_managed_directory_and_makes_it_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source_dir = root / "Downloads"
            destination = root / "Applications"
            source_dir.mkdir()
            source = source_dir / "Demo.AppImage"
            source.write_bytes(appimage_bytes())
            source.chmod(0o644)

            result = AppImageTransfer(destination).import_file(source)

            self.assertEqual(result, destination / "Demo.AppImage")
            self.assertTrue(result.is_file())
            self.assertFalse(source.exists())
            self.assertTrue(result.stat().st_mode & 0o100)

    def test_import_uses_unique_name_without_overwriting_existing_appimage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source_dir = root / "Downloads"
            destination = root / "Applications"
            source_dir.mkdir()
            destination.mkdir()
            (destination / "Demo.AppImage").write_bytes(appimage_bytes(b"existing"))
            source = source_dir / "Demo.AppImage"
            source.write_bytes(appimage_bytes(b"incoming"))

            result = AppImageTransfer(destination).import_file(source)

            self.assertEqual(result.name, "Demo (2).AppImage")
            self.assertTrue((destination / "Demo.AppImage").is_file())
            self.assertFalse(source.exists())

    def test_rejects_non_elf_file_and_keeps_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "not-appimage.AppImage"
            source.write_bytes(b"not an executable")
            with self.assertRaisesRegex(ValueError, "не является ELF"):
                AppImageTransfer(root / "Applications").import_file(source)
            self.assertTrue(source.exists())

    def test_rejects_symbolic_link_without_moving_the_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / "Applications"
            target = root / "real.AppImage"
            target.write_bytes(appimage_bytes())
            link = root / "linked.AppImage"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "Символические ссылки"):
                AppImageTransfer(destination).import_file(link)
            self.assertTrue(target.exists())
            self.assertTrue(link.is_symlink())
            self.assertFalse(destination.exists())

    def test_downloads_to_managed_directory_and_marks_file_executable(self):
        payload = appimage_bytes()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                destination = Path(temporary) / "Applications"
                result = AppImageTransfer(destination).download(
                    f"http://127.0.0.1:{server.server_port}/download"
                )
                self.assertEqual(result.name, "download.AppImage")
                self.assertEqual(result.read_bytes(), payload)
                self.assertTrue(result.stat().st_mode & 0o100)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
