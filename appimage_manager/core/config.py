from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DESKTOP_REQUIRED_FIELDS = ("Type", "Name", "Exec", "Icon", "Terminal")
DESKTOP_OPTIONAL_FIELDS = (
    "GenericName",
    "Comment",
    "Path",
    "Categories",
    "Keywords",
    "StartupWMClass",
    "MimeType",
)


@dataclass
class Settings:
    appimage_dir: str = ""
    desktop_dir: str = ""
    icons_dir: str = ""
    language: str = "system"  # system, ru, en
    theme: str = "system"  # system, light, dark
    accent_color: str = "system"  # system or a Yaru accent key
    auto_refresh: bool = True
    backup_desktop: bool = True
    show_hidden_info: bool = False
    check_executable: bool = True
    desktop_fields: list[str] = field(default_factory=lambda: list(DESKTOP_OPTIONAL_FIELDS))
    multiple_desktop_policy: str = "manual"  # manual, newest

    @classmethod
    def defaults(cls) -> "Settings":
        home = Path.home()
        return cls(
            appimage_dir=str(home / "Applications"),
            desktop_dir=str(home / ".local/share/applications"),
            icons_dir=str(home / ".local/share/icons/hicolor"),
        )

    @classmethod
    def load(cls) -> "Settings":
        defaults = cls.defaults()
        config_path = settings_file()
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            return defaults
        if not isinstance(data, dict):
            return defaults
        valid = {key: value for key, value in data.items() if key in cls.__dataclass_fields__}
        try:
            result = cls(**{**asdict(defaults), **valid})
        except TypeError:
            return defaults
        if not isinstance(result.desktop_fields, list):
            result.desktop_fields = list(DESKTOP_OPTIONAL_FIELDS)
        else:
            result.desktop_fields = list(dict.fromkeys(
                key for key in result.desktop_fields
                if isinstance(key, str) and key in DESKTOP_OPTIONAL_FIELDS
            ))
        if result.language not in {"system", "ru", "en"}:
            result.language = "system"
        if result.theme not in {"system", "light", "dark"}:
            result.theme = "system"
        if result.accent_color not in {
            "system", "default", "bark", "sage", "olive", "viridian",
            "prussiangreen", "blue", "purple", "magenta", "red", "yellow", "wartybrown",
        }:
            result.accent_color = "system"
        if result.multiple_desktop_policy not in {"manual", "newest"}:
            result.multiple_desktop_policy = "manual"
        return result

    def save(self) -> None:
        path = settings_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(path)

    def reset_paths(self) -> None:
        defaults = self.defaults()
        self.appimage_dir = defaults.appimage_dir
        self.desktop_dir = defaults.desktop_dir
        self.icons_dir = defaults.icons_dir


def settings_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "appimage-manager" / "settings.json"
