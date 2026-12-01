import tempfile
import unittest
from pathlib import Path

from appimage_manager.core.appimage import AppImageMetadata
from appimage_manager.core.config import Settings
from appimage_manager.core.manager import AppImageManager
from appimage_manager.core.scanner import AppRecord


class ManagerTests(unittest.TestCase):
    def test_create_and_update_desktop_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "applications"
            icons = root / "icons"
            images.mkdir()
            desktops.mkdir()
            icons.mkdir()
            image = images / "Demo.AppImage"
            image.write_bytes(b"not a real appimage, just a manager fixture")
            image.chmod(0o755)
            icon = root / "demo.png"
            icon.write_bytes(b"fake-png")
            settings = Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(icons),
                backup_desktop=True, required_fields=["Name", "Exec", "Icon"],
            )
            metadata = AppImageMetadata(path=image, name="Demo", version="1.2.3", executable=True)
            record = AppRecord(path=image, metadata=metadata, status="unlinked")
            manager = AppImageManager(settings)
            raw = "[Desktop Entry]\n# keep this note\nType=Application\nX-Private=preserve\n"
            values = {
                "Name": "Demo App", "Exec": f'"{image}" %U', "Icon": str(icon),
                "Comment": "A test app", "Categories": "Utility;",
            }
            target = manager.save(record, values, raw)
            text = target.read_text(encoding="utf-8")
            self.assertTrue(target.is_file())
            self.assertIn("# keep this note", text)
            self.assertIn("X-Private=preserve", text)
            self.assertIn("X-AppImage-Version=1.2.3", text)
            self.assertIn("X-AppImage-Path=", text)
            self.assertIn(str(icons), text)
            self.assertIn(f'Exec="{image.resolve()}"', text)
            self.assertNotIn("%U", text)
            self.assertNotIn("%F", text)

            record.desktop_path = target
            record.status = "configured"
            values["Name"] = "Renamed"
            manager.save(record, values, target.read_text(encoding="utf-8"))
            backups = list((desktops / ".appimage-manager-backups").glob("*.bak"))
            self.assertTrue(backups)
            self.assertIn("Name=Renamed", target.read_text(encoding="utf-8"))

    def test_unknown_version_is_not_written_as_a_fake_desktop_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "applications"
            images.mkdir()
            desktops.mkdir()
            image = images / "NoVersion.AppImage"
            image.write_bytes(b"fixture")
            image.chmod(0o755)
            settings = Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons"),
                required_fields=["Name", "Exec"],
            )
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="No Version", executable=True),
                status="unlinked",
            )
            target = AppImageManager(settings).save(
                record,
                {"Name": "No Version", "Exec": f'"{image}" %U'},
                "[Desktop Entry]\nType=Application\n",
            )
            self.assertNotIn("X-AppImage-Version=", target.read_text(encoding="utf-8"))

    def test_icon_can_be_optional_when_settings_allow_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            images.mkdir()
            desktops = root / "applications"
            image = images / "NoIcon.AppImage"
            image.write_bytes(b"fixture")
            image.chmod(0o755)
            settings = Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons"),
                required_fields=["Name", "Exec"],
            )
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="No Icon", executable=True),
                status="unlinked",
            )
            target = AppImageManager(settings).save(
                record,
                {"Name": "No Icon", "Exec": f'"{image}" %U', "Icon": ""},
                "[Desktop Entry]\nType=Application\n",
            )
            self.assertTrue(target.is_file())
            self.assertIn("Exec=", target.read_text(encoding="utf-8"))


    def test_load_document_replaces_embedded_exec_with_appimage_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "DeckCraft.AppImage"
            image.write_bytes(b"fixture")
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(
                    path=image,
                    name="DeckCraft",
                    internal_desktop={
                        "Name": "DeckCraft",
                        "Exec": "deckcraft %F",
                        "Type": "Application",
                    },
                ),
                status="unlinked",
            )
            document = AppImageManager(Settings.defaults()).load_document(record)
            values, errors = document.values()
            self.assertEqual(errors, [])
            self.assertEqual(values["Exec"], f'"{image.resolve()}"')


if __name__ == "__main__":
    unittest.main()
