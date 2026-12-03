import tempfile
import threading
import unittest
from pathlib import Path

from appimage_manager.core.appimage import AppImageMetadata
from appimage_manager.core.config import Settings
from appimage_manager.core.scanner import AppImageScanner, ScanCancelled


class FakeInspector:
    def inspect(self, path):
        return AppImageMetadata(path=path, name="Demo", version="2.0", executable=True)


class ScannerTests(unittest.TestCase):
    def test_invalidate_discards_cached_metadata_for_replaced_appimage(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "demo.AppImage"
            image.write_bytes(b"fixture")
            scanner = AppImageScanner(FakeInspector())
            key = str(image.resolve())
            scanner._metadata_cache[key] = (1, 2, 3, AppImageMetadata(path=image, name="Old"))
            scanner.invalidate(image)
            self.assertNotIn(key, scanner._metadata_cache)

    def test_classifies_connected_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "desktops"
            images.mkdir()
            desktops.mkdir()
            image = images / "demo.AppImage"
            image.write_text("placeholder")
            image.chmod(0o755)
            icons = root / "icons"
            icons.mkdir()
            icon = icons / "demo.svg"
            icon.write_text("<svg/>")
            (desktops / "demo.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\nTerminal=false\n"
                f'Icon={icon}\nExec="{image.resolve()}"\nX-AppImage-Path={image.resolve()}\n',
                encoding="utf-8",
            )
            settings = Settings(appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(icons))
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0].status, "configured")

    def test_missing_terminal_marks_connected_entry_as_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "desktops"
            images.mkdir()
            desktops.mkdir()
            image = images / "demo.AppImage"
            image.write_text("placeholder")
            image.chmod(0o755)
            icon = root / "demo.svg"
            icon.write_text("<svg/>")
            (desktops / "demo.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                f'Icon={icon}\nExec="{image.resolve()}"\nX-AppImage-Path={image.resolve()}\n',
                encoding="utf-8",
            )
            settings = Settings(appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons"))
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(records[0].status, "problem")
            self.assertTrue(any("Terminal" in error for error in records[0].errors))

    def test_unlinked_image_is_not_classified_as_problem_if_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            images.mkdir()
            image = images / "demo.AppImage"
            image.write_text("placeholder")
            image.chmod(0o755)
            settings = Settings(appimage_dir=str(images), desktop_dir=str(root / "desktops"), icons_dir=str(root / "icons"))
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(records[0].status, "unlinked")

    def test_missing_icon_marks_connected_entry_as_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "desktops"
            images.mkdir()
            desktops.mkdir()
            image = images / "demo.AppImage"
            image.write_text("placeholder")
            image.chmod(0o755)
            (desktops / "demo.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\nIcon=missing-appimage-manager-test-icon\n"
                f'Exec="{image.resolve()}"\nX-AppImage-Path={image.resolve()}\n',
                encoding="utf-8",
            )
            settings = Settings(appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons"))
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(records[0].status, "problem")
            self.assertTrue(any("Иконка не найдена" in error for error in records[0].errors))


    def test_field_codes_in_exec_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "desktops"
            images.mkdir()
            desktops.mkdir()
            image = images / "demo.AppImage"
            image.write_text("placeholder")
            image.chmod(0o755)
            (desktops / "demo.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                + f'Exec="{image.resolve()}" %F\nX-AppImage-Path={image.resolve()}\n',
                encoding="utf-8",
            )
            settings = Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons")
            )
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(records[0].status, "problem")
            self.assertTrue(any("только путь" in error for error in records[0].errors))


    def test_recursive_discovery_can_be_cancelled_during_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            managed = root / "Applications"
            elsewhere = root / "Downloads"
            managed.mkdir()
            elsewhere.mkdir()
            candidate = elsewhere / "found.AppImage"
            candidate.write_bytes(b"\x7fELF" + bytes(8192))
            cancel_event = threading.Event()
            reported = []

            def cancel_after_first_directory(directory):
                reported.append(directory)
                cancel_event.set()

            with self.assertRaises(ScanCancelled):
                AppImageScanner(FakeInspector()).discover_appimages(
                    exclude_dir=managed,
                    root=root,
                    progress=cancel_after_first_directory,
                    cancel_event=cancel_event,
                )
            self.assertTrue(reported)

    def test_recursive_discovery_stops_immediately_when_already_cancelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            managed = root / "Applications"
            managed.mkdir()
            cancel_event = threading.Event()
            cancel_event.set()

            with self.assertRaises(ScanCancelled):
                AppImageScanner(FakeInspector()).discover_appimages(
                    exclude_dir=managed,
                    root=root,
                    cancel_event=cancel_event,
                )

    def test_recursive_discovery_excludes_managed_folder_and_ignores_non_elf_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            managed = root / "Applications"
            elsewhere = root / "Downloads" / "Nested"
            managed.mkdir()
            elsewhere.mkdir(parents=True)
            stored = managed / "stored.AppImage"
            stored.write_bytes(b"\x7fELF" + bytes(8192))
            found = elsewhere / "found.AppImage"
            found.write_bytes(b"\x7fELF" + bytes(8192))
            invalid = elsewhere / "not-really.AppImage"
            invalid.write_bytes(b"not an executable")

            results = AppImageScanner(FakeInspector()).discover_appimages(
                exclude_dir=managed,
                root=root,
            )

            self.assertEqual(results, [found])


if __name__ == "__main__":
    unittest.main()
