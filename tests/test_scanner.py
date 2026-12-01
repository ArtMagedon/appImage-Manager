import tempfile
import unittest
from pathlib import Path

from appimage_manager.core.appimage import AppImageMetadata
from appimage_manager.core.config import Settings
from appimage_manager.core.scanner import AppImageScanner


class FakeInspector:
    def inspect(self, path):
        return AppImageMetadata(path=path, name="Demo", version="2.0", executable=True)


class ScannerTests(unittest.TestCase):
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
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                f'Icon={icon}\nExec="{image.resolve()}"\nX-AppImage-Path={image.resolve()}\n',
                encoding="utf-8",
            )
            settings = Settings(appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(icons))
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0].status, "configured")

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
                "[Desktop Entry]\\nType=Application\\nName=Demo\\n"
                + f'Exec="{image.resolve()}" %F\\nX-AppImage-Path={image.resolve()}\\n',
                encoding="utf-8",
            )
            settings = Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons")
            )
            records = AppImageScanner(FakeInspector()).scan(settings)
            self.assertEqual(records[0].status, "problem")
            self.assertTrue(any("только путь" in error for error in records[0].errors))


if __name__ == "__main__":
    unittest.main()
