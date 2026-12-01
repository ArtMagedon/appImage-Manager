<!--
  AppImage Manager
  Project documentation
-->

<div align="center">
  <img src="https://raw.githubusercontent.com/ArtMagedon/appImage-Manager/main/data/org.mikosmart.AppImageManager.svg"
       alt="AppImage Manager logo" width="112" height="112">

  <h1>AppImage Manager</h1>

  <p>
    <strong>Управление AppImage-приложениями и интеграцией с рабочим столом Linux</strong>
  </p>

  <p>
    Поиск приложений · Анализ метаданных · Desktop-файлы · Иконки
  </p>

  <p>
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/tests.yml">
      <img src="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/tests.yml/badge.svg?branch=main"
           alt="Tests">
    </a>
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/release-all.yml">
      <img src="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/release-all.yml/badge.svg?branch=main"
           alt="Release all packages">
    </a>
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-deb.yml">
      <img src="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-deb.yml/badge.svg?branch=main"
           alt="Build DEB">
    </a>
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-flatpak.yml">
      <img src="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-flatpak.yml/badge.svg?branch=main"
           alt="Build Flatpak">
    </a>
    <a href="LICENSE">
      <img src="https://img.shields.io/github/license/ArtMagedon/appImage-Manager"
           alt="License">
    </a>
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"
         alt="Python 3.10+">
    <img src="https://img.shields.io/badge/GTK-4-4A86CF?logo=gnome&logoColor=white"
         alt="GTK 4">
    <img src="https://img.shields.io/badge/libadwaita-supported-3584E4?logo=gnome&logoColor=white"
         alt="libadwaita">
  </p>

  <p>
    <a href="https://github.com/ArtMagedon/appImage-Manager/releases">Релизы</a>
    ·
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/release-all.yml">Полный релиз</a>
    ·
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-appimage.yml">Собрать AppImage отдельно</a>
    ·
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-deb.yml">Собрать .deb</a>
    ·
    <a href="https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-flatpak.yml">Собрать Flatpak</a>
    ·
    <a href="LICENSE">Лицензия GPL-3.0-or-later</a>
  </p>
</div>

---

## О проекте

**AppImage Manager** — настольное приложение для GNOME, написанное на Python с использованием GTK 4 и libadwaita. Оно помогает находить AppImage-файлы, хранить их в одном месте и поддерживать корректную интеграцию приложений с рабочим столом.

Менеджер работает с пользовательскими файлами запуска `.desktop`, иконками и метаданными AppImage. При анализе образа приложение читает его файловую систему SquashFS и не запускает содержащуюся в нём программу.

## Возможности

| Возможность | Описание |
| --- | --- |
| **Поиск AppImage** | Сканирование выбранной папки и рекурсивный поиск файлов в доступных каталогах системы. |
| **Добавление приложений** | Импорт локального AppImage или добавление по прямой HTTP/HTTPS-ссылке. |
| **Хранение и обновление** | Перемещение приложения в выбранную папку, замена установленной версии с сохранением настроек интеграции. |
| **Desktop-интеграция** | Создание, редактирование и исправление пользовательских файлов `.desktop`. |
| **Иконки** | Извлечение иконок из AppImage, импорт с диска или загрузка по прямой ссылке. |
| **Метаданные** | Чтение версии из desktop-метаданных AppImage и AppStream, когда такая информация присутствует внутри образа. |
| **Контроль изменений** | Отслеживание изменений в папках приложений и desktop-файлов. |
| **Управление приложениями** | Категории настроенных, неподключённых и требующих внимания приложений; удаление в корзину или безвозвратно. |
| **Настройка интерфейса** | Русский и английский языки, светлая, тёмная и системная темы, акцентные цвета. |

### Как устроено управление

- Основная папка хранения по умолчанию — `~/Applications`.
- Desktop-файлы пользователя хранятся в `~/.local/share/applications`.
- Иконки по умолчанию размещаются в `~/.local/share/icons/hicolor`.
- При обновлении выбранный новый файл копируется на место текущего с атомарной заменой; исходный файл остаётся на месте.
- Перед перезаписью существующего desktop-файла может создаваться резервная копия.
- Удаление выполняется только по явной команде пользователя.

## Технологии

- **Python 3.10+**
- **GTK 4**
- **libadwaita**
- **PyGObject**
- **AppImage / SquashFS**
- **AppStream и Desktop Entry**

## Установка и запуск из исходников

Поддерживаемая среда разработки — Linux с GTK 4 и libadwaita. Команды ниже подходят для Ubuntu 24.04+ и Debian 13+.

### 1. Установите системные зависимости

```bash
sudo apt update
sudo apt install -y \
  python3 \
  python3-gi \
  gir1.2-gtk-4.0 \
  gir1.2-adw-1 \
  gir1.2-gdkpixbuf-2.0 \
  squashfs-tools
```

PyGObject рекомендуется устанавливать из репозитория дистрибутива вместе с системными GTK-библиотеками, а не через `pip`.

### 2. Склонируйте репозиторий

```bash
git clone https://github.com/ArtMagedon/appImage-Manager.git
cd appImage-Manager
```

### 3. Запустите приложение

```bash
./scripts/run-dev.sh
```

Альтернативный вариант:

```bash
PYTHONPATH=. python3 -m appimage_manager
```

## Сборка

Все сборочные сценарии находятся в каталоге `scripts/`. Готовые файлы помещаются в `dist/`.

### AppImage

Для локальной сборки требуется работающий **Docker Engine** или **Podman**. Сам сборщик запускается в контейнере — устанавливать `appimage-builder` на хостовую систему не нужно.

```bash
./scripts/build-appimage.sh
```

Результат:

```text
dist/AppImage-Manager-x86_64.AppImage
```

Сейчас рецепт сборки рассчитан на архитектуру **x86_64**. При локальной сборке версия берётся из `pyproject.toml`.

Для запуска готового AppImage в системе нужна поддержка FUSE 2. Если она недоступна, образ можно распаковать:

```bash
./dist/AppImage-Manager-x86_64.AppImage --appimage-extract
```

### Debian-пакет

```bash
./scripts/build-deb.sh
```

Результат для текущей версии проекта:

```text
dist/appimage-manager_0.2.0_all.deb
```

Установка:

```bash
sudo apt install ./dist/appimage-manager_0.2.0_all.deb
```

### Flatpak

Установите инструменты:

```bash
sudo apt install -y flatpak flatpak-builder squashfs-tools
flatpak remote-add --if-not-exists flathub \
  https://flathub.org/repo/flathub.flatpakrepo
```

Соберите пакет:

```bash
./scripts/build-flatpak.sh
```

Результат:

```text
dist/AppImageManager.flatpak
```

Установка:

```bash
flatpak install --user ./dist/AppImageManager.flatpak
```

Flatpak-манифест использует GNOME Runtime 51 и предоставляет приложению доступ к домашнему каталогу. Для доступа к AppImage, расположенным за его пределами, настройте разрешения через Flatseal или `flatpak override`.

## Автоматическая сборка и релизы

В GitHub Actions настроены отдельные сборки каждого формата и единый workflow для выпуска полного релиза.

**Проверки кода** запускаются автоматически при push в `main` и при создании pull request. Они компилируют Python-файлы и выполняют модульные тесты.

### Отдельные сборки

Каждый формат можно собрать независимо через **Actions → Run workflow**:

- [Build and Release AppImage](https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-appimage.yml) — AppImage для Linux x86_64.
- [Build Debian Package](https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-deb.yml) — Debian-пакет `.deb`.
- [Build Flatpak](https://github.com/ArtMagedon/appImage-Manager/actions/workflows/build-flatpak.yml) — переносимый Flatpak bundle.

Отдельные сборки выполняются на GitHub Runner, проверяют пакет и запуск приложения, а затем сохраняют результат в **Artifacts** соответствующего запуска. Для `.deb` и Flatpak артефакты хранятся 30 дней.

### Полный релиз

Для публикации всех форматов одновременно используй workflow [Release All Packages](https://github.com/ArtMagedon/appImage-Manager/actions/workflows/release-all.yml):

1. Открой **Actions → Release All Packages**.
2. Нажми **Run workflow** и выбери ветку `main`.
3. Дождись завершения трёх сборок и проверок.
4. После их успешного завершения GitHub автоматически создаст один Release с AppImage, `.deb` и Flatpak.

Все три файла собираются из одного коммита. Перед публикацией workflow проверяет наличие каждого файла и валидирует его SHA-256. В Release прикрепляются и сами пакеты, и соответствующие файлы контрольных сумм.

Используется полный SHA коммита в Git-теге вида `sha-<commit-sha>`; короткий SHA входит в имена файлов:

```text
AppImage-Manager-<short-sha>-x86_64.AppImage
appimage-manager_0.2.0+git.<short-sha>_all.deb
AppImageManager-<short-sha>-x86_64.flatpak
```

[Все опубликованные версии](https://github.com/ArtMagedon/appImage-Manager/releases).
## Тестирование

Для запуска модульных тестов установите системные GTK image bindings и выполните:

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

Проверка синтаксиса Python:

```bash
python3 -m compileall -q appimage_manager tests
```

## Ограничения

- Текущий анализатор извлекает метаданные и иконки из образов с файловой системой SquashFS. Другие варианты упаковки могут не поддерживаться.
- AppImage не обязан содержать сведения о версии. Если внутри образа нет `X-AppImage-Version`, `X-AppImage-Release` или подходящих метаданных AppStream, версия будет показана как неопределённая.
- Полный сканер пропускает недоступные каталоги и виртуальные файловые системы. В Flatpak область поиска дополнительно ограничена разрешениями песочницы.
- Сборка AppImage в CI и локальный сценарий сборки в настоящее время ориентированы на `x86_64`.

## Структура проекта

```text
appimage_manager/
├── core/                 # Работа с AppImage, настройками, файлами и сканированием
├── ui/                   # Интерфейс GTK 4 / libadwaita
├── i18n.py               # Локализация
└── __main__.py           # Точка входа

data/                     # Иконка, desktop-файл, AppStream и AppRun
packaging/
├── appimage/             # Рецепт AppImage Builder
├── deb/                  # Метаданные Debian-пакета
└── flatpak/              # Манифест Flatpak

scripts/                  # Запуск и сборка пакетов
tests/                    # Модульные тесты
.github/workflows/        # GitHub Actions
```

## Лицензия

Проект распространяется под лицензией **GNU General Public License v3.0 or later**. Подробности — в файле [LICENSE](LICENSE).
