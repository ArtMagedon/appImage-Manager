# AppImage Manager

GTK4 + libadwaita application for GNOME. The project is written in Python and manages AppImage files and their user-level `.desktop` launchers.

## What is implemented

- Scans only the selected directory (not subdirectories) for `.AppImage` / `.appimage` files.
- Watches the AppImage and desktop-entry directories and refreshes the list after changes.
- Groups entries into **Configured**, **Not connected**, and **Needs attention**.
- Displays the app icon (or a generic executable icon), the name, version and desktop category on rounded cards. Cards expand to show paths and additional details.
- Inspects AppImage SquashFS contents using `unsquashfs` without launching the bundled application. It looks for an internal `.desktop` file, AppStream metadata and icon assets.
- Reads the version only from metadata inside the AppImage (for example `X-AppImage-Version` or AppStream release metadata). It never derives a version from the filename. If the image has no version metadata, the UI shows “Unknown” / “Не определена”. Version is read-only.
- Creates or repairs a `.desktop` file. The editor has a form, icon selection/import, and a raw text editor at the bottom. Raw edits and form edits are synchronized; unknown keys, comments and other desktop groups are preserved where possible.
- Copies selected icons into the configured icon directory and refers to the managed copy from the `.desktop` file.
- Backs up an existing desktop file before overwriting it.
- Supports Russian, English and system language, plus system/light/dark appearance modes.
- Settings include folder paths, required desktop fields, automatic refresh, backup policy, executable-bit checking, extra technical info, duplicate desktop-entry policy, and a **Reset paths to defaults** action.

## Important behavior and limitations

1. The default folders are:
   - AppImages: `~/Applications`
   - desktop entries: `~/.local/share/applications`
   - icons: `~/.local/share/icons/hicolor`
2. Scanning is intentionally non-recursive, as requested. The desktop folder is also checked directly, without recursively entering subfolders.
3. AppImage formats and their internal metadata vary. Extraction is best-effort: if an image contains no AppStream metadata, embedded desktop file or recognizable icon, the corresponding fields must be entered manually. Some AppImage variants that do not contain a SquashFS filesystem cannot be inspected by the current `unsquashfs`-based reader.
4. An AppImage is not executed during inspection. The manager reads the SquashFS listing and extracts selected metadata/icon files only.
5. A `.desktop` entry is considered associated with an image through `X-AppImage-Path` or an absolute path in `Exec`. `Exec` must point to the selected AppImage.
6. The version is not editable. It is re-read from the AppImage and written as `X-AppImage-Version` in the generated desktop file.
7. The manager does not remove stale desktop entries automatically. It also does not delete AppImages or existing desktop files as part of normal scanning.
8. Desktop entries are written to the current user's data directory, not system-wide `/usr/share/applications`.

## Runtime requirements

On Ubuntu 24.04+ / Debian 13+:

```bash
sudo apt update
sudo apt install -y python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 squashfs-tools
```

`python3-gi` must come from the distribution package manager. Installing PyGObject from `pip` is not recommended for a system GTK application.

To run from the source directory:

```bash
./scripts/run-dev.sh
```

Or:

```bash
PYTHONPATH=. python3 -m appimage_manager
```

## Build a `.deb`

Install the packaging tool:

```bash
sudo apt install -y dpkg-dev python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 squashfs-tools
```

Build:

```bash
./scripts/build-deb.sh
```

The package is written to `dist/appimage-manager_0.1.0_all.deb`.

Install it:

```bash
sudo apt install ./dist/appimage-manager_0.1.0_all.deb
```

## Build an AppImage

The included recipe uses `appimage-builder` to assemble Python, PyGObject, GTK4, libadwaita and `squashfs-tools` into an AppDir. The recipe currently targets x86_64 and uses Ubuntu 24.04 (Noble) packages as the build base. For best compatibility, build and test in a clean Ubuntu 24.04 environment.

Install build prerequisites:

```bash
sudo apt update
sudo apt install -y python3-pip python3-setuptools patchelf desktop-file-utils \
  libgdk-pixbuf-2.0-dev fakeroot strace fuse squashfs-tools
```

Install the current x86_64 appimage-builder release (the upstream install guide lists the downloadable AppImage):

```bash
sudo wget -O /usr/local/bin/appimage-builder https://github.com/AppImageCrafters/appimage-builder/releases/download/v1.1.0/appimage-builder-1.1.0-x86_64.AppImage
sudo chmod +x /usr/local/bin/appimage-builder
```

Then build:

```bash
./scripts/build-appimage.sh
```

The generated file is moved to `dist/AppImage-Manager-x86_64.AppImage`.

AppImage bundles containing GTK and introspection data are larger than the `.deb` and Flatpak packages. Verify the resulting image on a clean desktop environment before distributing it.

## Build a Flatpak

The Flatpak manifest uses the GNOME 51 runtime and SDK. It grants access to the user's home directory because the manager needs to read AppImages and write user desktop entries/icons there. It uses `flatpak-spawn --host unsquashfs` for metadata extraction, so `squashfs-tools` must also be installed on the host:

```bash
sudo apt install -y squashfs-tools flatpak flatpak-builder
flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
```

Build a local bundle:

```bash
./scripts/build-flatpak.sh
```

The output is `dist/AppImageManager.flatpak`. Install it with:

```bash
flatpak install --user ./dist/AppImageManager.flatpak
```

The Flatpak manifest grants access to `home`. If AppImages are stored outside the home directory (for example on `/media`), grant that specific mount through Flatseal or a `flatpak override` rather than granting unrestricted host filesystem access.

## Tests

The core tests do not require a graphical session or GTK:

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

The GTK window itself should be checked on a GNOME desktop with GTK4 and libadwaita installed.

## Project layout

```text
appimage_manager/
  core/                 Settings, AppImage inspection, desktop parser, scanner, manager
  ui/                   GTK4/libadwaita interface
  i18n.py               Russian/English strings
  __main__.py            Application entry point
data/                    Desktop entry, SVG icon, AppStream metadata, launchers
packaging/deb/           Debian package control metadata
packaging/appimage/      appimage-builder recipe
packaging/flatpak/       Flatpak manifest
scripts/                 Local run and package build scripts
tests/                   Core unit tests
```

## References

- GTK with Python / PyGObject: https://www.gtk.org/docs/language-bindings/python
- GNOME Python API: https://api.pygobject.gnome.org/
- Flatpak runtimes: https://docs.flatpak.org/en/latest/available-runtimes.html
- AppImage Builder recipe reference: https://appimage-builder.readthedocs.io/en/latest/reference/recipe.html
