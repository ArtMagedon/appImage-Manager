"""Small diagnostic helper: python -m appimage_manager.cli [folder]."""
import sys
from pathlib import Path

from appimage_manager.core.appimage import AppImageInspector


def main() -> int:
    folder = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / "Applications"
    inspector = AppImageInspector()
    for path in sorted(folder.glob("*.AppImage")) + sorted(folder.glob("*.appimage")):
        try:
            item = inspector.inspect(path)
            print(f"{path.name}\t{item.name}\t{item.version}\t{item.inspection_note}")
        except OSError as exc:
            print(f"{path}: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
