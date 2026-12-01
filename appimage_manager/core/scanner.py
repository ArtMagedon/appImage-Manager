from __future__ import annotations

import copy
import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from .appimage import AppImageInspector, AppImageMetadata
from .config import Settings
from .desktop_entry import parse_desktop_text


@dataclass
class AppRecord:
    path: Path
    metadata: AppImageMetadata
    status: str  # configured, unlinked, problem
    desktop_path: Path | None = None
    desktop_matches: list[Path] = field(default_factory=list)
    desktop_values: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


class AppImageScanner:
    def __init__(self, inspector: AppImageInspector | None = None):
        self.inspector = inspector or AppImageInspector()
        self._metadata_cache: dict[str, tuple[int, int, int, AppImageMetadata]] = {}

    def scan(self, settings: Settings) -> list[AppRecord]:
        image_dir = Path(settings.appimage_dir).expanduser()
        desktop_dir = Path(settings.desktop_dir).expanduser()
        if not image_dir.is_dir():
            return []
        desktop_files = sorted(desktop_dir.glob("*.desktop")) if desktop_dir.is_dir() else []
        records: list[AppRecord] = []
        image_paths = sorted(
            (p for p in image_dir.iterdir() if p.is_file() and p.suffix.lower() == ".appimage"),
            key=lambda p: p.name.casefold(),
        )
        for appimage in image_paths:
            try:
                stat = appimage.stat()
                cache_key = str(appimage.resolve())
                cached = self._metadata_cache.get(cache_key)
                if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size and cached[2] == stat.st_mode:
                    metadata = cached[3]
                else:
                    metadata = self.inspector.inspect(appimage)
                    self._metadata_cache[cache_key] = (stat.st_mtime_ns, stat.st_size, stat.st_mode, metadata)
            except OSError:
                continue

            metadata = copy.copy(metadata)
            matches: list[tuple[Path, dict[str, str], list[str]]] = []
            for desktop_path in desktop_files:
                try:
                    text = desktop_path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                values, parse_errors = parse_desktop_text(text)
                if self._matches(appimage, values):
                    matches.append((desktop_path, values, parse_errors))

            errors: list[str] = []
            desktop_path: Path | None = None
            values: dict[str, str] = {}
            all_matches = [item[0] for item in matches]
            if matches:
                if settings.multiple_desktop_policy == "newest":
                    matches.sort(key=lambda item: item[0].stat().st_mtime_ns if item[0].exists() else 0, reverse=True)
                else:
                    matches.sort(key=lambda item: str(item[0]))
                desktop_path, values, parse_errors = matches[0]
                errors.extend(parse_errors)
                if len(matches) > 1 and settings.multiple_desktop_policy == "manual":
                    errors.append(f"Найдено несколько связанных .desktop-файлов: {len(matches)}")
                metadata.name = values.get("Name") or metadata.name
                metadata.comment = values.get("Comment") or metadata.comment
                metadata.categories = values.get("Categories") or metadata.categories
                errors.extend(self._validate_desktop(appimage, values, settings))
            elif settings.check_executable and not metadata.executable:
                errors.append("У AppImage отсутствует право на исполнение")

            if settings.check_executable and not metadata.executable and "У AppImage отсутствует право на исполнение" not in errors:
                errors.append("У AppImage отсутствует право на исполнение")

            if errors:
                status = "problem"
            elif desktop_path:
                status = "configured"
            else:
                status = "unlinked"
            records.append(AppRecord(
                path=appimage,
                metadata=metadata,
                status=status,
                desktop_path=desktop_path,
                desktop_matches=all_matches,
                desktop_values=values,
                errors=errors,
            ))
        return records

    @staticmethod
    def _matches(appimage: Path, values: dict[str, str]) -> bool:
        expected = str(appimage.resolve())
        associated = values.get("X-AppImage-Path", "").strip()
        if associated:
            try:
                if str(Path(associated).expanduser().resolve()) == expected:
                    return True
            except OSError:
                pass
        exec_value = values.get("Exec", "")
        try:
            tokens = shlex.split(exec_value)
        except ValueError:
            tokens = []
        for token in tokens:
            if token.startswith("/"):
                try:
                    if str(Path(token).expanduser().resolve()) == expected:
                        return True
                except OSError:
                    continue
        return False

    @staticmethod
    def _validate_desktop(appimage: Path, values: dict[str, str], settings: Settings) -> list[str]:
        errors: list[str] = []
        for field in settings.required_fields:
            if not values.get(field, "").strip():
                errors.append(f"Не заполнено обязательное поле: {field}")
        if values.get("Type", "") != "Application":
            errors.append("Type должен иметь значение Application")
        try:
            tokens = shlex.split(values.get("Exec", ""))
        except ValueError:
            tokens = []
        path_matches = any(
            token.startswith("/") and _same_path(token, appimage)
            for token in tokens
        )
        if not path_matches:
            errors.append("Exec не указывает на этот AppImage")
        icon = values.get("Icon", "").strip()
        if icon and not _icon_resolves(icon, settings):
            errors.append(f"Иконка не найдена: {icon}")
        return errors


def _same_path(value: str, appimage: Path) -> bool:
    if not value:
        return False
    try:
        return Path(value).expanduser().resolve() == appimage.resolve()
    except (OSError, RuntimeError):
        return False


def _icon_resolves(icon: str, settings: Settings) -> bool:
    path = Path(icon).expanduser()
    if path.is_absolute() or "/" in icon:
        return path.is_file()
    bases = [
        Path(settings.icons_dir).expanduser(),
        Path.home() / ".local/share/icons",
        Path.home() / ".local/share/pixmaps",
        Path("/usr/share/icons"),
        Path("/usr/share/pixmaps"),
    ]
    suffix = path.suffix.lower()
    candidates = [icon] if suffix in {".png", ".svg", ".xpm"} else [icon + ext for ext in (".png", ".svg", ".xpm")]
    for base in bases:
        for candidate in candidates:
            if (base / candidate).is_file() or any(base.glob(f"**/{candidate}")):
                return True
    return False
