from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from appimage_manager.core.config import Settings
from appimage_manager.core.desktop_entry import DesktopDocument, desktop_exec_for_path
from appimage_manager.core.migration import StorageMigrator


class StorageMigrationTests(unittest.TestCase):
    def test_moves_managed_appimages_desktop_icons_and_backups(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_images = root / "old-images"
            old_desktops = root / "old-desktops"
            old_icons = root / "old-icons"
            new_images = root / "new-images"
            new_desktops = root / "new-desktops"
            new_icons = root / "new-icons"
            for folder in (old_images, old_desktops, old_icons):
                folder.mkdir(parents=True)

            appimage = old_images / "DeckCraft.AppImage"
            appimage.write_bytes(b"appimage payload")
            appimage.chmod(0o755)
            icon = old_icons / "256x256" / "apps" / "deckcraft-1234abcd.png"
            icon.parent.mkdir(parents=True)
            icon.write_bytes(b"icon payload")
            desktop = old_desktops / "deckcraft.desktop"
            desktop.write_text(
                "[Desktop Entry]\nType=Application\nName=DeckCraft\n"
                + "Exec=deckcraft %F\nX-AppImage-Path=" + str(appimage) + "\n"
                + "Icon=" + str(icon) + "\n",
                encoding="utf-8",
            )
            unrelated = old_desktops / "unrelated.desktop"
            unrelated.write_text(
                "[Desktop Entry]\\nType=Application\\nName=Other\\nExec=other-app\\n",
                encoding="utf-8",
            )
            backup = old_desktops / ".appimage-manager-backups" / "deckcraft.desktop.bak"
            backup.parent.mkdir(parents=True)
            backup.write_text("previous desktop entry", encoding="utf-8")

            old = Settings(
                appimage_dir=str(old_images), desktop_dir=str(old_desktops), icons_dir=str(old_icons)
            )
            new = Settings(
                appimage_dir=str(new_images), desktop_dir=str(new_desktops), icons_dir=str(new_icons)
            )
            progress = []
            persisted = []
            summary = StorageMigrator().migrate(
                old, new,
                progress=lambda fraction, message: progress.append((fraction, message)),
                persist=lambda: persisted.append(True),
            )

            new_appimage = new_images / appimage.name
            new_icon = new_icons / icon.relative_to(old_icons)
            new_desktop = new_desktops / desktop.name
            self.assertTrue(new_appimage.is_file())
            self.assertTrue(new_icon.is_file())
            self.assertTrue(new_desktop.is_file())
            new_backup_root = new_desktops / ".appimage-manager-backups"
            self.assertTrue((new_backup_root / backup.name).is_file())
            self.assertEqual(len(list(new_backup_root.glob("deckcraft.desktop.*.bak"))), 1)
            self.assertTrue(unrelated.is_file())
            self.assertFalse((new_desktops / unrelated.name).exists())
            self.assertFalse(appimage.exists())
            self.assertFalse(icon.exists())
            self.assertFalse(desktop.exists())
            self.assertFalse(backup.exists())
            values, errors = DesktopDocument.from_file(new_desktop).values()
            self.assertEqual(errors, [])
            self.assertEqual(values["Exec"], desktop_exec_for_path(new_appimage.resolve()))
            self.assertEqual(values["X-AppImage-Path"], str(new_appimage.resolve()))
            self.assertEqual(values["Icon"], str(new_icon))
            self.assertEqual(persisted, [True])
            self.assertEqual(summary.appimages, 1)
            self.assertEqual(summary.icons, 1)
            self.assertEqual(summary.desktop_files, 1)
            self.assertEqual(summary.backups, 2)
            self.assertEqual(progress[-1], (1.0, "done"))

    def test_rolls_back_copies_when_settings_cannot_be_saved(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_images = root / "old-images"
            old_desktops = root / "old-desktops"
            old_icons = root / "old-icons"
            new_images = root / "new-images"
            new_desktops = root / "new-desktops"
            new_icons = root / "new-icons"
            for folder in (old_images, old_desktops, old_icons):
                folder.mkdir(parents=True)
            appimage = old_images / "Demo.AppImage"
            appimage.write_bytes(b"payload")
            desktop = old_desktops / "demo.desktop"
            desktop.write_text(
                "[Desktop Entry]\nType=Application\nName=Demo\n"
                + "Exec=demo %F\nX-AppImage-Path=" + str(appimage) + "\n",
                encoding="utf-8",
            )
            old = Settings(
                appimage_dir=str(old_images), desktop_dir=str(old_desktops), icons_dir=str(old_icons)
            )
            new = Settings(
                appimage_dir=str(new_images), desktop_dir=str(new_desktops), icons_dir=str(new_icons)
            )

            def fail_to_persist():
                raise OSError("settings are read-only")

            with self.assertRaisesRegex(RuntimeError, "settings are read-only"):
                StorageMigrator().migrate(old, new, persist=fail_to_persist)
            self.assertTrue(appimage.is_file())
            self.assertTrue(desktop.is_file())
            self.assertFalse((new_images / appimage.name).exists())
            self.assertFalse((new_desktops / desktop.name).exists())
            self.assertFalse(list((new_desktops / ".appimage-manager-backups").glob("*.bak")))


if __name__ == "__main__":
    unittest.main()