from __future__ import annotations

import os
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class AppImageMetadata:
    path: Path
    name: str
    version: str = "—"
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
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError) as exc:
            metadata.inspection_note = f"Не удалось прочитать SquashFS: {exc}"
            return metadata

        desktop_paths = [p for p in listing if p.lower().endswith(".desktop") and "/mimeinfo/" not in p.lower()]
        desktop_paths.sort(key=self._desktop_priority)
        if desktop_paths:
            internal_path = desktop_paths[0]
            try:
                raw_desktop = self._read_file(path, internal_path).decode("utf-8", errors="replace")
                from .desktop_entry import parse_desktop_text
                values, _ = parse_desktop_text(raw_desktop)
                metadata.internal_desktop = values
                metadata.desktop_id = Path(internal_path).name
                metadata.name = values.get("Name", metadata.name)
                metadata.comment = values.get("Comment", "")
                metadata.categories = values.get("Categories", metadata.categories)
                metadata.version = values.get("X-AppImage-Version") or values.get("X-AppImage-Release") or metadata.version
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
                pass

        appstream_paths = [
            p for p in listing
            if p.lower().endswith((".metainfo.xml", ".appdata.xml"))
            or "/metainfo/" in p.lower() and p.lower().endswith(".xml")
        ]
        for appstream_path in appstream_paths[:12]:
            try:
                xml_bytes = self._read_file(path, appstream_path)
                self._apply_appstream(metadata, xml_bytes)
                if metadata.version != "—":
                    break
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ET.ParseError):
                continue

        icon_paths = [
            p for p in listing
            if p.lower().endswith((".png", ".svg", ".xpm"))
            and ("/icons/" in p.lower() or "/pixmaps/" in p.lower() or Path(p).name.lower() in {".diricon", "app.png"})
        ]
        desktop_stem = Path(metadata.desktop_id).stem.lower() if metadata.desktop_id else ""
        if desktop_stem:
            matched = [p for p in icon_paths if Path(p).stem.lower() in {desktop_stem, desktop_stem.replace(".desktop", "")}]
        else:
            matched = []
        if not matched:
            name_token = re.sub(r"[^a-z0-9]", "", metadata.name.lower())
            matched = [p for p in icon_paths if name_token and name_token in re.sub(r"[^a-z0-9]", "", Path(p).stem.lower())]
        if not matched and len(icon_paths) <= 8:
            matched = icon_paths
        matched.sort(key=self._icon_priority, reverse=True)
        metadata.icon_candidates = matched[:30]
        if metadata.icon_candidates:
            metadata.icon_internal_path = metadata.icon_candidates[0]
        return metadata

    def extract_icon(self, appimage: Path, internal_path: str) -> bytes:
        return self._read_file(appimage, internal_path)

    def _list_files(self, path: Path) -> list[str]:
        process = subprocess.run(
            self._unsquashfs_command(["-l", str(path)]),
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=True,
        )
        found: list[str] = []
        for line in process.stdout.splitlines():
            item = line.strip()
            if item.startswith("squashfs-root/"):
                found.append(item[len("squashfs-root/"):])
            elif item.startswith("./"):
                found.append(item[2:])
            elif item and "." in Path(item).name:
                found.append(item)
        return list(dict.fromkeys(found))

    def _read_file(self, image: Path, internal_path: str) -> bytes:
        candidates = [internal_path, f"squashfs-root/{internal_path}"]
        last_error: Exception | None = None
        for candidate in candidates:
            try:
                result = subprocess.run(
                    self._unsquashfs_command(["-cat", str(image), candidate]),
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


    @staticmethod
    def _unsquashfs_command(arguments: list[str]) -> list[str]:
        # Flatpak uses the host's read-only extractor so metadata inspection does not
        # require granting the manager broad access to the host executable tree.
        if os.environ.get("FLATPAK_ID"):
            return ["flatpak-spawn", "--host", "unsquashfs", *arguments]
        return ["unsquashfs", *arguments]

    @staticmethod
    def _desktop_priority(path: str) -> tuple[int, int, str]:
        lower = path.lower()
        score = 0 if "/applications/" in lower else 1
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

        component = root if local_name(root) == "component" else next(
            (node for node in root.iter() if local_name(node) == "component"), None
        )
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
        releases_node = next((node for node in component if local_name(node) == "releases"), None)
        releases = [child for child in releases_node if local_name(child) == "release"] if releases_node is not None else []
        if metadata.version == "—" and releases:
            version = releases[0].get("version")
            if version:
                metadata.version = version.strip()
