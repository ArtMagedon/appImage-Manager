import tempfile
import unittest
from pathlib import Path

from appimage_manager.core.appimage import AppImageMetadata
from appimage_manager.core.config import Settings
from appimage_manager.core.manager import AppImageManager, default_desktop_filename, normalize_desktop_filename
from appimage_manager.core.scanner import AppRecord


class ManagerTests(unittest.TestCase):
    def test_default_desktop_filename_uses_application_name_and_capitalizes_first_letter(self):
        self.assertEqual(default_desktop_filename("deckcraft"), "Deckcraft.desktop")
        self.assertEqual(default_desktop_filename("visual Studio"), "Visual Studio.desktop")

    def test_desktop_filename_normalization_adds_extension_and_rejects_paths(self):
        self.assertEqual(normalize_desktop_filename("My App"), "My App.desktop")
        self.assertEqual(normalize_desktop_filename("My App.desktop"), "My App.desktop")
        with self.assertRaises(ValueError):
            normalize_desktop_filename("../My App")
        with self.assertRaises(ValueError):
            normalize_desktop_filename("folder\\\\name")
        with self.assertRaises(ValueError):
            normalize_desktop_filename("")

    def test_new_desktop_entry_uses_capitalized_application_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "applications"
            images.mkdir()
            desktops.mkdir()
            image = images / "deckcraft.AppImage"
            image.write_bytes(b"fixture")
            image.chmod(0o755)
            icon = root / "deckcraft.png"
            icon.write_bytes(b"fixture")
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="deckcraft", executable=True),
                status="unlinked",
            )
            target = AppImageManager(Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons")
            )).save(
                record,
                {"Name": "deckcraft", "Exec": f'"{image}"', "Icon": str(icon)},
                "[Desktop Entry]\nType=Application\n",
            )
            self.assertEqual(target.name, "Deckcraft.desktop")

    def test_existing_desktop_entry_can_be_renamed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "applications"
            images.mkdir()
            desktops.mkdir()
            image = images / "Demo.AppImage"
            image.write_bytes(b"fixture")
            image.chmod(0o755)
            icon = root / "demo.png"
            icon.write_bytes(b"fixture")
            old = desktops / "old-name.desktop"
            old.write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                f'Exec="{image.resolve()}"\nIcon={icon}\nTerminal=false\n'
                f"X-AppImage-Path={image.resolve()}\n",
                encoding="utf-8",
            )
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="Demo", executable=True),
                status="configured",
                desktop_path=old,
            )
            manager = AppImageManager(Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons")
            ))
            target = manager.save(
                record,
                {"Name": "Demo", "Exec": f'"{image}"', "Icon": str(icon)},
                old.read_text(encoding="utf-8"),
                desktop_filename="New Desktop Name",
            )
            self.assertEqual(target.name, "New Desktop Name.desktop")
            self.assertTrue(target.is_file())
            self.assertFalse(old.exists())

    def test_desktop_filename_collision_does_not_overwrite_another_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "applications"
            images.mkdir()
            desktops.mkdir()
            image = images / "Demo.AppImage"
            image.write_bytes(b"fixture")
            icon = root / "demo.png"
            icon.write_bytes(b"fixture")
            old = desktops / "old.desktop"
            old.write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                f'Exec="{image.resolve()}"\nIcon={icon}\nTerminal=false\n'
                f"X-AppImage-Path={image.resolve()}\n",
                encoding="utf-8",
            )
            collision = desktops / "Already Exists.desktop"
            collision.write_text("do not overwrite", encoding="utf-8")
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="Demo", executable=True),
                status="configured",
                desktop_path=old,
            )
            manager = AppImageManager(Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons")
            ))
            with self.assertRaises(FileExistsError):
                manager.save(
                    record,
                    {"Name": "Demo", "Exec": f'"{image}"', "Icon": str(icon)},
                    old.read_text(encoding="utf-8"),
                    desktop_filename="Already Exists",
                )
            self.assertTrue(old.is_file())
            self.assertEqual(collision.read_text(encoding="utf-8"), "do not overwrite")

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
                backup_desktop=True,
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
            self.assertIn("Terminal=false", text)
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
                desktop_fields=[],
            )
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="No Version", executable=True),
                status="unlinked",
            )
            icon = root / "no-version.png"
            icon.write_bytes(b"fixture")
            target = AppImageManager(settings).save(
                record,
                {"Name": "No Version", "Exec": f'"{image}" %U', "Icon": str(icon)},
                "[Desktop Entry]\nType=Application\n",
            )
            self.assertNotIn("X-AppImage-Version=", target.read_text(encoding="utf-8"))

    def test_icon_remains_mandatory_when_optional_fields_are_disabled(self):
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
                desktop_fields=[],
            )
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="No Icon", executable=True),
                status="unlinked",
            )
            with self.assertRaisesRegex(ValueError, "Icon"):
                AppImageManager(settings).save(
                    record,
                    {"Name": "No Icon", "Exec": f'"{image}" %U', "Icon": ""},
                    "[Desktop Entry]\nType=Application\n",
                )

    def test_disabled_optional_fields_are_removed_but_mandatory_fields_are_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "Applications"
            desktops = root / "applications"
            images.mkdir()
            desktops.mkdir()
            image = images / "Demo.AppImage"
            image.write_bytes(b"fixture")
            image.chmod(0o755)
            icon = root / "demo.png"
            icon.write_bytes(b"fixture")
            settings = Settings(
                appimage_dir=str(images), desktop_dir=str(desktops), icons_dir=str(root / "icons"),
                desktop_fields=[],
            )
            record = AppRecord(
                path=image,
                metadata=AppImageMetadata(path=image, name="Demo", executable=True),
                status="unlinked",
            )
            raw = (
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                f"Icon={icon}\nExec=\"{image.resolve()}\"\nTerminal=false\n"
                "Comment=Remove this field\nCategories=Utility;\nX-Custom=preserve\n"
            )
            target = AppImageManager(settings).save(
                record,
                {
                    "Name": "Demo",
                    "Exec": f'"{image}" %U',
                    "Icon": str(icon),
                    "Comment": "Remove this field",
                    "Categories": "Utility;",
                },
                raw,
            )
            text = target.read_text(encoding="utf-8")
            self.assertIn("Type=Application", text)
            self.assertIn("Name=Demo", text)
            self.assertIn("Exec=", text)
            self.assertIn("Icon=", text)
            self.assertIn("Terminal=false", text)
            self.assertNotIn("Comment=", text)
            self.assertNotIn("Categories=", text)
            self.assertIn("X-Custom=preserve", text)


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
