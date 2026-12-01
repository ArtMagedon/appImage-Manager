# AppImage Manager

Приложение для GNOME на GTK4 и libadwaita. Проект написан на Python и предназначен для управления файлами AppImage и пользовательскими файлами запуска `.desktop`.

## Реализованные возможности

- Сканирование выбранной папки (без вложенных каталогов) на наличие файлов `.AppImage` / `.appimage`.
- Отслеживание изменений в папках AppImage и desktop-файлов с автоматическим обновлением списка.
- Группировка приложений по категориям **Настроенные**, **Не подключённые** и **Требуют внимания**.
- Отображение иконки приложения (или стандартной иконки исполняемого файла), названия, версии и категории на карточках с закруглёнными углами. Карточки раскрываются и показывают пути и дополнительные сведения.
- Анализ содержимого SquashFS AppImage с помощью `unsquashfs` без запуска упакованного приложения. Поиск внутреннего файла `.desktop`, метаданных AppStream и иконок.
- Версия считывается из `X-AppImage-Version` / `X-AppImage-Release` во встроенных desktop-файлах, а при их отсутствии — из релизов AppStream (`*.metainfo.xml`, `*.appdata.xml` и отдельных `*.releases.xml`). Поиск не использует имя файла и не запускает приложение. Если версия не упакована в метаданные, интерфейс показывает «Не определена». Версия доступна только для чтения.
- Создание или исправление файла `.desktop`. Редактор включает форму, выбор/импорт иконки и редактор исходного текста внизу. Изменения в исходном тексте и форме синхронизируются; неизвестные ключи, комментарии и другие группы desktop-файла по возможности сохраняются.
- Загрузка иконок по прямой HTTP/HTTPS-ссылке. Загруженное изображение проверяется, масштабируется с сохранением пропорций и сохраняется в заданной папке как PNG 256×256 пикселей (максимальный размер загрузки — 12 МБ).
- Копирование выбранных иконок в заданную папку и использование управляемой копии в файле `.desktop`.
- Создание резервной копии существующего desktop-файла перед перезаписью.
- Поддержка русского, английского и системного языка, а также системной, светлой и тёмной тем.
- Настройки включают пути к папкам, обязательные поля desktop-файла, автоматическое обновление, правила резервного копирования, проверку исполняемого бита, дополнительные технические сведения, политику дубликатов desktop-файлов и действие **Сбросить пути к значениям по умолчанию**.

## Важное поведение и ограничения

1. Папки по умолчанию:
   - AppImage: `~/Applications`
   - desktop-файлы: `~/.local/share/applications`
   - иконки: `~/.local/share/icons/hicolor`
2. Сканирование намеренно не рекурсивное. Папка desktop-файлов также проверяется напрямую, без обхода вложенных каталогов.
3. Форматы AppImage и внутренние метаданные различаются. В формате нет обязательного универсального поля версии приложения: спецификация AppImage определяет ключ `X-AppImage-Version` для desktop-файла, а AppStream может содержать версии в блоке `<releases>`, но оба источника не обязательны. Поэтому часть образов не содержит версии, и извлечь её без запуска приложения или обращения к внешнему каталогу невозможно. Если внутри образа нет этих метаданных или распознаваемой иконки, соответствующие поля придётся заполнить вручную. Некоторые разновидности AppImage, не содержащие файловую систему SquashFS, текущим анализатором на базе `unsquashfs` не поддерживаются.
4. Во время анализа AppImage не запускается. Программа читает список файлов SquashFS и извлекает только выбранные файлы метаданных и иконок.
5. Связь desktop-файла с AppImage определяется по `X-AppImage-Path` или абсолютному пути в `Exec`. Команда `Exec` должна указывать на выбранный AppImage.
6. Версия не редактируется. Она повторно считывается из AppImage и записывается в создаваемый desktop-файл как `X-AppImage-Version`.
7. Менеджер автоматически не удаляет устаревшие desktop-файлы. При обычном сканировании он также не удаляет AppImage или существующие desktop-файлы.
8. Desktop-файлы создаются в каталоге данных текущего пользователя, а не системно в `/usr/share/applications`.

## Требования для запуска

Для Ubuntu 24.04+ / Debian 13+:

```bash
sudo apt update
sudo apt install -y python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gdkpixbuf-2.0 squashfs-tools
```

`python3-gi` рекомендуется устанавливать из репозиториев дистрибутива. Установка PyGObject через `pip` для системного GTK-приложения не рекомендуется.

Запуск из каталога исходников:

```bash
./scripts/run-dev.sh
```

Или:

```bash
PYTHONPATH=. python3 -m appimage_manager
```

## Сборка пакета `.deb`

Установите инструменты для сборки:

```bash
sudo apt install -y dpkg-dev python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gdkpixbuf-2.0 squashfs-tools
```

Сборка:

```bash
./scripts/build-deb.sh
```

Пакет будет создан в `dist/appimage-manager_0.2.0_all.deb`.

Установка:

```bash
sudo apt install ./dist/appimage-manager_0.1.0_all.deb
```

## Сборка AppImage

Включённый сценарий сборки использует `appimage-builder` для упаковки Python, PyGObject, GTK4, libadwaita и `squashfs-tools` в AppDir. Сценарий рассчитан на x86_64 и использует пакеты Ubuntu 24.04 (Noble) в качестве базовой среды сборки. Для лучшей совместимости рекомендуется собирать и тестировать приложение в чистой среде Ubuntu 24.04.

Установите необходимые зависимости:

```bash
sudo apt update
sudo apt install -y python3-pip python3-setuptools patchelf desktop-file-utils \\
  libgdk-pixbuf-2.0-dev fakeroot strace fuse squashfs-tools
```

Установите актуальную версию appimage-builder для x86_64 (в официальной инструкции приведена ссылка на AppImage):

```bash
sudo wget -O /usr/local/bin/appimage-builder https://github.com/AppImageCrafters/appimage-builder/releases/download/v1.1.0/appimage-builder-1.1.0-x86_64.AppImage
sudo chmod +x /usr/local/bin/appimage-builder
```

Затем выполните сборку:

```bash
./scripts/build-appimage.sh
```

Готовый файл будет перемещён в `dist/AppImage-Manager-x86_64.AppImage`.

AppImage, включающие GTK и данные introspection, обычно получаются крупнее пакетов `.deb` и Flatpak. Перед распространением проверьте готовый образ в чистой настольной среде.

## Сборка Flatpak

Манифест Flatpak использует GNOME 51 runtime и SDK. Приложению предоставляется доступ к домашней папке пользователя, поскольку менеджеру нужно читать AppImage и записывать пользовательские desktop-файлы и иконки. Для извлечения метаданных используется `flatpak-spawn --host unsquashfs`, поэтому на хост-системе также должны быть установлены `squashfs-tools`:

```bash
sudo apt install -y squashfs-tools flatpak flatpak-builder
flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
```

Сборка локального пакета:

```bash
./scripts/build-flatpak.sh
```

Результат: `dist/AppImageManager.flatpak`. Установка:

```bash
flatpak install --user ./dist/AppImageManager.flatpak
```

Манифест Flatpak предоставляет доступ к `home`. Если AppImage хранятся за пределами домашней папки (например, в `/media`), предоставьте доступ к конкретному каталогу через Flatseal или `flatpak override`, вместо выдачи неограниченного доступа к файловой системе хоста.

## Тесты

Основные тесты не требуют графической сессии или GTK:

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

Само GTK-окно следует проверить в GNOME-среде с установленными GTK4 и libadwaita.

## Структура проекта

```text
appimage_manager/
  core/                 Настройки, анализ AppImage, парсер desktop-файлов, сканер, менеджер
  ui/                   Интерфейс GTK4/libadwaita
  i18n.py               Строки интерфейса на русском и английском
  __main__.py            Точка входа приложения
data/                    Desktop-файл, SVG-иконка, метаданные AppStream, сценарии запуска
packaging/deb/           Метаданные Debian-пакета
packaging/appimage/      Рецепт appimage-builder
packaging/flatpak/       Манифест Flatpak
scripts/                 Сценарии запуска и сборки пакетов
tests/                   Модульные тесты ядра
```

## Ссылки

- GTK и Python / PyGObject: https://www.gtk.org/docs/language-bindings/python
- API GNOME для Python: https://api.pygobject.gnome.org/
- Среды выполнения Flatpak: https://docs.flatpak.org/en/latest/available-runtimes.html
- Справочник по рецептам AppImage Builder: https://appimage-builder.readthedocs.io/en/latest/reference/recipe.html
