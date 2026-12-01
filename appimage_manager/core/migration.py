from __future__ import annotations

import filecmp
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .config import Settings
from .desktop_entry import DesktopDocument, desktop_exec_for_path, exec_tokens


ProgressCallback = Callable[[float, str], None]


@dataclass
class MigrationSummary:
    appimages: int = 0
    icons: int = 0
    desktop_files: int = 0
    backups: int = 0
    warnings: list[str] = field(default_factory=list)


class StorageMigrator:
    """Moves AppImage Manager data when one of its configured storage paths changes."""

    _MANAGED_ICON = re.compile(r"-[0-9a-f]{8}\.(?:png|svg|xpm)$", re.IGNORECASE)

    def migrate(
        self,
        old: Settings,
        new: Settings,
        progress: ProgressCallback | None = None,
        persist: Callable[[], None] | None = None,
    ) -> MigrationSummary:
        old_images = self._path(old.appimage_dir)
        new_images = self._path(new.appimage_dir)
        old_desktops = self._path(old.desktop_dir)
        new_desktops = self._path(new.desktop_dir)
        old_icons = self._path(old.icons_dir)
        new_icons = self._path(new.icons_dir)

        move_images = old_images != new_images
        move_desktops = old_desktops != new_desktops
        move_icons = old_icons != new_icons
        if not (move_images or move_desktops or move_icons):
            if persist:
                persist()
            return MigrationSummary()

        for directory in (new_images, new_desktops, new_icons):
            directory.mkdir(parents=True, exist_ok=True)
            if not directory.is_dir():
                raise RuntimeError(f"Путь не является папкой: {directory}")

        image_sources = self._files_with_suffix(old_images, ".appimage")
        image_source_map = {self._path(path): path for path in image_sources}
        managed_desktops: list[tuple[Path, dict[str, str]]] = []
        desktop_sources = sorted(old_desktops.glob("*.desktop")) if old_desktops.is_dir() else []
        for desktop in desktop_sources:
            try:
                document = DesktopDocument.from_file(desktop)
                values, errors = document.values()
            except OSError:
                continue
            if errors:
                continue
            image_path = self._associated_image(values)
            resolved_image = self._path(image_path) if image_path else None
            marker = values.get("X-AppImage-Path", "").strip()
            is_managed = bool(marker) or (resolved_image is not None and resolved_image in image_source_map)
            if is_managed:
                managed_desktops.append((desktop, values))

        icon_sources: dict[Path, Path] = {}
        if move_icons and old_icons.is_dir():
            for icon in old_icons.rglob("*"):
                if icon.is_file() and self._MANAGED_ICON.search(icon.name):
                    icon_sources[self._path(icon)] = icon
            for _desktop, values in managed_desktops:
                icon_value = values.get("Icon", "").strip()
                if not icon_value:
                    continue
                icon_path = Path(icon_value).expanduser()
                if not icon_path.is_absolute() or not icon_path.is_file():
                    continue
                try:
                    icon_path.resolve().relative_to(old_icons)
                except ValueError:
                    continue
                icon_sources[self._path(icon_path)] = icon_path

        backup_root = old_desktops / ".appimage-manager-backups"
        backup_sources = (
            sorted(path for path in backup_root.rglob("*") if path.is_file())
            if move_desktops and backup_root.is_dir()
            else []
        )

        total = (
            (len(image_sources) if move_images else 0)
            + len(icon_sources)
            + len(managed_desktops)
            + len(backup_sources)
            + (len(managed_desktops) if new.backup_desktop else 0)
        )
        total = max(total, 1)
        completed = 0

        def report(message: str) -> None:
            nonlocal completed
            completed += 1
            if progress:
                progress(min(completed / total, 1.0), message)

        if progress:
            progress(0.0, "starting")

        copied: list[Path] = []
        staged: list[tuple[Path, Path]] = []
        committed: list[tuple[Path, bytes | None, int | None]] = []
        source_image_map: dict[Path, Path] = {}
        source_icon_map: dict[Path, Path] = {}
        warnings: list[str] = []
        summary = MigrationSummary(warnings=warnings)

        try:
            if move_images:
                for source in image_sources:
                    destination, created = self._copy_unique(source, new_images / source.name)
                    source_image_map[self._path(source)] = destination
                    if created:
                        copied.append(destination)
                    summary.appimages += 1
                    report(f"appimage:{source.name}")
            else:
                source_image_map = {self._path(path): path for path in image_sources}

            if move_icons:
                for source in icon_sources.values():
                    relative = source.resolve().relative_to(old_icons)
                    destination, created = self._copy_unique(source, new_icons / relative)
                    source_icon_map[self._path(source)] = destination
                    if created:
                        copied.append(destination)
                    summary.icons += 1
                    report(f"icon:{source.name}")

            if move_desktops:
                for source in backup_sources:
                    relative = source.relative_to(backup_root)
                    destination, created = self._copy_unique(
                        source, new_desktops / ".appimage-manager-backups" / relative
                    )
                    if created:
                        copied.append(destination)
                    summary.backups += 1
                    report(f"backup:{source.name}")

            if new.backup_desktop:
                backup_target_root = new_desktops / ".appimage-manager-backups"
                for source, _values in managed_desktops:
                    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                    backup_target = backup_target_root / f"{source.name}.{timestamp}.bak"
                    destination, created = self._copy_unique(source, backup_target)
                    if created:
                        copied.append(destination)
                    summary.backups += 1
                    report(f"backup:{destination.name}")

            desktop_rewrites: list[tuple[Path, Path, str]] = []
            for source, values in managed_desktops:
                document = DesktopDocument.from_file(source)
                image_path = self._associated_image(values)
                marker = values.get("X-AppImage-Path", "").strip()
                original_image = image_path or (Path(marker).expanduser() if marker else None)
                if original_image is None:
                    report(f"desktop:{source.name}")
                    continue
                resolved_image = self._path(original_image)
                destination_image = source_image_map.get(resolved_image, original_image)
                updates = {
                    "Exec": desktop_exec_for_path(destination_image),
                    "X-AppImage-Path": str(destination_image.resolve()),
                }

                icon_value = values.get("Icon", "").strip()
                if icon_value:
                    icon_path = Path(icon_value).expanduser()
                    mapped_icon = source_icon_map.get(self._path(icon_path)) if icon_path.is_absolute() else None
                    if mapped_icon:
                        updates["Icon"] = str(mapped_icon)

                document.update(updates)
                target = self._desktop_target(source, new_desktops) if move_desktops else source
                desktop_rewrites.append((source, target, document.text))
                summary.desktop_files += 1
                report(f"desktop:{source.name}")

            # Write all desktop changes to temporary files before replacing any original.
            for _source, target, text in desktop_rewrites:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target != _source and target.exists():
                    target = self._unique_name(target)
                temporary = target.with_name(f".{target.name}.migration-{os.getpid()}.tmp")
                temporary.write_text(text, encoding="utf-8")
                os.chmod(temporary, 0o644)
                staged.append((temporary, target))

            for temporary, target in staged:
                previous = target.read_bytes() if target.exists() else None
                previous_mode = target.stat().st_mode if target.exists() else None
                os.replace(temporary, target)
                committed.append((target, previous, previous_mode))

            # Persist new settings only after all destination files are ready.
            # If saving fails, the exception handler restores originals and removes copies.
            if persist:
                persist()

            # Source cleanup happens only after every destination is in place.
            if move_images:
                for source in image_sources:
                    self._remove_source(source, source_image_map.get(self._path(source)), warnings)
            if move_icons:
                for source in icon_sources.values():
                    self._remove_source(source, source_icon_map.get(self._path(source)), warnings)
            if move_desktops:
                for source, target, _text in desktop_rewrites:
                    if source != target:
                        self._remove_source(source, target, warnings)
                for source in backup_sources:
                    target = new_desktops / ".appimage-manager-backups" / source.relative_to(backup_root)
                    if source.exists() and source != target:
                        try:
                            source.unlink()
                        except OSError as exc:
                            warnings.append(f"{source}: {exc}")

        except Exception as exc:
            for target, previous, mode in reversed(committed):
                try:
                    if previous is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.write_bytes(previous)
                        if mode is not None:
                            target.chmod(mode)
                except OSError:
                    pass
            for temporary, _target in staged:
                temporary.unlink(missing_ok=True)
            for path in reversed(copied):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise RuntimeError(str(exc)) from exc

        if progress:
            progress(1.0, "done")
        return summary

    @staticmethod
    def _path(value: str | Path) -> Path:
        return Path(value).expanduser().resolve()

    @staticmethod
    def _files_with_suffix(directory: Path, suffix: str) -> list[Path]:
        if not directory.is_dir():
            return []
        return sorted(
            path for path in directory.iterdir()
            if path.is_file() and path.suffix.casefold() == suffix.casefold()
        )

    @staticmethod
    def _associated_image(values: dict[str, str]) -> Path | None:
        marker = values.get("X-AppImage-Path", "").strip()
        if marker:
            return Path(marker).expanduser()
        for token in exec_tokens(values.get("Exec", "")):
            if token.casefold().endswith(".appimage") and Path(token).is_absolute():
                return Path(token).expanduser()
        return None

    @staticmethod
    def _unique_name(destination: Path) -> Path:
        index = 2
        while True:
            candidate = destination.with_name(f"{destination.stem} ({index}){destination.suffix}")
            if not candidate.exists():
                return candidate
            index += 1

    def _copy_unique(self, source: Path, destination: Path) -> tuple[Path, bool]:
        if self._path(source) == self._path(destination):
            return destination, False
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            try:
                if destination.is_file() and filecmp.cmp(source, destination, shallow=False):
                    return destination, False
            except OSError:
                pass
            destination = self._unique_name(destination)
        shutil.copy2(source, destination)
        return destination, True

    def _desktop_target(self, source: Path, new_desktops: Path) -> Path:
        destination = new_desktops / source.name
        if self._path(source) == self._path(destination):
            return source
        if destination.exists():
            return self._unique_name(destination)
        return destination

    @staticmethod
    def _remove_source(source: Path, destination: Path | None, warnings: list[str]) -> None:
        if destination is None or source == destination or not source.exists():
            return
        try:
            source.unlink()
        except OSError as exc:
            warnings.append(f"{source}: {exc}")

