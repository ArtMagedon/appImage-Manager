from __future__ import annotations

import filecmp
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


ProgressCallback = Callable[[float, str], None]
MAX_DOWNLOAD_BYTES = 4 * 1024**3
CHUNK_SIZE = 1024 * 1024


class AppImageTransfer:
    """Move local AppImages or download remote ones into the managed folder."""

    def __init__(self, destination: str | Path):
        self.destination = Path(destination).expanduser().resolve()

    def import_file(self, source: str | Path, progress: ProgressCallback | None = None) -> Path:
        selected_path = Path(source).expanduser()
        if selected_path.is_symlink():
            raise ValueError("Символические ссылки на AppImage нельзя перемещать")
        source_path = selected_path.resolve(strict=True)
        if not source_path.is_file():
            raise ValueError("Выбранный путь не является файлом")
        self._validate_appimage(source_path)

        self.destination.mkdir(parents=True, exist_ok=True)
        name = self._normalized_name(source_path.name)
        if source_path.parent == self.destination and source_path.name == name:
            self._make_executable(source_path)
            return source_path

        target = self.destination / name
        if target.exists():
            if target.is_file() and filecmp.cmp(source_path, target, shallow=False):
                source_path.unlink()
                return target
            target = self._unique_target(name)

        if source_path.parent == self.destination:
            source_path.rename(target)
            self._make_executable(target)
            return target

        temporary = self._temporary_path(target)
        try:
            total = source_path.stat().st_size
            copied = 0
            with source_path.open("rb") as source_stream, temporary.open("wb") as target_stream:
                while chunk := source_stream.read(CHUNK_SIZE):
                    target_stream.write(chunk)
                    copied += len(chunk)
                    if progress:
                        progress(copied / total if total else 1.0, f"move:{source_path.name}")
            shutil.copystat(source_path, temporary, follow_symlinks=True)
            self._make_executable(temporary)
            self._validate_appimage(temporary)
            os.replace(temporary, target)
            try:
                source_path.unlink()
            except OSError:
                target.unlink(missing_ok=True)
                raise
            if progress:
                progress(1.0, f"move:{target.name}")
            return target
        finally:
            temporary.unlink(missing_ok=True)

    def replace_file(
        self,
        source: str | Path,
        target: str | Path,
        progress: ProgressCallback | None = None,
    ) -> Path:
        """Atomically replace a managed AppImage with a validated local file.

        The selected source is copied, never moved. The existing target remains
        untouched until the complete replacement has passed validation.
        """
        selected_source = Path(source).expanduser()
        if selected_source.is_symlink():
            raise ValueError("Символические ссылки на AppImage нельзя использовать для обновления")
        source_path = selected_source.resolve(strict=True)
        if not source_path.is_file():
            raise ValueError("Выбранный путь не является файлом")

        selected_target = Path(target).expanduser()
        if selected_target.is_symlink():
            raise ValueError("Нельзя заменять AppImage, являющийся символической ссылкой")
        target_path = selected_target.resolve(strict=True)
        if not target_path.is_file():
            raise FileNotFoundError(f"Текущий AppImage не найден: {target_path}")
        if target_path.parent.resolve() != self.destination:
            raise ValueError("Обновлять можно только AppImage из управляемой папки")
        if source_path == target_path:
            raise ValueError("Выбранный файл уже является текущим AppImage")

        self._validate_appimage(source_path)
        temporary = self._temporary_path(target_path)
        try:
            total = source_path.stat().st_size
            copied = 0
            with source_path.open("rb") as input_stream, temporary.open("wb") as output_stream:
                while chunk := input_stream.read(CHUNK_SIZE):
                    output_stream.write(chunk)
                    copied += len(chunk)
                    if progress:
                        progress(copied / total if total else 1.0, f"replace:{source_path.name}")
                output_stream.flush()
                os.fsync(output_stream.fileno())

            self._make_executable(temporary)
            self._validate_appimage(temporary)
            os.replace(temporary, target_path)
            if progress:
                progress(1.0, f"replace:{target_path.name}")
            return target_path
        finally:
            temporary.unlink(missing_ok=True)

    def download(self, url: str, progress: ProgressCallback | None = None) -> Path:
        parsed = urlsplit(url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Укажите полный HTTP- или HTTPS-адрес AppImage")

        self.destination.mkdir(parents=True, exist_ok=True)
        request = Request(url.strip(), headers={"User-Agent": "AppImage-Manager/0.3"})
        with urlopen(request, timeout=30) as response:
            final_url = urlsplit(response.geturl())
            if final_url.scheme not in {"http", "https"}:
                raise ValueError("Сервер перенаправил запрос на неподдерживаемый адрес")
            length_header = response.headers.get("Content-Length")
            total = int(length_header) if length_header and length_header.isdigit() else 0
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("Размер AppImage превышает допустимые 4 ГБ")

            server_name = response.headers.get_filename() if hasattr(response.headers, "get_filename") else None
            name = self._normalized_name(server_name or Path(unquote(urlsplit(response.geturl()).path)).name)
            if name == ".AppImage":
                name = "Downloaded-AppImage.AppImage"
            target = self._unique_target(name)
            temporary = self._temporary_path(target)
            received = 0
            try:
                with temporary.open("wb") as output:
                    while chunk := response.read(CHUNK_SIZE):
                        received += len(chunk)
                        if received > MAX_DOWNLOAD_BYTES:
                            raise ValueError("Размер AppImage превышает допустимые 4 ГБ")
                        output.write(chunk)
                        if progress:
                            fraction = received / total if total else 0.0
                            progress(min(fraction, 1.0), f"download:{name}")
                self._validate_appimage(temporary)
                self._make_executable(temporary)
                os.replace(temporary, target)
                if progress:
                    progress(1.0, f"download:{name}")
                return target
            finally:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _validate_appimage(path: Path) -> None:
        with path.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                raise ValueError(f"Файл не является ELF AppImage: {path.name}")
        if path.stat().st_size < 4096:
            raise ValueError(f"Файл слишком мал для AppImage: {path.name}")

    @staticmethod
    def _make_executable(path: Path) -> None:
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    @staticmethod
    def _normalized_name(name: str) -> str:
        safe = Path(name).name.strip()
        if not safe:
            safe = "Imported-AppImage"
        if not safe.lower().endswith(".appimage"):
            safe += ".AppImage"
        return safe

    def _unique_target(self, name: str) -> Path:
        target = self.destination / name
        if not target.exists():
            return target
        index = 2
        while True:
            candidate = target.with_name(f"{target.stem} ({index}){target.suffix}")
            if not candidate.exists():
                return candidate
            index += 1

    def _temporary_path(self, target: Path) -> Path:
        descriptor, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".part", dir=self.destination)
        os.close(descriptor)
        return Path(name)
