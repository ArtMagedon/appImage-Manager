from appimage_manager.ui.window import AppImageManagerApplication


def main() -> int:
    app = AppImageManagerApplication()
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
