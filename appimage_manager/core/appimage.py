from __future__ import annotations

import os
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path


UNKNOWN_VERSION = "—"


@dataclass
class AppImageMetadata:
    path: Path
    name: str
    version: str = UNKNOWN_VERSION
    comment: str = ""
    description: str = ""
    categories: str = "Utility;"
    internal_desktop: dict[str, str] = field(default_factory=dict)
    desktop_id: str = ""
    icon_internal_path: str = ""
    icon_candidates: list[str] = field(default_factory=list)
    appstream_id: str = ""
    size_bytes: int = 0
    executable: bool = False
    inspection_note: str = ""


class AppImageInspector:
    """Reads AppImage SquashFS metadata without launching the bundled application."""

    def __init__(self, timeout: int = 35):
        self.timeout = timeout
        self._offset_cache: dict[Path, int] = {}

    def inspect(self, path: Path) -> AppImageMetadata:
        stat = path.stat()
        metadata = AppImageMetadata(
            path=path,
            name=path.stem,
            size_bytes=stat.st_size,
            executable=bool(stat.st_mode & 0o111),
        )
        if path.suffix.lower() != ".appimage":
            metadata.inspection_note = "Файл не имеет расширения .AppImage"
            return metadata
        try:
            listing = self._list_files(path)
        except FileNotFoundError:
            metadata.inspection_note = "Не найден unsquashfs (пакет squashfs-tools)"
            return metadata
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError, RuntimeError) as exc:
            metadata.inspection_note = f"Не удалось прочитать SquashFS: {exc}"
            return metadata

        desktop_paths = [
            item for item in listing
            if item.lower().endswith(".desktop") and "/mimeinfo/" not in item.lower()
        ]
        desktop_paths.sort(key=self._desktop_priority)

        # The AppDir root desktop file is the canonical entry. Other desktop files
        # are still inspected because some packagers leave the version key there.
        for index, internal_path in enumerate(desktop_paths[:40]):
            try:
                raw_desktop = self._read_file(path, internal_path).decode("utf-8", errors="replace")
                from .desktop_entry import parse_desktop_text

                values, _ = parse_desktop_text(raw_desktop)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
                continue

            if index == 0:
                metadata.internal_desktop = values
                metadata.desktop_id = Path(internal_path).name
                metadata.name = (
                    values.get("X-AppImage-Name")
                    or values.get("Name")
                    or metadata.name
                )
                metadata.comment = values.get("Comment", "")
                metadata.categories = values.get("Categories", metadata.categories)

            if metadata.version == UNKNOWN_VERSION:
                metadata.version = self._clean_version(
                    values.get("X-AppImage-Version")
                    or values.get("X-AppImage-Release")
                ) or UNKNOWN_VERSION

        appstream_paths = [
            item for item in listing
            if self._is_appstream_metadata_path(item)
        ]
        for appstream_path in appstream_paths[:40]:
            try:
                xml_bytes = self._read_file(path, appstream_path)
                self._apply_appstream(metadata, xml_bytes)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ET.ParseError):
                continue

        icon_paths = [
            item for item in listing
            if item.lower().endswith((".png", ".svg", ".xpm"))
            and (
                "/icons/" in item.lower()
                or "/pixmaps/" in item.lower()
                or Path(item).name.lower() in {".diricon", "app.png"}
            )
        ]
        desktop_stem = Path(metadata.desktop_id).stem.lower() if metadata.desktop_id else ""
        if desktop_stem:
            matched = [
                item for item in icon_paths
                if Path(item).stem.lower() in {desktop_stem, desktop_stem.replace(".desktop", "")}
            ]
        else:
            matched = []
        if not matched:
            name_token = re.sub(r"[^a-z0-9]", "", metadata.name.lower())
            matched = [
                item for item in icon_paths
                if name_token and name_token in re.sub(r"[^a-z0-9]", "", Path(item).stem.lower())
            ]
        if not matched and len(icon_paths) <= 8:
            matched = icon_paths
        matched.sort(key=self._icon_priority, reverse=True)
        metadata.icon_candidates = matched[:30]
        if metadata.icon_candidates:
            metadata.icon_internal_path = metadata.icon_candidates[0]

        if metadata.version == UNKNOWN_VERSION:
            metadata.inspection_note = (
                "Версия приложения не найдена во встроенных метаданных. "
                "В AppImage нет обязательного универсального поля версии."
            )
        return metadata

    def extract_icon(self, appimage: Path, internal_path: str) -> bytes:
        return self._read_file(appimage, internal_path)

    @staticmethod
    def _clean_version(value: str | None) -> str | None:
        if not value:
            return None
        cleaned = value.strip()
        if cleaned.casefold() in {"", "false", "true", "unknown", "none", "n/a", "—", "-"}:
            return None
        return cleaned

    @staticmethod
    def _is_appstream_metadata_path(path: str) -> bool:
        lower = path.lower()
        filename = Path(lower).name
        return (
            filename.endswith((".metainfo.xml", ".appdata.xml", ".releases.xml"))
            or (
                ("/metainfo/" in lower or "/appdata/" in lower)
                and filename.endswith(".xml")
            )
        )

    def _list_files(self, path: Path) -> list[str]:
        offset = self._appimage_offset(path)
        process = subprocess.run(
            self._unsquashfs_command(["-o", str(offset), "-l", str(path)]),
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if process.returncode:
            diagnostic = (process.stderr or process.stdout or "").strip()
            raise RuntimeError(
                diagnostic or f"unsquashfs завершился с кодом {process.returncode}"
            )
        found: list[str] = []
        for line in process.stdout.splitlines():
            item = line.strip()
            if item.startswith("squashfs-root/"):
                item = item[len("squashfs-root/"):]
            if item.startswith("./"):
                item = item[2:]
            if item in {"", ".", "/", "squashfs-root"}:
                continue
            # The -l output also contains directory names and a progress header.
            # Relevant metadata and icons are files with an extension.
            if "." in Path(item).name and not item.endswith("/"):
                found.append(item)
        return list(dict.fromkeys(found))

    def _read_file(self, image: Path, internal_path: str) -> bytes:
        candidates = [internal_path, f"squashfs-root/{internal_path}"]
        last_error: Exception | None = None
        for candidate in candidates:
            try:
                result = subprocess.run(
                    self._unsquashfs_command([
                        "-o", str(self._appimage_offset(image)), "-cat", str(image), candidate
                    ]),
                    capture_output=True,
                    timeout=self.timeout,
                    check=True,
                )
                return result.stdout
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
                last_error = exc
        if last_error:
            raise last_error
        raise OSError(f"Не удалось извлечь {internal_path}")

    def _appimage_offset(self, image: Path) -> int:
        image = image.resolve()
        if image in self._offset_cache:
            return self._offset_cache[image]
        command = [str(image), "--appimage-offset"]
        if os.environ.get("FLATPAK_ID"):
            command = ["flatpak-spawn", "--host", *command]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if result.returncode:
            diagnostic = (result.stderr or result.stdout or "").strip()
            raise RuntimeError(
                diagnostic or f"AppImage runtime не смог определить offset (код {result.returncode})"
            )
        try:
            offset = int(result.stdout.strip())
        except ValueError as exc:
            raise RuntimeError(
                f"AppImage runtime вернул некорректное смещение: {result.stdout.strip()!r}"
            ) from exc
        if offset < 0:
            raise RuntimeError(f"AppImage runtime вернул отрицательное смещение: {offset}")
        self._offset_cache[image] = offset
        return offset

    @staticmethod
    def _unsquashfs_command(arguments: list[str]) -> list[str]:
        # Flatpak uses the host's read-only extractor so metadata inspection does not
        # require granting the manager broad access to the host executable tree.
        if os.environ.get("FLATPAK_ID"):
            return ["flatpak-spawn", "--host", "unsquashfs", *arguments]
        return ["unsquashfs", *arguments]

    @staticmethod
    def _desktop_priority(path: str) -> tuple[int, int, str]:
        # The AppDir specification places the principal desktop file in the root.
        if "/" not in path.strip("/"):
            score = 0
        elif "/applications/" in f"/{path.lower()}":
            score = 1
        else:
            score = 2
        return score, len(path), path

    @staticmethod
    def _icon_priority(path: str) -> tuple[int, int, int]:
        lower = path.lower()
        resolution = 0
        match = re.search(r"/(\d{2,4})x\d{2,4}/", lower)
        if match:
            resolution = int(match.group(1))
        scalable = 1 if "/scalable/" in lower else 0
        extension = 1 if lower.endswith(".png") else 0
        return scalable, resolution, extension

    @staticmethod
    def _apply_appstream(metadata: AppImageMetadata, xml_bytes: bytes) -> None:
        root = ET.fromstring(xml_bytes)

        def local_name(node: ET.Element) -> str:
            return node.tag.rsplit("}", 1)[-1]

        root_name = local_name(root)
        component = root if root_name == "component" else next(
            (node for node in root.iter() if local_name(node) == "component"), None
        )

        def find_release_version(parent: ET.Element) -> str | None:
            for node in parent.iter():
                if local_name(node) == "release":
                    version = AppImageInspector._clean_version(node.get("version"))
                    if version:
                        return version
            return None

        # AppStream permits release data in a separate *.releases.xml file whose
        # root element is <releases>, not <component>.
        if root_name == "releases":
            if metadata.version == UNKNOWN_VERSION:
                metadata.version = find_release_version(root) or UNKNOWN_VERSION
            return
        if component is None:
            return

        def child_text(parent: ET.Element, name: str) -> str | None:
            node = next((item for item in parent if local_name(item) == name), None)
            return node.text.strip() if node is not None and node.text else None

        app_id = child_text(component, "id")
        if app_id:
            metadata.appstream_id = app_id
        name = child_text(component, "name")
        summary = child_text(component, "summary")
        if name and (not metadata.name or metadata.name == metadata.path.stem):
            metadata.name = name
        if summary and not metadata.comment:
            metadata.comment = summary
        description = next((node for node in component if local_name(node) == "description"), None)
        if description is not None and not metadata.description:
            parts = [part.strip() for part in description.itertext() if part.strip()]
            metadata.description = " ".join(parts)[:2000]
        categories_node = next((node for node in component if local_name(node) == "categories"), None)
        categories = []
        if categories_node is not None:
            categories = [
                child.text.strip()
                for child in categories_node
                if local_name(child) == "category" and child.text and child.text.strip()
            ]
        if categories and metadata.categories == "Utility;":
            metadata.categories = ";".join(categories) + ";"
        if metadata.version == UNKNOWN_VERSION:
            metadata.version = find_release_version(component) or UNKNOWN_VERSION
