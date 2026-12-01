from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from appimage_manager.core.appimage import AppImageInspector, UNKNOWN_VERSION, AppImageMetadata


class AppImageVersionTests(unittest.TestCase):
    def _inspect_with_files(self, files: dict[str, bytes]):
        temporary = tempfile.TemporaryDirectory()
        path = Path(temporary.name) / "sample.AppImage"
        path.write_bytes(b"fixture")
        path.chmod(0o755)
        inspector = AppImageInspector()
        with patch.object(inspector, "_list_files", return_value=list(files)), patch.object(
            inspector,
            "_read_file",
            side_effect=lambda _image, internal: files[internal],
        ):
            metadata = inspector.inspect(path)
        temporary.cleanup()
        return metadata

    def test_reads_version_from_root_desktop_file(self):
        metadata = self._inspect_with_files({
            "sample.desktop": (
                b"[Desktop Entry]\nType=Application\nName=Sample\n"
                b"X-AppImage-Version=4.2.1\n"
            ),
        })
        self.assertEqual(metadata.version, "4.2.1")
        self.assertEqual(metadata.desktop_id, "sample.desktop")

    def test_searches_other_desktop_entries_for_appimage_version(self):
        metadata = self._inspect_with_files({
            "sample.desktop": b"[Desktop Entry]\nType=Application\nName=Sample\n",
            "usr/share/applications/sample.desktop": (
                b"[Desktop Entry]\nType=Application\nName=Sample\n"
                b"X-AppImage-Version=5.0.0-beta.2\n"
            ),
        })
        self.assertEqual(metadata.version, "5.0.0-beta.2")

    def test_reads_version_from_component_appstream_releases(self):
        metadata = self._inspect_with_files({
            "usr/share/metainfo/org.example.Sample.metainfo.xml": (
                b'<component type="desktop-application"><id>org.example.Sample</id>'
                b'<name>Sample</name><releases><release version="3.1.4" '
                b'date="2026-11-30"/></releases></component>'
            ),
        })
        self.assertEqual(metadata.version, "3.1.4")
        self.assertEqual(metadata.appstream_id, "org.example.Sample")

    def test_reads_version_from_external_appstream_releases_file(self):
        metadata = self._inspect_with_files({
            "usr/share/metainfo/releases/org.example.Sample.releases.xml": (
                b'<releases><release version="7.8.9" date="2026-11-30"/></releases>'
            ),
        })
        self.assertEqual(metadata.version, "7.8.9")

    def test_ignores_false_version_marker(self):
        metadata = self._inspect_with_files({
            "sample.desktop": (
                b"[Desktop Entry]\nType=Application\nName=Sample\n"
                b"X-AppImage-Version=false\n"
            ),
        })
        self.assertEqual(metadata.version, UNKNOWN_VERSION)
        self.assertIn("не найден", metadata.inspection_note.lower())

    def test_accepts_legacy_appdata_metadata_location(self):
        self.assertTrue(
            AppImageInspector._is_appstream_metadata_path(
                "usr/share/appdata/org.example.Sample.appdata.xml"
            )
        )


class AppImageFileListingTests(unittest.TestCase):
    def test_normalizes_squashfs_root_and_dot_prefix(self):
        with patch(
            "appimage_manager.core.appimage.subprocess.run",
            side_effect=[
                subprocess.CompletedProcess(
                    args=["sample.AppImage", "--appimage-offset"],
                    returncode=0,
                    stdout="4096\\n",
                    stderr="",
                ),
                subprocess.CompletedProcess(
                    args=["unsquashfs"],
                    returncode=0,
                    stdout=(
                        "Parallel unsquashfs: Using 4 processors\\n"
                        "squashfs-root\\n"
                        "squashfs-root/./sample.desktop\\n"
                        "squashfs-root/usr/share/metainfo/sample.metainfo.xml\\n"
                        "squashfs-root/usr/share/applications\\n"
                    ),
                    stderr="",
                ),
            ],
        ):
            result = AppImageInspector()._list_files(Path("/tmp/sample.AppImage"))
        self.assertEqual(
            result,
            ["sample.desktop", "usr/share/metainfo/sample.metainfo.xml"],
        )


if __name__ == "__main__":
    unittest.main()
