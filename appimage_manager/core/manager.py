from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .appimage import AppImageInspector, UNKNOWN_VERSION
from .config import DESKTOP_REQUIRED_FIELDS, Settings
from .desktop_entry import DesktopDocument, desktop_exec_for_path, desktop_slug, exec_tokens, required_field_errors
from .scanner import AppRecord


FORM_FIELDS = [
    "Name", "GenericName", "Comment", "Exec", "Path", "Categories",
    "Keywords", "StartupWMClass", "MimeType",
]


class AppImageManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.inspector = AppImageInspector()

    def load_document(self, record: AppRecord) -> DesktopDocument:
        document: DesktopDocument | None = None
        values: dict[str, str] = {}
        if record.desktop_path and record.desktop_path.is_file():
            try:
                document = DesktopDocument.from_file(record.desktop_path)
                values, _ = document.values()
            except OSError:
                document = None

        if document is None:
            values = dict(record.metadata.internal_desktop)
            document = DesktopDocument.empty()

        values["Name"] = values.get("Name") or record.metadata.name
        values["Type"] = "Application"
        terminal_value = values.get("Terminal", "false").strip().lower()
        values["Terminal"] = terminal_value if terminal_value in {"true", "false"} else "false"
        # Ignore stale or application-internal commands such as "deckcraft %F".
        # The desktop entry must execute this AppImage directly, with no field codes.
        values["Exec"] = desktop_exec_for_path(record.path.expanduser().resolve())
        values["Comment"] = values.get("Comment") or record.metadata.comment
        values["Categories"] = values.get("Categories") or record.metadata.categories

        internal_icon = record.metadata.internal_desktop.get("Icon", "")
        current_icon = values.get("Icon", "")
        should_import_icon = bool(record.metadata.icon_internal_path) and (
            not record.desktop_path or not current_icon or current_icon == internal_icon
        )
        if should_import_icon:
            icon_path = self.import_internal_icon(record)
            if icon_path:
                values["Icon"] = str(icon_path)

        if record.metadata.description and not values.get("Comment"):
            values["Comment"] = record.metadata.description[:240]

        if not record.desktop_path:
            values["Type"] = "Application"
            values["X-AppImage-Path"] = str(record.path.resolve())
            if record.metadata.version != UNKNOWN_VERSION:
                values["X-AppImage-Version"] = record.metadata.version
            if record.metadata.appstream_id:
                values.setdefault("X-AppStream-Id", record.metadata.appstream_id)

        # Keep a selected embedded icon in the draft even when the original file
        # used an icon theme name that is only available inside the AppImage.
        updates = {key: str(value) for key, value in values.items() if value is not None and str(value) != ""}
        if updates:
            document.update(updates)
        return document

    def import_internal_icon(self, record: AppRecord) -> Path | None:
        internal = record.metadata.icon_internal_path
        if not internal:
            return None
        try:
            data = self.inspector.extract_icon(record.path, internal)
        except Exception:
            return None
        extension = Path(internal).suffix.lower()
        if extension not in {".png", ".svg", ".xpm"}:
            return None
        return self.store_icon_bytes(data, record.path, extension)

    def download_icon(self, url: str, appimage: Path) -> Path:
        """Download a remote image and store it as a normalized 256x256 PNG."""
        from .icons import download_and_store_icon

        target = self._icon_target(appimage, ".png")
        return download_and_store_icon(url, target)

    def store_icon_file(self, source: Path, appimage: Path) -> Path:
        if not source.is_file():
            raise FileNotFoundError(source)
        extension = source.suffix.lower()
        if extension not in {".png", ".svg", ".xpm"}:
            raise ValueError("Поддерживаются PNG, SVG и XPM")
        target = self._icon_target(appimage, extension)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return target

    def store_icon_bytes(self, data: bytes, appimage: Path, extension: str) -> Path:
        target = self._icon_target(appimage, extension)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def _icon_target(self, appimage: Path, extension: str) -> Path:
        icon_dir = Path(self.settings.icons_dir).expanduser()
        slug = desktop_slug(appimage.stem)
        identity = hashlib.sha256(str(appimage.resolve()).encode("utf-8")).hexdigest()[:8]
        if icon_dir.name == "hicolor":
            category_dir = "scalable/apps" if extension == ".svg" else "256x256/apps"
            icon_dir = icon_dir / category_dir
        return icon_dir / f"{slug}-{identity}{extension}"

    def desktop_target(self, record: AppRecord, values: dict[str, str]) -> Path:
        if record.desktop_path:
            return record.desktop_path
        desktop_dir = Path(self.settings.desktop_dir).expanduser()
        stem = record.metadata.desktop_id.removesuffix(".desktop") if record.metadata.desktop_id else ""
        if not stem:
            stem = desktop_slug(values.get("Name") or record.metadata.name or record.path.stem)
        base = desktop_dir / f"{desktop_slug(stem)}.desktop"
        if base.exists():
            # Keep unrelated desktop entries intact.
            suffix = desktop_slug(record.path.stem)
            base = desktop_dir / f"{desktop_slug(stem)}-{suffix}.desktop"
        return base

    def save(self, record: AppRecord, values: dict[str, str], raw_text: str, icon_source: Path | None = None) -> Path:
        image_path = record.path.expanduser().resolve()
        if not image_path.is_file():
            raise FileNotFoundError(f"AppImage не найден: {image_path}")

        document = DesktopDocument(raw_text)
        raw_values, parse_errors = document.values()
        if parse_errors:
            raise ValueError("Некорректный raw .desktop:\n" + "\n".join(parse_errors))

        terminal_value = raw_values.get("Terminal", "false").strip().lower()
        if terminal_value not in {"true", "false"}:
            raise ValueError("Поле Terminal должно иметь значение true или false")

        clean_values = {key: str(value).strip() for key, value in values.items() if value is not None}
        clean_values["Type"] = "Application"
        clean_values["X-AppImage-Path"] = str(image_path)
        clean_values["Terminal"] = terminal_value
        # Exec is application-managed and cannot be overridden by form/raw metadata.
        clean_values["Exec"] = desktop_exec_for_path(image_path)
        if icon_source:
            clean_values["Icon"] = str(self.store_icon_file(icon_source, image_path))
        elif clean_values.get("Icon"):
            icon_value = clean_values["Icon"]
            icon_path = Path(icon_value).expanduser()
            if icon_path.is_file() and icon_path.suffix.lower() in {".png", ".svg", ".xpm"}:
                # Store external icons in the configured icon directory, then reference the managed copy.
                configured = Path(self.settings.icons_dir).expanduser().resolve()
                try:
                    icon_path.resolve().relative_to(configured)
                except ValueError:
                    clean_values["Icon"] = str(self.store_icon_file(icon_path, image_path))

        errors = required_field_errors(clean_values, ("Name", "Exec", "Icon", "Terminal"))
        if errors:
            raise ValueError("\n".join(errors))
        tokens = exec_tokens(clean_values.get("Exec", ""))
        if not any(token.startswith("/") and Path(token).expanduser().resolve() == image_path for token in tokens):
            raise ValueError("Поле Exec должно указывать на выбранный AppImage")
        icon_value = clean_values.get("Icon", "").strip()
        if not icon_value:
            raise ValueError("Выберите иконку или заполните поле Icon")
        if (icon_value.startswith("/") or "/" in icon_value) and not Path(icon_value).expanduser().is_file():
            raise ValueError(f"Файл иконки не найден: {icon_value}")

        updates: dict[str, str | None] = {
            "Type": "Application",
            "X-AppImage-Path": str(image_path),
            "Exec": desktop_exec_for_path(image_path),
            "Terminal": terminal_value,
        }
        if record.metadata.version != UNKNOWN_VERSION:
            updates["X-AppImage-Version"] = record.metadata.version
        for key in FORM_FIELDS + ["Icon"]:
            if key in DESKTOP_REQUIRED_FIELDS or key in self.settings.desktop_fields:
                value = clean_values.get(key, "").strip()
                updates[key] = value or None
            else:
                # Remove disabled fields from existing desktop files as well.
                updates[key] = None

        # Application-manager metadata and custom raw keys are retained independently
        # from the selectable standard Desktop Entry fields.
        document.update(updates)
        final_values, final_errors = document.values()
        if final_errors:
            raise ValueError("\n".join(final_errors))
        errors = required_field_errors(final_values, ("Name", "Exec", "Icon", "Terminal"))
        if errors:
            raise ValueError("\n".join(errors))
        if final_values.get("Type") != "Application":
            raise ValueError("Type должен иметь значение Application")

        target = self.desktop_target(record, final_values)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and self.settings.backup_desktop:
            backup_dir = target.parent / ".appimage-manager-backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = backup_dir / f"{target.name}.{timestamp}.bak"
            shutil.copy2(target, backup)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(document.text, encoding="utf-8")
        os.chmod(temporary, 0o644)
        temporary.replace(target)
        # Refresh MIME associations when the optional desktop-file-utils package exists.
        updater = shutil.which("update-desktop-database")
        if updater:
            subprocess.run([updater, str(target.parent)], capture_output=True, timeout=8, check=False)
        icon_cache = shutil.which("gtk-update-icon-cache")
        icon_root = Path(self.settings.icons_dir).expanduser()
        if icon_cache and icon_root.name == "hicolor" and icon_root.is_dir():
            subprocess.run([icon_cache, "-f", "-t", str(icon_root)], capture_output=True, timeout=8, check=False)
        return target

    @staticmethod
    def set_executable(path: Path) -> None:
        mode = path.stat().st_mode
        path.chmod(mode | 0o111)
