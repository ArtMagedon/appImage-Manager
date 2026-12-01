from __future__ import annotations

import locale


STRINGS = {
    "app_title": {"ru": "Менеджер AppImage", "en": "AppImage Manager"},
    "overview": {"ru": "Приложения", "en": "Applications"},
    "settings": {"ru": "Настройки", "en": "Settings"},
    "configured": {"ru": "Настроенные", "en": "Configured"},
    "unlinked": {"ru": "Не подключённые", "en": "Not connected"},
    "problem": {"ru": "Требуют исправления", "en": "Needs attention"},
    "no_apps": {"ru": "AppImage не найдены", "en": "No AppImages found"},
    "choose_folder": {"ru": "Выбрать папку", "en": "Choose folder"},
    "scan_now": {"ru": "Обновить список", "en": "Refresh list"},
    "back": {"ru": "Назад", "en": "Back"},
    "save": {"ru": "Сохранить изменения", "en": "Save changes"},
    "save_and_connect": {"ru": "Создать .desktop", "en": "Create .desktop"},
    "general": {"ru": "Основное", "en": "General"},
    "appearance": {"ru": "Иконка и оформление", "en": "Icon & appearance"},
    "raw": {"ru": "Raw .desktop", "en": "Raw .desktop"},
    "name": {"ru": "Название", "en": "Name"},
    "generic_name": {"ru": "Общее название", "en": "Generic name"},
    "comment": {"ru": "Описание", "en": "Comment"},
    "exec": {"ru": "Команда запуска (Exec)", "en": "Launch command (Exec)"},
    "path": {"ru": "Рабочая папка (Path)", "en": "Working directory (Path)"},
    "categories": {"ru": "Категории (Categories)", "en": "Categories"},
    "keywords": {"ru": "Ключевые слова (через ;)", "en": "Keywords (separated by ;)"},
    "wm_class": {"ru": "StartupWMClass", "en": "StartupWMClass"},
    "mime": {"ru": "Типы файлов (MimeType)", "en": "File types (MimeType)"},
    "version": {"ru": "Версия из AppImage", "en": "Version from AppImage"},
    "image_file": {"ru": "Файл AppImage", "en": "AppImage file"},
    "desktop_file": {"ru": "Desktop-файл", "en": "Desktop file"},
    "choose_icon": {"ru": "Выбрать иконку", "en": "Choose icon"},
    "download_icon": {"ru": "Загрузить из интернета", "en": "Download from the internet"},
    "download": {"ru": "Загрузить", "en": "Download"},
    "icon_url_help": {"ru": "Вставьте прямую ссылку на изображение (HTTP или HTTPS). Иконка будет сохранена как PNG 256×256 пикселей.", "en": "Paste a direct image URL (HTTP or HTTPS). The icon will be saved as a 256×256 PNG."},
    "icon_url_required": {"ru": "Введите ссылку на изображение", "en": "Enter an image URL"},
    "downloading_icon": {"ru": "Загрузка и обработка иконки…", "en": "Downloading and processing icon…"},
    "icon_downloaded": {"ru": "Иконка загружена и сохранена в формате PNG 256×256", "en": "Icon downloaded and saved as a 256×256 PNG"},
    "extract_icon": {"ru": "Извлечь иконку из AppImage", "en": "Extract icon from AppImage"},
    "no_icon": {"ru": "Иконка не выбрана", "en": "No icon selected"},
    "icon_not_selected": {"ru": "Не выбрана иконка", "en": "No icon selected"},
    "raw_help": {"ru": "Изменения в raw-файле синхронизируются с формой. Неизвестные ключи и комментарии сохраняются.", "en": "Raw edits are synchronized with the form. Unknown keys and comments are preserved."},
    "validation": {"ru": "Проверка", "en": "Validation"},
    "valid": {"ru": "Ошибок не обнаружено", "en": "No validation errors"},
    "file_info": {"ru": "Информация об AppImage", "en": "AppImage information"},
    "size": {"ru": "Размер", "en": "Size"},
    "permissions": {"ru": "Права на исполнение", "en": "Executable permission"},
    "yes": {"ru": "Есть", "en": "Present"},
    "no": {"ru": "Нет", "en": "Missing"},
    "fix_permissions": {"ru": "Добавить право на исполнение", "en": "Make executable"},
    "required_fields": {"ru": "Обязательные поля .desktop", "en": "Required .desktop fields"},
    "appimage_folder": {"ru": "Папка с AppImage", "en": "AppImage folder"},
    "desktop_folder": {"ru": "Папка desktop-файлов", "en": "Desktop files folder"},
    "icons_folder": {"ru": "Папка иконок", "en": "Icons folder"},
    "reset_paths": {"ru": "Сбросить пути по умолчанию", "en": "Reset paths to defaults"},
    "language": {"ru": "Язык интерфейса", "en": "Interface language"},
    "theme": {"ru": "Тема оформления", "en": "Appearance"},
    "system": {"ru": "Системная", "en": "System"},
    "light": {"ru": "Светлая", "en": "Light"},
    "dark": {"ru": "Тёмная", "en": "Dark"},
    "russian": {"ru": "Русский", "en": "Russian"},
    "english": {"ru": "Английский", "en": "English"},
    "automatic_update": {"ru": "Автоматически обновлять список при изменении папок", "en": "Automatically refresh when folders change"},
    "backups": {"ru": "Создавать резервные копии перед изменением .desktop", "en": "Back up .desktop files before changing them"},
    "check_exec": {"ru": "Проверять право на исполнение AppImage", "en": "Check AppImage executable permission"},
    "hidden_info": {"ru": "Показывать дополнительные технические сведения", "en": "Show additional technical information"},
    "multi_policy": {"ru": "Если найдено несколько .desktop-файлов", "en": "When multiple .desktop files match"},
    "multi_manual": {"ru": "Считать конфликтом и требовать исправления", "en": "Treat as a conflict"},
    "multi_newest": {"ru": "Использовать самый новый файл", "en": "Use the newest file"},
    "save_settings": {"ru": "Сохранить настройки", "en": "Save settings"},
    "settings_saved": {"ru": "Настройки сохранены", "en": "Settings saved"},
    "saved": {"ru": "Изменения сохранены", "en": "Changes saved"},
    "missing_folder": {"ru": "Папка не существует или недоступна", "en": "Folder does not exist or is unavailable"},
    "unknown_version": {"ru": "Не определена", "en": "Unknown"},
    "search": {"ru": "Поиск приложений", "en": "Search applications"},
    "show_details": {"ru": "Подробности", "en": "Details"},
    "select_icon_first": {"ru": "Сначала выберите иконку", "en": "Select an icon first"},
    "unsupported_image": {"ru": "Неподдерживаемый формат изображения", "en": "Unsupported image format"},
    "app_metadata_note": {"ru": "Некоторые AppImage не содержат метаданных или встроенной иконки. В таком случае часть полей нужно заполнить вручную.", "en": "Some AppImages do not contain metadata or an embedded icon. Missing fields must then be completed manually."},
    "status_configured": {"ru": "Интеграция настроена", "en": "Integration configured"},
    "status_unlinked": {"ru": "Не подключено к меню приложений", "en": "Not integrated into the app menu"},
    "status_problem": {"ru": "Найдены проблемы", "en": "Problems detected"},
    "no_raw_file": {"ru": "Сначала сохраните приложение, чтобы создать .desktop-файл.", "en": "Save the application first to create its .desktop file."},
    "desktop_matches": {"ru": "Найденные связанные файлы", "en": "Matching desktop files"},
    "confirm_reset": {"ru": "Пути к папкам будут восстановлены. Другие настройки не изменятся.", "en": "Folder paths will be reset. Other settings will remain unchanged."},
}


def language_for(setting: str) -> str:
    if setting in {"ru", "en"}:
        return setting
    current = (locale.getlocale()[0] or "").lower()
    return "ru" if current.startswith("ru") else "en"


def translator(language: str):
    lang = language_for(language)
    def tr(key: str) -> str:
        return STRINGS.get(key, {}).get(lang, key)
    return tr
