from __future__ import annotations

from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


MAX_DOWNLOAD_BYTES = 12 * 1024 * 1024
MAX_IMAGE_DIMENSION = 8192
ICON_SIZE = 256


def fetch_icon_bytes(url: str) -> bytes:
    """Download an image from an HTTP(S) URL with a strict size limit."""
    url = url.strip()
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Укажите полный HTTP- или HTTPS-адрес изображения")

    request = Request(
        url,
        headers={
            "User-Agent": "AppImage-Manager/0.2.0",
            "Accept": "image/*, application/octet-stream;q=0.8",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            final_url = urlsplit(response.geturl())
            if final_url.scheme not in {"http", "https"} or not final_url.netloc:
                raise ValueError("Сервер перенаправил запрос на неподдерживаемый адрес")
            declared_size = response.headers.get("Content-Length")
            if declared_size:
                try:
                    if int(declared_size) > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Размер изображения превышает 12 МБ")
                except ValueError as exc:
                    if "превышает" in str(exc):
                        raise
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
    except HTTPError as exc:
        raise ValueError(f"Сервер вернул HTTP {exc.code}") from exc
    except URLError as exc:
        raise ValueError(f"Не удалось загрузить изображение: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ValueError("Истекло время ожидания загрузки изображения") from exc

    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("Размер изображения превышает 12 МБ")
    if not data:
        raise ValueError("Сервер вернул пустой файл")
    return data


def normalize_icon_png(data: bytes, target: Path) -> Path:
    """Decode an image with GdkPixbuf and save it as a centered 256x256 PNG."""
    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
    except (ImportError, ValueError) as exc:
        raise RuntimeError("Не удалось загрузить GdkPixbuf для обработки изображения") from exc

    loader = GdkPixbuf.PixbufLoader.new()
    try:
        loader.write(data)
        loader.close()
        source = loader.get_pixbuf()
    except Exception as exc:
        raise ValueError("Сервер вернул файл, который не удалось распознать как изображение") from exc

    if source is None:
        raise ValueError("Не удалось прочитать изображение")
    width, height = source.get_width(), source.get_height()
    if width <= 0 or height <= 0 or width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        raise ValueError("Недопустимый размер исходного изображения (максимум 8192×8192)")

    scale = min(ICON_SIZE / width, ICON_SIZE / height)
    scaled_width = max(1, round(width * scale))
    scaled_height = max(1, round(height * scale))
    scaled = source.scale_simple(
        scaled_width,
        scaled_height,
        GdkPixbuf.InterpType.BILINEAR,
    )
    if scaled is None:
        raise ValueError("Не удалось изменить размер изображения")

    canvas = GdkPixbuf.Pixbuf.new(
        GdkPixbuf.Colorspace.RGB,
        True,
        8,
        ICON_SIZE,
        ICON_SIZE,
    )
    canvas.fill(0x00000000)
    offset_x = (ICON_SIZE - scaled_width) // 2
    offset_y = (ICON_SIZE - scaled_height) // 2
    scaled.composite(
        canvas,
        offset_x,
        offset_y,
        scaled_width,
        scaled_height,
        float(offset_x),
        float(offset_y),
        1.0,
        1.0,
        GdkPixbuf.InterpType.BILINEAR,
        255,
    )

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    try:
        canvas.savev(str(temporary), "png", [], [])
        temporary.replace(target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return target


def download_and_store_icon(url: str, target: Path) -> Path:
    return normalize_icon_png(fetch_icon_bytes(url), target)
