from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


SECTION = "[Desktop Entry]"


def unescape_desktop(value: str) -> str:
    replacements = {r"\s": " ", r"\n": "\n", r"\t": "\t", r"\r": "\r", r"\\": "\\"}
    out = value
    for source, target in replacements.items():
        out = out.replace(source, target)
    return out


def escape_desktop(value: str) -> str:
    return (
        value.replace("\\", r"\\")
        .replace("\n", r"\n")
        .replace("\t", r"\t")
        .replace("\r", r"\r")
    )


def parse_desktop_text(text: str) -> tuple[dict[str, str], list[str]]:
    values: dict[str, str] = {}
    errors: list[str] = []
    in_entry = False
    found_entry = False
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            in_entry = stripped == SECTION
            found_entry = found_entry or in_entry
            continue
        if not in_entry:
            continue
        if "=" not in line:
            errors.append(f"Строка {number}: ожидалось значение в формате ключ=значение")
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            errors.append(f"Строка {number}: пустое имя ключа")
            continue
        values[key] = unescape_desktop(value.strip())
    if not found_entry:
        errors.append("Не найдена секция [Desktop Entry]")
    return values, errors


@dataclass
class DesktopDocument:
    text: str

    @classmethod
    def empty(cls) -> "DesktopDocument":
        return cls("[Desktop Entry]\nType=Application\n")

    @classmethod
    def from_file(cls, path: Path) -> "DesktopDocument":
        return cls(path.read_text(encoding="utf-8", errors="replace"))

    def values(self) -> tuple[dict[str, str], list[str]]:
        return parse_desktop_text(self.text)

    def update(self, updates: dict[str, str | None]) -> None:
        """Update keys in-place, preserving comments, unknown keys and other sections."""
        lines = self.text.splitlines(keepends=True)
        if not any(line.strip() == SECTION for line in lines):
            if self.text and not self.text.endswith("\n"):
                self.text += "\n"
            self.text += SECTION + "\n"
            lines = self.text.splitlines(keepends=True)

        in_entry = False
        seen: set[str] = set()
        output: list[str] = []
        insertion_index: int | None = None

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                if in_entry and insertion_index is None:
                    insertion_index = len(output)
                in_entry = stripped == SECTION
                output.append(line)
                continue
            if in_entry and "=" in line and not stripped.startswith("#"):
                key = line.split("=", 1)[0].strip()
                if key in updates:
                    value = updates[key]
                    if key not in seen and value is not None:
                        output.append(f"{key}={escape_desktop(str(value))}\n")
                    seen.add(key)
                    continue
            output.append(line)

        if insertion_index is None:
            insertion_index = len(output)
        missing: list[str] = []
        for key, value in updates.items():
            if key not in seen and value is not None:
                missing.append(f"{key}={escape_desktop(str(value))}\n")
        # Insert new keys at the end of Desktop Entry, before a following group if one exists.
        if missing:
            in_entry = False
            insert_at = len(output)
            for index, line in enumerate(output):
                if line.strip() == SECTION:
                    in_entry = True
                    continue
                if in_entry and line.strip().startswith("[") and line.strip().endswith("]"):
                    insert_at = index
                    break
            output[insert_at:insert_at] = missing
        self.text = "".join(output)
        if not self.text.endswith("\n"):
            self.text += "\n"


def exec_tokens(exec_value: str) -> list[str]:
    try:
        # A literal percent is encoded as %% in the Desktop Entry Exec grammar.
        return [
            token.replace(chr(92) + "$", "$").replace(chr(92) + chr(96), chr(96)).replace("%%", "%")
            for token in shlex.split(exec_value, posix=True)
        ]
    except ValueError:
        return []


def desktop_exec_for_path(path: Path) -> str:
    """Return a fixed Exec command that launches only the selected AppImage."""
    raw = str(path)
    escaped = (
        raw.replace("%", "%%")
        .replace("\\", "\\\\")
        .replace(chr(34), "\\" + chr(34))
        .replace(chr(96), "\\" + chr(96))
        .replace("$", "\\$")
    )
    return chr(34) + escaped + chr(34)

def desktop_slug(value: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in value.strip())
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-") or "appimage"


def required_field_errors(values: dict[str, str], required: Iterable[str]) -> list[str]:
    errors: list[str] = []
    for key in required:
        if not values.get(key, "").strip():
            errors.append(f"Не заполнено обязательное поле: {key}")
    if values.get("Type", "Application") != "Application":
        errors.append("Поле Type должно иметь значение Application")
    return errors
