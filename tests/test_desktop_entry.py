import unittest

from pathlib import Path

from appimage_manager.core.appimage import AppImageInspector, AppImageMetadata
from appimage_manager.core.desktop_entry import DesktopDocument, desktop_exec_for_path, exec_tokens, parse_desktop_text


class DesktopEntryTests(unittest.TestCase):
    def test_parse_values_and_comments(self):
        text = "# header\n[Desktop Entry]\nName=Demo\\sApp\nExec=\"/home/user/My App.AppImage\" %U\nIcon=demo.png\n"
        values, errors = parse_desktop_text(text)
        self.assertEqual(errors, [])
        self.assertEqual(values["Name"], "Demo App")
        self.assertEqual(exec_tokens(values["Exec"])[0], "/home/user/My App.AppImage")

    def test_update_preserves_unknown_fields_comments_and_other_groups(self):
        text = "# managed by user\n[Desktop Entry]\nName=Old\nX-Custom=keep-me\nExec=/old.AppImage %U\n\n[Desktop Action NewWindow]\nName=New window\n"
        doc = DesktopDocument(text)
        doc.update({"Name": "New name", "Icon": "/tmp/icon.png"})
        values, errors = doc.values()
        self.assertEqual(errors, [])
        self.assertEqual(values["Name"], "New name")
        self.assertEqual(values["X-Custom"], "keep-me")
        self.assertIn("# managed by user", doc.text)
        self.assertIn("[Desktop Action NewWindow]", doc.text)
        self.assertIn("Name=New window", doc.text)

    def test_exec_is_a_single_absolute_appimage_path_without_field_codes(self):
        path = Path("/home/user/Apps/DeckCraft.AppImage")
        value = desktop_exec_for_path(path)
        self.assertEqual(value, '"/home/user/Apps/DeckCraft.AppImage"')
        self.assertEqual(exec_tokens(value), [str(path)])
        self.assertNotIn("%F", value)
        self.assertNotIn("%U", value)

    def test_exec_escapes_percent_and_shell_metacharacters(self):
        path = Path('/home/user/Apps/100% $tool `build`.AppImage')
        value = desktop_exec_for_path(path)
        self.assertEqual(exec_tokens(value), [str(path)])

    def test_missing_group_is_reported(self):
        _, errors = parse_desktop_text("Name=bad\n")
        self.assertTrue(any("Desktop Entry" in error for error in errors))

    def test_appstream_release_version_is_read_from_embedded_metadata(self):
        metadata = AppImageMetadata(path=Path("/tmp/example.AppImage"), name="Example")
        xml = b"""<component type=\"desktop-application\">
          <id>org.example.App</id><name>Example app</name><summary>Test summary</summary>
          <releases><release version=\"3.4.5\"/></releases>
        </component>"""
        AppImageInspector._apply_appstream(metadata, xml)
        self.assertEqual(metadata.version, "3.4.5")
        self.assertEqual(metadata.appstream_id, "org.example.App")

    def test_appstream_namespaces_are_supported(self):
        metadata = AppImageMetadata(path=Path("/tmp/example.AppImage"), name="Example")
        xml = b"""<component xmlns=\"https://www.freedesktop.org/standards/appstream/1.0\">
          <id>org.example.App</id><releases><release version=\"5.0\"/></releases>
        </component>"""
        AppImageInspector._apply_appstream(metadata, xml)
        self.assertEqual(metadata.version, "5.0")


if __name__ == "__main__":
    unittest.main()
