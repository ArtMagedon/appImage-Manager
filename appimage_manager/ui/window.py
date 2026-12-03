from __future__ import annotations

import copy
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from appimage_manager.core.appimage import AppImageMetadata
from appimage_manager.core.config import DESKTOP_OPTIONAL_FIELDS, DESKTOP_REQUIRED_FIELDS, Settings
from appimage_manager.core.desktop_entry import DesktopDocument, desktop_exec_for_path
from appimage_manager.core.manager import AppImageManager, FORM_FIELDS, default_desktop_filename
from appimage_manager.core.migration import MigrationSummary, StorageMigrator
from appimage_manager.core.scanner import AppImageScanner, AppRecord, ScanCancelled
from appimage_manager.core.transfer import AppImageTransfer
from appimage_manager.i18n import language_for, translator


CSS = b"""
.app-card {
  background: linear-gradient(155deg, alpha(@card_bg_color, 0.98), alpha(@card_bg_color, 0.78));
  border: 1px solid alpha(@borders, 0.72);
  border-radius: 18px;
  padding: 10px;
  box-shadow: 0 3px 12px alpha(black, 0.12);
}
.app-card:hover {
  border-color: alpha(@accent_color, 0.55);
  box-shadow: 0 6px 18px alpha(black, 0.17);
}
.card-title { font-weight: 700; font-size: 1.08em; }
.card-subtitle { color: alpha(@theme_fg_color, 0.70); font-size: 0.9em; }
.card-category { color: alpha(@theme_fg_color, 0.62); font-size: 0.82em; }
.section-title { font-size: 1.35em; font-weight: 750; margin-top: 18px; margin-bottom: 8px; }
.status-pill { border-radius: 999px; padding: 4px 9px; font-size: 0.78em; font-weight: 650; }
.status-configured { background: alpha(@success_bg_color, 0.9); color: @success_fg_color; }
.status-unlinked { background: alpha(@warning_bg_color, 0.85); color: @warning_fg_color; }
.status-problem { background: alpha(@error_bg_color, 0.85); color: @error_fg_color; }
.sidebar-rail { background: alpha(@card_bg_color, 0.72); border-right: 1px solid alpha(@borders, 0.75); padding: 8px 7px; }
.rail-button { min-width: 46px; min-height: 46px; border-radius: 13px; }
.form-section { padding: 16px; border-radius: 16px; background: alpha(@card_bg_color, 0.62); border: 1px solid alpha(@borders, 0.65); }
.raw-editor { font-family: monospace; font-size: 0.9em; }
.path-label { color: alpha(@theme_fg_color, 0.68); font-size: 0.86em; }
.validation-error { color: @error_color; }
.validation-ok { color: @success_color; }
.add-fab {
  min-width: 62px;
  min-height: 62px;
  border-radius: 999px;
  padding: 0;
  box-shadow: 0 5px 16px alpha(black, 0.24);
}
button.suggested-action {
  background-color: @accent_bg_color;
  color: @accent_fg_color;
}
button.suggested-action:hover {
  background-color: shade(@accent_bg_color, 0.92);
}
"""


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application):
        super().__init__(application=application, title="AppImage Manager")
        self.settings = Settings.load()
        self.tr = translator(self.settings.language)
        self.scanner = AppImageScanner()
        self.manager = AppImageManager(self.settings)
        self.records: list[AppRecord] = []
        self.current_record: AppRecord | None = None
        self.current_icon_source: Path | None = None
        self._syncing = False
        self._form_timeout = 0
        self._raw_timeout = 0
        self._scan_timeout = 0
        self._monitors: list[Gio.FileMonitor] = []
        self._scan_thread: threading.Thread | None = None
        self._scan_in_progress = False
        self._scan_pending = False
        self._search_text = ""
        self._field_entries: dict[str, Gtk.Entry] = {}
        self._status_label: Gtk.Label | None = None
        self._validation_label: Gtk.Label | None = None
        self._icon_preview: Gtk.Image | None = None
        self._icon_path_entry: Gtk.Entry | None = None
        self._desktop_filename_entry: Gtk.Entry | None = None
        self._desktop_filename_manual = False
        self._raw_buffer: Gtk.TextBuffer | None = None
        self._editor_content: Gtk.Box | None = None
        self._editor_scroller: Gtk.ScrolledWindow | None = None
        self._section_widgets: dict[str, Gtk.Widget] = {}
        self._appimage_info_labels: dict[str, Gtk.Label] = {}
        self._settings_widgets: dict[str, Gtk.Widget] = {}
        self._settings_return_to = "overview"
        self._switches: dict[str, Gtk.Switch] = {}
        self._settings_save_in_progress = False
        self._migration_window: Gtk.Window | None = None
        self._migration_label: Gtk.Label | None = None
        self._migration_progress: Gtk.ProgressBar | None = None
        self._migration_pulse_timeout = 0
        self._css_provider: Gtk.CssProvider | None = None
        self._task_progress_window: Gtk.Window | None = None
        self._task_progress_label: Gtk.Label | None = None
        self._task_progress_bar: Gtk.ProgressBar | None = None
        self._task_cancel_button: Gtk.Button | None = None
        self._task_pulse_timeout = 0
        self._full_scan_active = False
        self._full_scan_cancel_event: threading.Event | None = None
        self._scanner_results_box: Gtk.Box | None = None
        self._scanner_status: Gtk.Label | None = None
        self._scanner_paths: list[Path] = []

        self.set_default_size(1200, 820)
        self.set_size_request(760, 560)
        self._install_css()
        self._apply_theme()
        self._build_shell()
        self._build_overview()
        self._connect_monitors()
        GLib.idle_add(self.refresh_records)

    def _install_css(self) -> None:
        self._css_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(display, self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._apply_accent_color()

    def _apply_accent_color(self) -> None:
        palette = {
            "default": "#E95420", "bark": "#787859", "sage": "#657B69",
            "olive": "#4B8501", "viridian": "#03875B", "prussiangreen": "#308280",
            "blue": "#0073E5", "purple": "#7764D8", "magenta": "#B34CB3",
            "red": "#DA3450", "yellow": "#C88800", "wartybrown": "#B39169",
        }
        selected = self.settings.accent_color
        definitions = b""
        if selected in palette:
            color = palette[selected]
            # Keep readable text on the accent background, including yellow.
            rgb = tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
            luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
            foreground = "#202020" if luminance > 0.62 else "#FFFFFF"
            definitions = (
                f"@define-color accent_color {color};\n"
                f"@define-color accent_bg_color {color};\n"
                f"@define-color accent_fg_color {foreground};\n"
            ).encode("ascii")
        if self._css_provider:
            self._css_provider.load_from_data(definitions + CSS)

    def _apply_theme(self) -> None:
        manager = Adw.StyleManager.get_default()
        if self.settings.theme == "light":
            manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        elif self.settings.theme == "dark":
            manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            manager.set_color_scheme(Adw.ColorScheme.DEFAULT)
        self._apply_accent_color()

    def _build_shell(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        self.toolbar_view = Adw.ToolbarView()
        self.header_bar = Adw.HeaderBar()
        self.header_title = Gtk.Label(label=self.tr("overview"))
        self.header_title.add_css_class("title")
        self.header_bar.set_title_widget(self.header_title)
        self.header_view_button = Gtk.Button.new_from_icon_name("preferences-system-symbolic")
        self.header_view_button.set_tooltip_text(self.tr("settings"))
        self.header_view_button.connect("clicked", lambda *_: self.show_settings())
        self.header_bar.pack_end(self.header_view_button)
        self.toolbar_view.add_top_bar(self.header_bar)
        self.main_stack = Gtk.Stack()
        self.main_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.main_stack.set_transition_duration(240)
        self.toolbar_view.set_content(self.main_stack)
        overlay = Gtk.Overlay()
        overlay.set_child(self.toolbar_view)
        self.add_button = Gtk.Button.new_from_icon_name("list-add-symbolic")
        self.add_button.add_css_class("suggested-action")
        self.add_button.add_css_class("add-fab")
        self.add_button.set_tooltip_text(self.t("add_app"))
        self.add_button.set_halign(Gtk.Align.END)
        self.add_button.set_valign(Gtk.Align.END)
        self.add_button.set_margin_end(28)
        self.add_button.set_margin_bottom(28)
        self.add_button.connect("clicked", lambda *_: self._open_add_dialog())
        overlay.add_overlay(self.add_button)
        self.header_scan_button = Gtk.Button.new_from_icon_name("system-search-symbolic")
        self.header_scan_button.set_tooltip_text(self.t("scanner_button"))
        self.header_scan_button.connect("clicked", lambda *_: self.show_scanner())
        self.header_bar.pack_end(self.header_scan_button)
        self.toast_overlay.set_child(overlay)
        self.set_content(self.toast_overlay)

        key_controller = Gtk.EventControllerKey.new()
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_controller)

    def t(self, key: str) -> str:
        return self.tr(key)

    def toast(self, message: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(message))

    def _on_key_pressed(self, _controller, keyval: int, _keycode: int, _state) -> bool:
        if keyval != Gdk.KEY_Escape:
            return False
        if self.main_stack.get_visible_child_name() == "overview":
            return False
        self.show_overview()
        return True

    def _build_overview(self) -> None:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(24)
        page.set_margin_end(24)
        page.set_margin_top(18)
        page.set_margin_bottom(20)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        controls.set_margin_bottom(12)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(self.t("search"))
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", self._on_search_changed)
        controls.append(self.search_entry)
        refresh_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        self.refresh_button = refresh_button
        refresh_button.set_tooltip_text(self.t("scan_now"))
        refresh_button.connect("clicked", lambda *_: self.refresh_records())
        controls.append(refresh_button)
        page.append(controls)

        self.scan_status = Gtk.Label(label="")
        self.scan_status.set_xalign(0)
        self.scan_status.add_css_class("dim-label")
        self.scan_status.set_margin_bottom(8)
        page.append(self.scan_status)

        self.overview_scroll = Gtk.ScrolledWindow()
        self.overview_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.overview_scroll.set_vexpand(True)
        self.groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.overview_scroll.set_child(self.groups_box)
        page.append(self.overview_scroll)
        self.main_stack.add_named(page, "overview")
        self.main_stack.set_visible_child_name("overview")

    def _open_add_dialog(self) -> None:
        dialog = Gtk.Dialog()
        dialog.set_title(self.t("add_app_title"))
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.add_button(self.t("cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self.t("download_and_configure"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)

        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_margin_start(20)
        content.set_margin_end(20)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        description = Gtk.Label(label=self.t("add_app_description"))
        description.set_xalign(0)
        description.set_wrap(True)
        content.append(description)
        url_entry = Gtk.Entry()
        url_entry.set_placeholder_text("https://example.com/application.AppImage")
        url_entry.set_input_purpose(Gtk.InputPurpose.URL)
        url_entry.set_activates_default(True)
        content.append(url_entry)
        important = Gtk.Label(label=self.t("important_move_notice"))
        important.set_xalign(0)
        important.set_wrap(True)
        important.add_css_class("dim-label")
        content.append(important)
        choose = Gtk.Button(label=self.t("choose_appimage_file"))
        choose.set_halign(Gtk.Align.START)
        choose.connect("clicked", lambda *_: self._choose_appimage_for_import(dialog))
        content.append(choose)
        dialog.connect("response", self._on_add_app_response, url_entry)
        dialog.present()

    def _on_add_app_response(self, dialog: Gtk.Dialog, response: int, url_entry: Gtk.Entry) -> None:
        url = url_entry.get_text().strip()
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT:
            if not url:
                self.toast(self.t("appimage_url_required"))
                return
            self._start_appimage_import(url=url)

    def _choose_appimage_for_import(self, add_dialog: Gtk.Dialog) -> None:
        add_dialog.destroy()
        chooser = Gtk.FileChooserNative.new(
            self.t("choose_appimage_file"), self, Gtk.FileChooserAction.OPEN,
            self.t("choose_appimage_file"), self.t("cancel"),
        )
        file_filter = Gtk.FileFilter()
        file_filter.set_name("AppImage")
        file_filter.add_pattern("*.AppImage")
        file_filter.add_pattern("*.appimage")
        chooser.add_filter(file_filter)
        chooser.connect("response", self._on_appimage_file_chosen)
        chooser.show()

    def _choose_appimage_for_replacement(self) -> None:
        if not self.current_record:
            return
        chooser = Gtk.FileChooserNative.new(
            self.t("replace_appimage"), self, Gtk.FileChooserAction.OPEN,
            self.t("choose_appimage_file"), self.t("cancel"),
        )
        file_filter = Gtk.FileFilter()
        file_filter.set_name("AppImage")
        file_filter.add_pattern("*.AppImage")
        file_filter.add_pattern("*.appimage")
        chooser.add_filter(file_filter)
        chooser.connect("response", self._on_replacement_file_chosen)
        chooser.show()

    def _on_replacement_file_chosen(self, chooser: Gtk.FileChooserNative, response: int) -> None:
        source = None
        if response == Gtk.ResponseType.ACCEPT:
            selected = chooser.get_file()
            if selected and selected.get_path():
                source = Path(selected.get_path())
        chooser.destroy()
        if source:
            self._confirm_appimage_replacement(source)

    def _confirm_appimage_replacement(self, source: Path) -> None:
        record = self.current_record
        if not record:
            return
        dialog = Gtk.Dialog()
        dialog.set_title(self.t("replace_appimage"))
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.add_button(self.t("cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self.t("replace"), Gtk.ResponseType.ACCEPT)
        confirm_button = dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT)
        if confirm_button:
            confirm_button.add_css_class("destructive-action")
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_start(20)
        content.set_margin_end(20)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        warning = Gtk.Label(
            label=self.t("replace_appimage_confirmation").format(
                current=record.path.name,
                source=source.name,
            )
        )
        warning.set_xalign(0)
        warning.set_wrap(True)
        content.append(warning)

        def on_response(dlg: Gtk.Dialog, response: int) -> None:
            dlg.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self._start_appimage_replacement(source, record)

        dialog.connect("response", on_response)
        dialog.present()

    def _start_appimage_replacement(self, source: Path, record: AppRecord) -> None:
        if self._task_progress_window:
            return
        target = record.path
        self._show_task_progress(
            self.t("replace_appimage"),
            self.t("replace_starting"),
        )

        def report(fraction: float, message: str) -> None:
            GLib.idle_add(self._update_task_progress, fraction, message)

        def worker() -> None:
            metadata: AppImageMetadata | None = None
            error: str | None = None
            try:
                AppImageTransfer(self.settings.appimage_dir).replace_file(
                    source, target, progress=report
                )
                self.scanner.invalidate(target)
                try:
                    metadata = self.scanner.inspector.inspect(target)
                except Exception as exc:
                    metadata = AppImageMetadata(
                        path=target,
                        name=record.metadata.name,
                        version=record.metadata.version,
                        size_bytes=target.stat().st_size,
                        executable=os.access(target, os.X_OK),
                        inspection_note=str(exc),
                    )
                metadata.path = target
                metadata.executable = os.access(target, os.X_OK)
                # A linked desktop entry remains the source of the visible app name
                # and user-maintained descriptive fields.
                if record.desktop_path:
                    metadata.name = record.desktop_values.get("Name") or record.metadata.name or metadata.name
                    metadata.comment = record.desktop_values.get("Comment") or record.metadata.comment or metadata.comment
                    metadata.categories = record.desktop_values.get("Categories") or record.metadata.categories or metadata.categories
            except Exception as exc:
                error = str(exc)
            GLib.idle_add(self._finish_appimage_replacement, record, metadata, error)

        threading.Thread(target=worker, name="appimage-replace", daemon=True).start()

    def _finish_appimage_replacement(
        self,
        record: AppRecord,
        metadata: AppImageMetadata | None,
        error: str | None,
    ) -> bool:
        self._hide_task_progress()
        if error or metadata is None:
            self.toast(
                f"{self.t('replace_failed')}: "
                f"{self._localize_error(error or self.t('unknown_error'))}"
            )
            return GLib.SOURCE_REMOVE

        self.scanner.invalidate(record.path)
        record.metadata = metadata
        if self.current_record is record:
            values = {
                "version": self._display_version(metadata.version),
                "size": self._format_size(metadata.size_bytes),
                "permissions": self.t("yes") if metadata.executable else self.t("no"),
            }
            for key, value in values.items():
                label = self._appimage_info_labels.get(key)
                if label:
                    label.set_text(value)
        self._render_groups()
        self.toast(self.t("replace_completed"))
        return GLib.SOURCE_REMOVE

    def _on_appimage_file_chosen(self, chooser: Gtk.FileChooserNative, response: int) -> None:
        source = None
        if response == Gtk.ResponseType.ACCEPT:
            selected = chooser.get_file()
            if selected and selected.get_path():
                source = Path(selected.get_path())
        chooser.destroy()
        if source:
            self._start_appimage_import(source=source)

    def _start_appimage_import(self, source: Path | None = None, url: str | None = None) -> None:
        if self._task_progress_window:
            return
        self._show_task_progress(
            self.t("moving_appimage"),
            self.t("preparing_import"),
        )

        def report(fraction: float, message: str) -> None:
            GLib.idle_add(self._update_task_progress, fraction, message)

        def worker() -> None:
            destination: Path | None = None
            record: AppRecord | None = None
            error: str | None = None
            try:
                transfer = AppImageTransfer(self.settings.appimage_dir)
                if url:
                    destination = transfer.download(url, progress=report)
                elif source:
                    destination = transfer.import_file(source, progress=report)
                else:
                    raise ValueError(self.t("select_appimage_first"))
                try:
                    metadata = self.scanner.inspector.inspect(destination)
                except Exception as exc:
                    metadata = AppImageMetadata(
                        path=destination,
                        name=destination.stem,
                        size_bytes=destination.stat().st_size,
                        executable=os.access(destination, os.X_OK),
                        inspection_note=str(exc),
                    )
                record = AppRecord(path=destination, metadata=metadata, status="unlinked")
            except Exception as exc:
                error = str(exc)
            GLib.idle_add(self._finish_appimage_import, destination, record, error)

        threading.Thread(target=worker, name="appimage-import", daemon=True).start()

    def _finish_appimage_import(
        self,
        destination: Path | None,
        record: AppRecord | None,
        error: str | None,
    ) -> bool:
        self._hide_task_progress()
        if error or not destination or not record:
            self.toast(f"{self.t('import_failed')}: {self._localize_error(error or self.t('unknown_error'))}")
            return GLib.SOURCE_REMOVE
        self.show_overview()
        self.refresh_records()
        self.toast(f"{self.t('import_moved')}: {destination}")
        self.open_editor(record)
        return GLib.SOURCE_REMOVE

    def _show_task_progress(self, title: str, message: str, on_cancel=None) -> None:
        window = Gtk.Window(title=title)
        window.set_transient_for(self)
        window.set_modal(True)
        window.set_deletable(False)
        window.set_resizable(False)
        window.set_default_size(460, 140)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        content.set_margin_start(24)
        content.set_margin_end(24)
        content.set_margin_top(22)
        content.set_margin_bottom(22)
        label = Gtk.Label(label=message)
        label.set_xalign(0)
        label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        progress = Gtk.ProgressBar()
        progress.set_show_text(True)
        progress.set_pulse_step(0.035)
        content.append(label)
        content.append(progress)
        self._task_cancel_button = None
        if on_cancel:
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            actions.set_halign(Gtk.Align.END)
            cancel = Gtk.Button(label=self.t("cancel_scan"))
            cancel.add_css_class("destructive-action")
            cancel.connect("clicked", on_cancel)
            actions.append(cancel)
            content.append(actions)
            self._task_cancel_button = cancel
        window.set_child(content)
        self._task_progress_window = window
        self._task_progress_label = label
        self._task_progress_bar = progress
        self._task_pulse_timeout = GLib.timeout_add(100, self._pulse_task_progress)
        window.present()

    def _pulse_task_progress(self) -> bool:
        if not self._task_progress_bar:
            self._task_pulse_timeout = 0
            return GLib.SOURCE_REMOVE
        self._task_progress_bar.pulse()
        return GLib.SOURCE_CONTINUE

    def _update_task_progress(self, fraction: float, message: str) -> bool:
        if message.startswith("scan:") and self._full_scan_cancel_event and self._full_scan_cancel_event.is_set():
            return GLib.SOURCE_REMOVE
        if self._task_progress_bar and fraction > 0:
            self._task_progress_bar.set_fraction(min(1.0, fraction))
            self._task_progress_bar.set_text(f"{int(min(1.0, fraction) * 100)}%")
        if self._task_progress_label:
            kind, _, detail = message.partition(":")
            if kind == "move":
                title = self.t("moving_file")
            elif kind == "download":
                title = self.t("downloading_appimage")
            elif kind == "replace":
                title = self.t("replacing_appimage")
            elif kind == "scan":
                title = self.t("scanning_location")
            else:
                title = self.t("preparing_import")
            self._task_progress_label.set_text(f"{title}: {detail}" if detail else title)
        return GLib.SOURCE_REMOVE

    def _hide_task_progress(self) -> None:
        if self._task_pulse_timeout:
            GLib.source_remove(self._task_pulse_timeout)
            self._task_pulse_timeout = 0
        if self._task_progress_window:
            self._task_progress_window.destroy()
        self._task_progress_window = None
        self._task_progress_label = None
        self._task_progress_bar = None
        self._task_cancel_button = None

    def show_scanner(self) -> None:
        self._settings_return_to = "overview"
        self.header_title.set_text(self.t("scanner_title"))
        self.header_view_button.set_visible(False)
        self.header_scan_button.set_visible(False)
        self.add_button.set_visible(False)
        old = self.main_stack.get_child_by_name("scanner")
        if old:
            self.main_stack.remove(old)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.set_margin_start(26)
        page.set_margin_end(26)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        back = Gtk.Button(label=self.t("back"))
        back.set_icon_name("go-previous-symbolic")
        back.set_halign(Gtk.Align.START)
        back.connect("clicked", lambda *_: self.show_overview())
        page.append(back)
        description = Gtk.Label(label=self.t("scanner_description").format(folder=self.settings.appimage_dir))
        description.set_xalign(0)
        description.set_wrap(True)
        description.add_css_class("dim-label")
        page.append(description)
        scan_button = Gtk.Button(label=self.t("start_scan"))
        scan_button.set_icon_name("system-search-symbolic")
        scan_button.add_css_class("suggested-action")
        scan_button.set_halign(Gtk.Align.START)
        scan_button.connect("clicked", self._start_full_scan)
        page.append(scan_button)
        self._scanner_status = Gtk.Label(label="")
        self._scanner_status.set_xalign(0)
        page.append(self._scanner_status)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        self._scanner_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        scroll.set_child(self._scanner_results_box)
        page.append(scroll)
        self.main_stack.add_named(page, "scanner")
        self.main_stack.set_visible_child_name("scanner")

    def _start_full_scan(self, *_args) -> None:
        if self._full_scan_active:
            return
        self._full_scan_active = True
        self._scanner_paths = []
        cancel_event = threading.Event()
        self._full_scan_cancel_event = cancel_event
        self._show_task_progress(
            self.t("scanner_title"),
            self.t("scan_in_progress"),
            on_cancel=self._cancel_full_scan,
        )
        last_update = 0.0

        def report(directory: str) -> None:
            nonlocal last_update
            now = time.monotonic()
            if now - last_update >= 0.35:
                last_update = now
                GLib.idle_add(self._update_task_progress, 0.0, f"scan:{directory}")

        def worker() -> None:
            error = None
            paths: list[Path] = []
            try:
                paths = self.scanner.discover_appimages(
                    exclude_dir=self.settings.appimage_dir,
                    root="/",
                    progress=report,
                    cancel_event=cancel_event,
                )
            except ScanCancelled:
                paths = []
            except Exception as exc:
                error = str(exc)
            GLib.idle_add(
                self._finish_full_scan,
                paths,
                error,
                cancel_event.is_set(),
            )

        threading.Thread(target=worker, name="appimage-full-scan", daemon=True).start()

    def _cancel_full_scan(self, *_args) -> None:
        if not self._full_scan_active or not self._full_scan_cancel_event:
            return
        self._full_scan_cancel_event.set()
        if self._task_cancel_button:
            self._task_cancel_button.set_sensitive(False)
            self._task_cancel_button.set_label(self.t("scan_stopping"))
        if self._task_progress_label:
            self._task_progress_label.set_text(self.t("scan_stopping"))

    def _finish_full_scan(
        self,
        paths: list[Path],
        error: str | None,
        cancelled: bool = False,
    ) -> bool:
        if self._full_scan_cancel_event and self._full_scan_cancel_event.is_set():
            cancelled = True
        self._full_scan_active = False
        self._full_scan_cancel_event = None
        self._hide_task_progress()
        if cancelled:
            self._scanner_paths = []
            self._render_scanner_results()
            if self._scanner_status:
                self._scanner_status.set_text(self.t("scan_cancelled"))
            return GLib.SOURCE_REMOVE
        if error:
            if self._scanner_status:
                self._scanner_status.set_text(f"{self.t('scan_failed')}: {self._localize_error(error)}")
            return GLib.SOURCE_REMOVE
        self._scanner_paths = paths
        self._render_scanner_results()
        if self._scanner_status:
            self._scanner_status.set_text(
                self.t("scan_results").format(count=len(paths))
                if paths else self.t("scan_no_results")
            )
        return GLib.SOURCE_REMOVE

    def _render_scanner_results(self) -> None:
        if not self._scanner_results_box:
            return
        while child := self._scanner_results_box.get_first_child():
            self._scanner_results_box.remove(child)
        for path in self._scanner_paths:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("form-section")
            icon = Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
            icon.set_pixel_size(36)
            row.append(icon)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            info.set_hexpand(True)
            title = Gtk.Label(label=path.name)
            title.set_xalign(0)
            title.add_css_class("heading")
            title.set_ellipsize(Pango.EllipsizeMode.END)
            location = Gtk.Label(label=str(path))
            location.set_xalign(0)
            location.set_wrap(True)
            location.add_css_class("path-label")
            info.append(title)
            info.append(location)
            row.append(info)
            add = Gtk.Button(label=self.t("move_and_configure"))
            add.add_css_class("suggested-action")
            add.set_valign(Gtk.Align.CENTER)
            add.connect("clicked", lambda *_args, source=path: self._start_appimage_import(source=source))
            row.append(add)
            self._scanner_results_box.append(row)

    def refresh_records(self, *_args) -> bool:
        if self._scan_in_progress:
            self._scan_pending = True
            return GLib.SOURCE_REMOVE
        image_dir = Path(self.settings.appimage_dir).expanduser()
        if not image_dir.is_dir():
            self.records = []
            self._render_groups()
            self.scan_status.set_text(f"{self.t('appimage_folder')}: {self.t('missing_folder')} — {image_dir}")
            return GLib.SOURCE_REMOVE
        self._scan_in_progress = True
        self.scan_status.set_text("Сканирование…" if language_for(self.settings.language) == "ru" else "Scanning…")

        def worker() -> None:
            try:
                records = self.scanner.scan(self.settings)
                # Extract card icons away from the GTK thread so large AppImages do
                # not freeze the window while the overview is being refreshed.
                manager = AppImageManager(self.settings)
                for record in records:
                    internal_icon = record.metadata.internal_desktop.get("Icon", "")
                    current_icon = record.desktop_values.get("Icon", "")
                    needs_embedded_icon = bool(record.metadata.icon_internal_path) and (
                        not record.desktop_path or not current_icon or current_icon == internal_icon
                    )
                    if needs_embedded_icon:
                        try:
                            icon_path = manager.import_internal_icon(record)
                            if icon_path:
                                record.desktop_values["Icon"] = str(icon_path)
                        except Exception:
                            pass
                error = None
            except Exception as exc:  # Keep the window alive if one malformed file breaks a scan.
                records, error = [], str(exc)
            GLib.idle_add(self._finish_scan, records, error)

        self._scan_thread = threading.Thread(target=worker, daemon=True)
        self._scan_thread.start()
        return GLib.SOURCE_REMOVE

    def _finish_scan(self, records: list[AppRecord], error: str | None) -> bool:
        self._scan_in_progress = False
        if error:
            self.scan_status.set_text(error)
        else:
            self.records = records
            configured = sum(record.status == "configured" for record in records)
            unlinked = sum(record.status == "unlinked" for record in records)
            problem = sum(record.status == "problem" for record in records)
            self.scan_status.set_text(f"{len(records)} AppImage  ·  {configured}  /  {unlinked}  /  {problem}")
            self._render_groups()
            self._connect_monitors()
        if self._scan_pending:
            self._scan_pending = False
            GLib.idle_add(self.refresh_records)
        return GLib.SOURCE_REMOVE

    def _render_groups(self) -> None:
        while child := self.groups_box.get_first_child():
            self.groups_box.remove(child)
        buckets = [
            ("configured", self.t("configured")),
            ("unlinked", self.t("unlinked")),
            ("problem", self.t("problem")),
        ]
        shown_total = 0
        for status, title in buckets:
            group_records = [r for r in self.records if r.status == status and self._record_matches_search(r)]
            if not group_records:
                continue
            shown_total += len(group_records)
            title_label = Gtk.Label(label=f"{title}  ·  {len(group_records)}")
            title_label.set_xalign(0)
            title_label.add_css_class("section-title")
            self.groups_box.append(title_label)
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            # Cards must keep their own natural height; homogeneous FlowBox rows
            # otherwise resize every card when one card reveals its details.
            flow.set_homogeneous(False)
            flow.set_min_children_per_line(1)
            flow.set_max_children_per_line(3)
            flow.set_row_spacing(12)
            flow.set_column_spacing(12)
            for record in group_records:
                flow.append(self._make_app_card(record))
            self.groups_box.append(flow)
        if shown_total == 0:
            message = self.t("no_apps") if not self.records else ("Ничего не найдено" if language_for(self.settings.language) == "ru" else "No matching applications")
            empty = Adw.StatusPage()
            empty.set_icon_name("application-x-executable-symbolic")
            empty.set_title(message)
            empty.set_description(f"{self.t('appimage_folder')}: {self.settings.appimage_dir}")
            self.groups_box.append(empty)

    def _record_matches_search(self, record: AppRecord) -> bool:
        query = self._search_text.casefold().strip()
        if not query:
            return True
        values = [record.metadata.name, record.metadata.version, str(record.path), record.metadata.categories]
        if record.desktop_path:
            values.append(str(record.desktop_path))
        return query in " ".join(values).casefold()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_text = entry.get_text()
        self._render_groups()

    def _make_app_card(self, record: AppRecord) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        card.set_valign(Gtk.Align.START)
        card.add_css_class("app-card")
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
        top.set_valign(Gtk.Align.CENTER)
        icon = self._image_for_record(record, 52)
        top.append(icon)

        text_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        text_column.set_hexpand(True)
        name = Gtk.Label(label=record.metadata.name or record.path.stem)
        name.set_xalign(0)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.add_css_class("card-title")
        line2 = Gtk.Label(label=self._display_version(record.metadata.version))
        line2.set_xalign(0)
        line2.add_css_class("card-subtitle")
        internal_categories = self._format_categories(record.metadata.categories)
        category = Gtk.Label(label=internal_categories)
        category.set_xalign(0)
        category.set_ellipsize(Pango.EllipsizeMode.END)
        category.add_css_class("card-category")
        text_column.append(name)
        text_column.append(line2)
        text_column.append(category)
        top.append(text_column)
        open_button = Gtk.Button()
        open_button.set_child(top)
        open_button.add_css_class("flat")
        open_button.set_hexpand(True)
        open_button.set_halign(Gtk.Align.FILL)
        open_button.connect("clicked", lambda *_args, item=record: self.open_editor(item))
        card.append(open_button)

        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pill = Gtk.Label(label=self._status_text(record.status))
        pill.add_css_class("status-pill")
        pill.add_css_class(f"status-{record.status}")
        bottom.append(pill)
        launch_button = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
        launch_button.set_tooltip_text(self.t("launch"))
        launch_button.add_css_class("suggested-action")
        launch_button.add_css_class("flat")
        launch_button.set_valign(Gtk.Align.CENTER)
        launch_button.connect("clicked", lambda *_args, item=record: self._launch_appimage(item))
        bottom.append(launch_button)
        bottom_spacer = Gtk.Box()
        bottom_spacer.set_hexpand(True)
        bottom.append(bottom_spacer)
        expander = Gtk.ToggleButton.new()
        expander.set_child(Gtk.Image.new_from_icon_name("pan-down-symbolic"))
        expander.set_tooltip_text(self.t("show_details"))
        expander.add_css_class("flat")
        bottom.append(expander)
        card.append(bottom)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        details.set_margin_top(4)
        details.set_margin_start(6)
        details.set_margin_end(6)
        details.append(self._small_info_label(f"{self.t('image_file')}: {record.path}"))
        if record.desktop_path:
            details.append(self._small_info_label(f"{self.t('desktop_file')}: {record.desktop_path}"))
        if record.errors:
            details.append(self._small_info_label(" · ".join(self._localize_error(e) for e in record.errors)))
        if record.metadata.comment:
            details.append(self._small_info_label(record.metadata.comment))
        revealer = Gtk.Revealer()
        revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        revealer.set_child(details)
        revealer.set_reveal_child(False)
        expander.connect("toggled", lambda button, rev=revealer: rev.set_reveal_child(button.get_active()))
        card.append(revealer)
        return card

    def _launch_appimage(self, record: AppRecord) -> None:
        path = record.path.expanduser().resolve()
        if not path.is_file():
            self.toast(f"{self.t('launch_failed')}: {self.t('missing_appimage')}")
            return
        if not os.access(path, os.X_OK):
            self.toast(self.t("launch_not_executable"))
            return
        try:
            subprocess.Popen([str(path)], cwd=str(path.parent), start_new_session=True)
        except OSError as exc:
            self.toast(f"{self.t('launch_failed')}: {exc}")

    def _small_info_label(self, text: str) -> Gtk.Label:
        label = Gtk.Label(label=text)
        label.set_xalign(0)
        label.set_wrap(True)
        label.add_css_class("path-label")
        return label

    def _image_for_record(self, record: AppRecord, size: int) -> Gtk.Image:
        icon_value = record.desktop_values.get("Icon", "")
        if icon_value:
            candidate = Path(icon_value).expanduser()
            if candidate.is_file():
                image = Gtk.Image.new_from_file(str(candidate))
                image.set_pixel_size(size)
                return image
            if "/" not in icon_value:
                image = Gtk.Image.new_from_icon_name(icon_value)
                image.set_pixel_size(size)
                return image
        if record.metadata.icon_internal_path and record.status == "unlinked":
            return Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
        image = Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
        image.set_pixel_size(size)
        return image

    def _format_categories(self, categories: str) -> str:
        names = {
            "AudioVideo": "Аудио и видео" if language_for(self.settings.language) == "ru" else "Audio & video",
            "Development": "Разработка" if language_for(self.settings.language) == "ru" else "Development",
            "Education": "Образование" if language_for(self.settings.language) == "ru" else "Education",
            "Game": "Игры" if language_for(self.settings.language) == "ru" else "Games",
            "Graphics": "Графика" if language_for(self.settings.language) == "ru" else "Graphics",
            "Network": "Интернет" if language_for(self.settings.language) == "ru" else "Network",
            "Office": "Офис" if language_for(self.settings.language) == "ru" else "Office",
            "Science": "Наука" if language_for(self.settings.language) == "ru" else "Science",
            "Settings": "Настройки" if language_for(self.settings.language) == "ru" else "Settings",
            "System": "Система" if language_for(self.settings.language) == "ru" else "System",
            "Utility": "Утилиты" if language_for(self.settings.language) == "ru" else "Utilities",
        }
        items = [item for item in categories.split(";") if item]
        return " · ".join(names.get(item, item) for item in items[:2]) or "—"

    def _status_text(self, status: str) -> str:
        return {"configured": self.t("configured"), "unlinked": self.t("unlinked"), "problem": self.t("problem")}.get(status, status)

    def open_editor(self, record: AppRecord) -> None:
        self.current_record = record
        self.current_icon_source = None
        self.manager = AppImageManager(self.settings)
        self._build_editor()
        self.header_title.set_text(record.metadata.name or record.path.name)
        self.header_view_button.set_visible(False)
        self.header_scan_button.set_visible(False)
        self.add_button.set_visible(False)
        self.main_stack.set_visible_child_name("editor")

    def _build_editor(self) -> None:
        assert self.current_record is not None
        old_editor = self.main_stack.get_child_by_name("editor")
        if old_editor:
            self.main_stack.remove(old_editor)
        page = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        rail.add_css_class("sidebar-rail")
        rail.set_size_request(66, -1)
        self._rail_button(rail, "go-previous-symbolic", self.t("back"), lambda: self.show_overview())
        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        separator.set_margin_top(5)
        separator.set_margin_bottom(5)
        rail.append(separator)
        self._rail_button(rail, "document-properties-symbolic", self.t("general"), lambda: self._scroll_to_section("general"))
        self._rail_button(rail, "applications-graphics-symbolic", self.t("appearance"), lambda: self._scroll_to_section("appearance"))
        self._rail_button(rail, "text-x-generic-symbolic", self.t("raw"), lambda: self._scroll_to_section("raw"))
        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        rail.append(spacer)
        self._rail_button(rail, "preferences-system-symbolic", self.t("settings"), lambda: self.show_settings())
        page.append(rail)

        self._editor_scroller = Gtk.ScrolledWindow()
        self._editor_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._editor_scroller.set_vexpand(True)
        self._editor_scroller.set_hexpand(True)
        self._editor_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self._editor_content.set_margin_start(26)
        self._editor_content.set_margin_end(26)
        self._editor_content.set_margin_top(22)
        self._editor_content.set_margin_bottom(32)
        self._editor_scroller.set_child(self._editor_content)
        page.append(self._editor_scroller)
        self.main_stack.add_named(page, "editor")

        document = self.manager.load_document(self.current_record)
        self._editor_document = document
        values, _ = document.values()

        info_section = self._section(self.t("file_info"))
        self._appimage_info_labels = {}

        def add_appimage_info(key: str, title: str, value: str) -> None:
            row = self._info_row(title, value, readonly=True)
            value_label = row.get_last_child()
            if isinstance(value_label, Gtk.Label):
                self._appimage_info_labels[key] = value_label
            info_section.append(row)

        add_appimage_info("image_path", self.t("image_file"), str(self.current_record.path))
        add_appimage_info("desktop_path", self.t("desktop_file"), str(self.current_record.desktop_path) if self.current_record.desktop_path else "—")
        self._desktop_filename_manual = bool(self.current_record.desktop_path)
        initial_filename = (
            self.current_record.desktop_path.name
            if self.current_record.desktop_path
            else default_desktop_filename(values.get("Name") or self.current_record.metadata.name or self.current_record.path.stem)
        )
        self._desktop_filename_entry = self._add_labeled_entry(
            info_section, self.t("desktop_filename"), initial_filename
        )
        self._desktop_filename_entry.set_placeholder_text(self.t("desktop_filename_placeholder"))
        self._desktop_filename_entry.connect("changed", self._on_desktop_filename_changed)
        filename_help = Gtk.Label(label=self.t("desktop_filename_help"))
        filename_help.set_xalign(0)
        filename_help.set_wrap(True)
        filename_help.add_css_class("dim-label")
        info_section.append(filename_help)
        add_appimage_info("version", self.t("version"), self._display_version(self.current_record.metadata.version))
        add_appimage_info("size", self.t("size"), self._format_size(self.current_record.metadata.size_bytes))
        add_appimage_info(
            "permissions",
            self.t("permissions"),
            self.t("yes") if self.current_record.metadata.executable else self.t("no"),
        )
        replace_help = Gtk.Label(label=self.t("replace_appimage_help"))
        replace_help.set_xalign(0)
        replace_help.set_wrap(True)
        replace_help.add_css_class("dim-label")
        info_section.append(replace_help)
        replace_button = Gtk.Button(label=self.t("replace_appimage"))
        replace_button.set_halign(Gtk.Align.START)
        replace_button.connect("clicked", lambda *_: self._choose_appimage_for_replacement())
        info_section.append(replace_button)
        if self.current_record.metadata.inspection_note:
            note = Gtk.Label(label=self._localize_error(self.current_record.metadata.inspection_note))
            note.set_xalign(0)
            note.set_wrap(True)
            note.add_css_class("dim-label")
            info_section.append(note)
        if self.current_record.errors:
            err = Gtk.Label(label="\n".join(self._localize_error(e) for e in self.current_record.errors))
            err.set_xalign(0)
            err.set_wrap(True)
            err.add_css_class("validation-error")
            info_section.append(err)
        if not self.current_record.metadata.executable:
            chmod_button = Gtk.Button(label=self.t("fix_permissions"))
            chmod_button.set_halign(Gtk.Align.START)
            chmod_button.connect("clicked", self._on_make_executable)
            info_section.append(chmod_button)
        if self.current_record.desktop_matches and len(self.current_record.desktop_matches) > 1:
            info_section.append(self._small_info_label(self.t("desktop_matches") + ": " + ", ".join(str(p) for p in self.current_record.desktop_matches)))
        if self.settings.show_hidden_info:
            info_section.append(self._small_info_label(f"AppStream ID: {self.current_record.metadata.appstream_id or '—'}"))
            info_section.append(self._small_info_label(f"Internal desktop ID: {self.current_record.metadata.desktop_id or '—'}"))
            info_section.append(self._small_info_label(f"Embedded icon: {self.current_record.metadata.icon_internal_path or '—'}"))
        self._section_widgets["info"] = info_section
        self._editor_content.append(info_section)

        general = self._section(self.t("general"))
        self._section_widgets["general"] = general
        field_titles = {
            "Name": "name", "GenericName": "generic_name", "Comment": "comment", "Exec": "exec",
            "Path": "path", "Categories": "categories", "Keywords": "keywords",
            "StartupWMClass": "wm_class", "MimeType": "mime",
        }
        self._field_entries = {}
        for key in FORM_FIELDS:
            entry = self._add_labeled_entry(general, self.t(field_titles[key]), values.get(key, ""))
            self._field_entries[key] = entry
            if key == "Exec":
                entry.set_editable(False)
                entry.add_css_class("dim-label")
                entry.set_tooltip_text(self.t("exec_locked_help"))
            else:
                entry.connect("changed", self._on_form_changed)
                if key == "Name":
                    entry.connect("changed", self._on_application_name_changed)
        self._editor_content.append(general)

        appearance = self._section(self.t("appearance"))
        self._section_widgets["appearance"] = appearance
        icon_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        icon_row.set_valign(Gtk.Align.CENTER)
        self._icon_preview = Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
        self._icon_preview.set_pixel_size(64)
        if values.get("Icon"):
            self._set_icon_preview(values.get("Icon", ""))
        icon_row.append(self._icon_preview)
        icon_controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        icon_controls.set_hexpand(True)
        self._icon_path_entry = Gtk.Entry()
        self._icon_path_entry.set_placeholder_text(self.t("no_icon"))
        self._icon_path_entry.set_text(values.get("Icon", ""))
        self._icon_path_entry.connect("changed", self._on_form_changed)
        icon_controls.append(self._icon_path_entry)
        choose_button = Gtk.Button(label=self.t("choose_icon"))
        choose_button.set_halign(Gtk.Align.START)
        choose_button.connect("clicked", lambda *_: self._choose_icon())
        icon_controls.append(choose_button)
        download_button = Gtk.Button(label=self.t("download_icon"))
        download_button.set_halign(Gtk.Align.START)
        download_button.connect("clicked", lambda *_: self._download_icon_dialog())
        icon_controls.append(download_button)
        extract_button = Gtk.Button(label=self.t("extract_icon"))
        extract_button.set_halign(Gtk.Align.START)
        extract_button.set_sensitive(bool(self.current_record.metadata.icon_candidates))
        extract_button.connect("clicked", lambda *_: self._extract_icon())
        icon_controls.append(extract_button)
        icon_row.append(icon_controls)
        appearance.append(icon_row)
        self._editor_content.append(appearance)

        raw_section = self._section(self.t("raw"))
        self._section_widgets["raw"] = raw_section
        help_label = Gtk.Label(label=self.t("raw_help"))
        help_label.set_xalign(0)
        help_label.set_wrap(True)
        help_label.add_css_class("dim-label")
        raw_section.append(help_label)
        self._raw_buffer = Gtk.TextBuffer()
        self._raw_buffer.set_text(document.text)
        self._raw_buffer.connect("changed", self._on_raw_changed)
        raw_view = Gtk.TextView(buffer=self._raw_buffer)
        raw_view.set_monospace(True)
        raw_view.set_wrap_mode(Gtk.WrapMode.NONE)
        raw_view.set_size_request(-1, 330)
        raw_view.add_css_class("raw-editor")
        raw_frame = Gtk.Frame()
        raw_frame.set_child(raw_view)
        raw_scroll = Gtk.ScrolledWindow()
        raw_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        raw_scroll.set_min_content_height(300)
        raw_scroll.set_child(raw_frame)
        raw_section.append(raw_scroll)
        self._validation_label = Gtk.Label(label=self.t("valid"))
        self._validation_label.set_xalign(0)
        self._validation_label.add_css_class("validation-ok")
        raw_section.append(self._validation_label)
        self._editor_content.append(raw_section)

        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        delete_button = Gtk.Button(label=self.t("delete_app"))
        delete_button.add_css_class("destructive-action")
        delete_button.set_halign(Gtk.Align.START)
        delete_button.connect("clicked", self._confirm_delete_current)
        bottom.append(delete_button)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bottom.append(spacer)
        bottom.set_halign(Gtk.Align.FILL)
        save_label = self.t("save") if self.current_record.desktop_path else self.t("save_and_connect")
        save = Gtk.Button(label=save_label)
        save.add_css_class("suggested-action")
        save.connect("clicked", self._save_current)
        bottom.append(save)
        self._editor_content.append(bottom)

        self._syncing = True
        self._populate_form(values)
        self._syncing = False
        self._section_widgets["info"] = info_section
        self._connect_monitors()

    def _rail_button(self, rail: Gtk.Box, icon: str, tooltip: str, callback) -> None:
        button = Gtk.Button.new_from_icon_name(icon)
        button.add_css_class("rail-button")
        button.add_css_class("flat")
        button.set_tooltip_text(tooltip)
        button.connect("clicked", lambda *_: callback())
        rail.append(button)

    def _section(self, title: str) -> Gtk.Box:
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        wrapper.add_css_class("form-section")
        label = Gtk.Label(label=title)
        label.set_xalign(0)
        label.add_css_class("heading")
        wrapper.append(label)
        return wrapper

    def _info_row(self, title: str, value: str, readonly: bool = False) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        label = Gtk.Label(label=title)
        label.set_xalign(0)
        label.add_css_class("dim-label")
        value_label = Gtk.Label(label=value)
        value_label.set_xalign(0)
        value_label.set_wrap(True)
        value_label.set_selectable(True)
        row.append(label)
        row.append(value_label)
        return row

    def _add_labeled_entry(self, parent: Gtk.Box, label_text: str, value: str) -> Gtk.Entry:
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        label = Gtk.Label(label=label_text)
        label.set_xalign(0)
        label.add_css_class("dim-label")
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        entry.set_text(value or "")
        group.append(label)
        group.append(entry)
        parent.append(group)
        return entry

    def _populate_form(self, values: dict[str, str]) -> None:
        if self.current_record:
            values = dict(values)
            values["Exec"] = desktop_exec_for_path(self.current_record.path.resolve())
        for key, entry in self._field_entries.items():
            entry.set_text(values.get(key, ""))
        if self._icon_path_entry:
            self._icon_path_entry.set_text(values.get("Icon", ""))
            self._set_icon_preview(values.get("Icon", ""))
        if (
            self._desktop_filename_entry
            and self.current_record
            and not self.current_record.desktop_path
            and not self._desktop_filename_manual
        ):
            name = values.get("Name") or self.current_record.metadata.name or self.current_record.path.stem
            self._desktop_filename_entry.set_text(default_desktop_filename(name))

    def _on_application_name_changed(self, *_args) -> None:
        if self._syncing or self._desktop_filename_manual or not self._desktop_filename_entry:
            return
        if self.current_record and not self.current_record.desktop_path:
            name = self._field_entries["Name"].get_text()
            if not name.strip():
                name = self.current_record.metadata.name or self.current_record.path.stem
            self._syncing = True
            self._desktop_filename_entry.set_text(default_desktop_filename(name))
            self._syncing = False

    def _on_desktop_filename_changed(self, *_args) -> None:
        if not self._syncing:
            self._desktop_filename_manual = True

    def _on_form_changed(self, *_args) -> None:
        if self._syncing:
            return
        if self._form_timeout:
            GLib.source_remove(self._form_timeout)
        self._form_timeout = GLib.timeout_add(260, self._sync_form_to_raw)

    def _sync_form_to_raw(self) -> bool:
        self._form_timeout = 0
        if self._syncing or not self._raw_buffer:
            return GLib.SOURCE_REMOVE
        start, end = self._raw_buffer.get_bounds()
        text = self._raw_buffer.get_text(start, end, True)
        document = DesktopDocument(text)
        existing_values, _errors = document.values()
        values = {key: entry.get_text() for key, entry in self._field_entries.items()}
        if self._icon_path_entry:
            values["Icon"] = self._icon_path_entry.get_text()
        values["Type"] = "Application"
        terminal_value = existing_values.get("Terminal", "false").strip().lower()
        values["Terminal"] = terminal_value if terminal_value in {"true", "false"} else "false"
        if self.current_record:
            values["Exec"] = desktop_exec_for_path(self.current_record.path.resolve())
        document.update(values)
        self._syncing = True
        self._raw_buffer.set_text(document.text)
        self._syncing = False
        if self._icon_path_entry:
            self._set_icon_preview(self._icon_path_entry.get_text())
        self._validate_draft(document.text)
        return GLib.SOURCE_REMOVE

    def _on_raw_changed(self, *_args) -> None:
        if self._syncing:
            return
        if self._raw_timeout:
            GLib.source_remove(self._raw_timeout)
        self._raw_timeout = GLib.timeout_add(320, self._sync_raw_to_form)

    def _sync_raw_to_form(self) -> bool:
        self._raw_timeout = 0
        if self._syncing or not self._raw_buffer:
            return GLib.SOURCE_REMOVE
        start, end = self._raw_buffer.get_bounds()
        text = self._raw_buffer.get_text(start, end, True)
        document = DesktopDocument(text)
        values, errors = document.values()
        if errors:
            self._show_validation(errors)
            return GLib.SOURCE_REMOVE
        forced_updates: dict[str, str] = {}
        if values.get("Type") != "Application":
            forced_updates["Type"] = "Application"
        terminal_value = values.get("Terminal", "false").strip().lower()
        if terminal_value not in {"true", "false"}:
            terminal_value = "false"
        if values.get("Terminal") != terminal_value:
            forced_updates["Terminal"] = terminal_value
        if self.current_record:
            expected_exec = desktop_exec_for_path(self.current_record.path.resolve())
            if values.get("Exec") != expected_exec:
                forced_updates["Exec"] = expected_exec
        if forced_updates:
            document.update(forced_updates)
            text = document.text
            values, _errors = document.values()
        self._syncing = True
        if text != self._raw_buffer.get_text(start, end, True):
            self._raw_buffer.set_text(text)
        self._populate_form(values)
        self._syncing = False
        self._validate_draft(text)
        return GLib.SOURCE_REMOVE

    def _validate_draft(self, text: str) -> None:
        if not self.current_record:
            return
        values, errors = DesktopDocument(text).values()
        if errors:
            self._show_validation(errors)
            return
        for field in ("Name", "Exec", "Terminal"):
            if not values.get(field, "").strip():
                errors.append(self._required_message(field))
        if not values.get("Icon", "").strip():
            errors.append(self.t("icon_not_selected"))
        if values.get("Type") != "Application":
            errors.append("Type должен иметь значение Application")
        if values.get("Terminal", "").strip() not in {"true", "false"}:
            errors.append("Поле Terminal должно иметь значение true или false")
        if errors:
            self._show_validation(errors)
        elif self._validation_label:
            self._validation_label.set_text(self.t("valid"))
            self._validation_label.remove_css_class("validation-error")
            self._validation_label.add_css_class("validation-ok")

    def _show_validation(self, errors: list[str]) -> None:
        if not self._validation_label:
            return
        self._validation_label.set_text("\n".join(self._localize_error(error) for error in errors))
        self._validation_label.remove_css_class("validation-ok")
        self._validation_label.add_css_class("validation-error")

    def _set_icon_preview(self, icon_value: str) -> None:
        if not self._icon_preview:
            return
        if icon_value:
            path = Path(icon_value).expanduser()
            if path.is_file():
                try:
                    self._icon_preview.set_from_file(str(path))
                    self._icon_preview.set_pixel_size(64)
                    return
                except Exception:
                    pass
            elif "/" not in icon_value:
                self._icon_preview.set_from_icon_name(icon_value)
                self._icon_preview.set_pixel_size(64)
                return
        self._icon_preview.set_from_icon_name("application-x-executable-symbolic")
        self._icon_preview.set_pixel_size(64)

    def _choose_icon(self) -> None:
        dialog = Gtk.FileChooserNative.new(
            self.t("choose_icon"), self, Gtk.FileChooserAction.OPEN, self.t("choose_icon"), self.t("back")
        )
        filter_images = Gtk.FileFilter()
        filter_images.set_name("Images")
        for pattern in ("*.png", "*.svg", "*.xpm"):
            filter_images.add_pattern(pattern)
        dialog.add_filter(filter_images)
        dialog.connect("response", self._on_icon_file_response)
        dialog.show()

    def _on_icon_file_response(self, dialog: Gtk.FileChooserNative, response: int) -> None:
        if response == Gtk.ResponseType.ACCEPT and self.current_record:
            file = dialog.get_file()
            if file and file.get_path():
                try:
                    stored = self.manager.store_icon_file(Path(file.get_path()), self.current_record.path)
                    self.current_icon_source = None
                    self._syncing = True
                    self._icon_path_entry.set_text(str(stored))
                    self._syncing = False
                    self._set_icon_preview(str(stored))
                    self._on_form_changed()
                except Exception as exc:
                    self.toast(str(exc))
        dialog.destroy()

    def _download_icon_dialog(self) -> None:
        if not self.current_record:
            return
        dialog = Gtk.Dialog()
        dialog.set_title(self.t("download_icon"))
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.add_button(self.t("back"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self.t("download"), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)

        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_start(18)
        content.set_margin_end(18)
        content.set_margin_top(16)
        content.set_margin_bottom(16)

        help_label = Gtk.Label(label=self.t("icon_url_help"))
        help_label.set_xalign(0)
        help_label.set_wrap(True)
        content.append(help_label)

        url_entry = Gtk.Entry()
        url_entry.set_placeholder_text("https://example.com/icon.png")
        url_entry.set_input_purpose(Gtk.InputPurpose.URL)
        url_entry.set_activates_default(True)
        content.append(url_entry)

        dialog.connect("response", self._on_download_icon_response, url_entry)
        dialog.present()

    def _on_download_icon_response(
        self,
        dialog: Gtk.Dialog,
        response: int,
        url_entry: Gtk.Entry,
    ) -> None:
        if response == Gtk.ResponseType.ACCEPT and self.current_record:
            url = url_entry.get_text().strip()
            if not url:
                self.toast(self.t("icon_url_required"))
                dialog.destroy()
                return
            appimage_path = str(self.current_record.path.resolve())
            self.toast(self.t("downloading_icon"))

            def worker() -> None:
                try:
                    stored = self.manager.download_icon(url, Path(appimage_path))
                    error = None
                except Exception as exc:
                    stored = None
                    error = str(exc)
                GLib.idle_add(self._finish_icon_download, appimage_path, stored, error)

            threading.Thread(target=worker, daemon=True).start()
        dialog.destroy()

    def _finish_icon_download(
        self,
        appimage_path: str,
        stored: Path | None,
        error: str | None,
    ) -> bool:
        if not self.current_record or str(self.current_record.path.resolve()) != appimage_path:
            return GLib.SOURCE_REMOVE
        if error:
            self.toast(self._localize_error(error))
            return GLib.SOURCE_REMOVE
        if stored and self._icon_path_entry:
            self._syncing = True
            self._icon_path_entry.set_text(str(stored))
            self._syncing = False
            self._set_icon_preview(str(stored))
            self._on_form_changed()
            self.toast(self.t("icon_downloaded"))
        return GLib.SOURCE_REMOVE

    def _extract_icon(self) -> None:
        if not self.current_record:
            return
        try:
            stored = self.manager.import_internal_icon(self.current_record)
            if not stored:
                self.toast(self.t("select_icon_first"))
                return
            self._syncing = True
            self._icon_path_entry.set_text(str(stored))
            self._syncing = False
            self._set_icon_preview(str(stored))
            self._on_form_changed()
            self.toast(self.t("saved"))
        except Exception as exc:
            self.toast(str(exc))

    def _save_current(self, *_args) -> None:
        if not self.current_record or not self._raw_buffer:
            return
        if self._raw_timeout:
            GLib.source_remove(self._raw_timeout)
            self._raw_timeout = 0
            self._sync_raw_to_form()
        if self._form_timeout:
            GLib.source_remove(self._form_timeout)
            self._form_timeout = 0
            self._sync_form_to_raw()
        start, end = self._raw_buffer.get_bounds()
        raw_text = self._raw_buffer.get_text(start, end, True)
        values = {key: entry.get_text() for key, entry in self._field_entries.items()}
        if self._icon_path_entry:
            values["Icon"] = self._icon_path_entry.get_text()
        desktop_filename = (
            self._desktop_filename_entry.get_text()
            if self._desktop_filename_entry
            else None
        )
        try:
            target = self.manager.save(
                self.current_record,
                values,
                raw_text,
                self.current_icon_source,
                desktop_filename=desktop_filename,
            )
        except Exception as exc:
            self.toast(self._localize_error(str(exc)))
            return
        self.toast(f"{self.t('saved')}: {target.name}")
        self.show_overview()
        self.refresh_records()

    def _confirm_delete_current(self, *_args) -> None:
        if not self.current_record:
            return
        dialog = Gtk.Dialog()
        dialog.set_title(self.t("delete_app"))
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.add_button(self.t("cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self.t("delete_trash"), Gtk.ResponseType.ACCEPT)
        dialog.add_button(self.t("delete_forever"), Gtk.ResponseType.REJECT)
        permanent_button = dialog.get_widget_for_response(Gtk.ResponseType.REJECT)
        if permanent_button:
            permanent_button.add_css_class("destructive-action")
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_start(20)
        content.set_margin_end(20)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        name = self.current_record.metadata.name or self.current_record.path.name
        warning = Gtk.Label(label=self.t("delete_confirmation").format(name=name))
        warning.set_xalign(0)
        warning.set_wrap(True)
        content.append(warning)
        dialog.connect("response", self._on_delete_choice)
        dialog.present()

    def _on_delete_choice(self, dialog: Gtk.Dialog, response: int) -> None:
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT:
            self._delete_current(trash=True)
        elif response == Gtk.ResponseType.REJECT:
            self._confirm_permanent_delete()

    def _confirm_permanent_delete(self) -> None:
        if not self.current_record:
            return
        dialog = Gtk.Dialog()
        dialog.set_title(self.t("delete_forever"))
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.add_button(self.t("cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self.t("confirm_delete_forever"), Gtk.ResponseType.ACCEPT)
        confirm_button = dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT)
        if confirm_button:
            confirm_button.add_css_class("destructive-action")
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_start(20)
        content.set_margin_end(20)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        warning = Gtk.Label(label=self.t("delete_forever_warning"))
        warning.set_xalign(0)
        warning.set_wrap(True)
        content.append(warning)
        dialog.connect(
            "response",
            lambda dlg, response: (dlg.destroy(), self._delete_current(trash=False))
            if response == Gtk.ResponseType.ACCEPT else dlg.destroy(),
        )
        dialog.present()

    def _delete_current(self, trash: bool) -> None:
        record = self.current_record
        if not record:
            return
        desktop_paths = list(dict.fromkeys(record.desktop_matches))
        if record.desktop_path and record.desktop_path not in desktop_paths:
            desktop_paths.append(record.desktop_path)
        desktop_paths = [path for path in desktop_paths if path.is_file()]
        image_path = record.path.expanduser().resolve()
        try:
            # Remove menu entries first; delete/trash the AppImage only after they succeed.
            for path in desktop_paths:
                self._remove_path(path, trash)
            if image_path.exists():
                self._remove_path(image_path, trash)
        except Exception as exc:
            self.toast(f"{self.t('delete_failed')}: {exc}")
            return

        updater = shutil.which("update-desktop-database")
        desktop_root = Path(self.settings.desktop_dir).expanduser()
        if updater and desktop_root.is_dir():
            subprocess.run([updater, str(desktop_root)], capture_output=True, timeout=8, check=False)
        self.current_record = None
        self.show_overview()
        self.refresh_records()
        self.toast(self.t("deleted_to_trash") if trash else self.t("deleted_forever"))

    @staticmethod
    def _remove_path(path: Path, trash: bool) -> None:
        if trash:
            moved = Gio.File.new_for_path(str(path)).trash(None)
            if not moved:
                raise OSError(f"Не удалось переместить в корзину: {path}")
        else:
            path.unlink()

    def _on_make_executable(self, *_args) -> None:
        if not self.current_record:
            return
        try:
            self.manager.set_executable(self.current_record.path)
            self.toast(self.t("saved"))
            self.refresh_records()
        except OSError as exc:
            self.toast(str(exc))

    def _scroll_to_section(self, name: str) -> None:
        target = self._section_widgets.get(name)
        if not target or not self._editor_content or not self._editor_scroller:
            return
        def move() -> bool:
            try:
                result = target.compute_bounds(self._editor_content)
                if result and result[0]:
                    bounds = result[1]
                    adjustment = self._editor_scroller.get_vadjustment()
                    adjustment.set_value(max(0.0, bounds.get_y() - 10))
            except Exception:
                pass
            return GLib.SOURCE_REMOVE
        GLib.idle_add(move)

    def show_overview(self) -> None:
        self.header_title.set_text(self.t("overview"))
        self.header_view_button.set_visible(True)
        self.header_scan_button.set_visible(True)
        self.add_button.set_visible(True)
        self.main_stack.set_visible_child_name("overview")
        self.current_record = None
        self._connect_monitors()

    def show_settings(self) -> None:
        self._settings_return_to = self.main_stack.get_visible_child_name() or "overview"
        self._build_settings()
        self.header_title.set_text(self.t("settings"))
        self.header_view_button.set_visible(False)
        self.header_scan_button.set_visible(False)
        self.add_button.set_visible(False)
        self.main_stack.set_visible_child_name("settings")

    def _build_settings(self) -> None:
        old = self.main_stack.get_child_by_name("settings")
        if old:
            self.main_stack.remove(old)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        page.set_margin_start(28)
        page.set_margin_end(28)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        scroller.set_child(content)
        page.append(scroller)
        back_button = Gtk.Button(label=self.t("back"))
        back_button.set_icon_name("go-previous-symbolic")
        back_button.set_halign(Gtk.Align.START)
        back_button.connect("clicked", lambda *_: self._return_from_settings())
        content.append(back_button)

        paths_section = self._section(self.t("storage_section"))
        self._settings_widgets = {}
        self._switches = {}
        for setting_key, label_key in [
            ("appimage_dir", "appimage_folder"),
            ("icons_dir", "icons_folder"),
            ("desktop_dir", "desktop_folder"),
        ]:
            paths_section.append(self._folder_row(setting_key, self.t(label_key)))
        reset = Gtk.Button(label=self.t("reset_paths"))
        reset.set_halign(Gtk.Align.START)
        reset.connect("clicked", self._reset_paths)
        paths_section.append(reset)
        content.append(paths_section)

        desktop_fields = self._section(self.t("desktop_fields_section"))
        fields_help = Gtk.Label(label=self.t("desktop_fields_help"))
        fields_help.set_xalign(0)
        fields_help.set_wrap(True)
        fields_help.add_css_class("dim-label")
        desktop_fields.append(fields_help)
        self._desktop_field_checks = {}
        field_titles = {
            "Type": "Type",
            "Name": "Name",
            "Exec": "Exec",
            "Icon": self.t("icon_field"),
            "Terminal": self.t("terminal_field"),
            "GenericName": self.t("generic_name"),
            "Comment": self.t("comment"),
            "Path": self.t("path"),
            "Categories": self.t("categories"),
            "Keywords": self.t("keywords"),
            "StartupWMClass": "StartupWMClass",
            "MimeType": self.t("mime"),
        }
        for key in DESKTOP_REQUIRED_FIELDS + DESKTOP_OPTIONAL_FIELDS:
            check = Gtk.CheckButton(label=field_titles[key])
            required_field = key in DESKTOP_REQUIRED_FIELDS
            check.set_active(required_field or key in self.settings.desktop_fields)
            if required_field:
                check.set_sensitive(False)
            self._desktop_field_checks[key] = check
            desktop_fields.append(check)
        content.append(desktop_fields)

        behavior = self._section(self.t("behavior_section"))
        behavior.append(self._switch_row("auto_refresh", self.t("automatic_update"), self.settings.auto_refresh))
        behavior.append(self._switch_row("backup_desktop", self.t("backups"), self.settings.backup_desktop))
        behavior.append(self._switch_row("check_executable", self.t("check_exec"), self.settings.check_executable))
        behavior.append(self._switch_row("show_hidden_info", self.t("hidden_info"), self.settings.show_hidden_info))
        self._multi_policy_dropdown = self._dropdown(
            [self.t("multi_manual"), self.t("multi_newest")],
            1 if self.settings.multiple_desktop_policy == "newest" else 0,
        )
        behavior.append(self._labeled_widget(self.t("multi_policy"), self._multi_policy_dropdown))
        content.append(behavior)

        appearance = self._section(self.t("appearance_section"))
        self._theme_dropdown = self._dropdown(
            [self.t("system"), self.t("light"), self.t("dark")],
            {"system": 0, "light": 1, "dark": 2}[self.settings.theme],
        )
        appearance.append(self._labeled_widget(self.t("theme"), self._theme_dropdown))
        accent_options = [
            self.t("system"),
            "Ubuntu Orange", "Bark", "Sage", "Olive", "Viridian",
            "Prussian Green", "Blue", "Purple", "Magenta", "Red",
            "Yellow", "Warty Brown",
        ]
        accent_values = [
            "system", "default", "bark", "sage", "olive", "viridian",
            "prussiangreen", "blue", "purple", "magenta", "red", "yellow", "wartybrown",
        ]
        current_accent = self.settings.accent_color if self.settings.accent_color in accent_values else "system"
        self._accent_values = accent_values
        self._accent_dropdown = self._dropdown(accent_options, accent_values.index(current_accent))
        appearance.append(self._labeled_widget(self.t("accent_color"), self._accent_dropdown))
        content.append(appearance)

        language_section = self._section(self.t("language_section"))
        lang_index = {"system": 0, "ru": 1, "en": 2}[self.settings.language]
        self._language_dropdown = self._dropdown([self.t("system"), self.t("russian"), self.t("english")], lang_index)
        language_section.append(self._labeled_widget(self.t("language"), self._language_dropdown))
        content.append(language_section)

        save = Gtk.Button(label=self.t("save_settings"))
        save.add_css_class("suggested-action")
        save.set_halign(Gtk.Align.END)
        save.connect("clicked", self._save_settings)
        content.append(save)
        self.main_stack.add_named(page, "settings")

    def _return_from_settings(self) -> None:
        if self._settings_return_to == "editor" and self.current_record:
            self.open_editor(self.current_record)
        else:
            self.show_overview()

    def _folder_row(self, setting_key: str, title: str) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        label = Gtk.Label(label=title)
        label.set_xalign(0)
        label.add_css_class("dim-label")
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        entry = Gtk.Entry()
        entry.set_text(getattr(self.settings, setting_key))
        entry.set_hexpand(True)
        controls.append(entry)
        button = Gtk.Button(label=self.t("choose_folder"))
        button.connect("clicked", lambda *_args, target=entry: self._choose_folder(target))
        controls.append(button)
        row.append(label)
        row.append(controls)
        self._settings_widgets[setting_key] = entry
        return row

    def _choose_folder(self, entry: Gtk.Entry) -> None:
        dialog = Gtk.FileChooserNative.new(
            self.t("choose_folder"), self, Gtk.FileChooserAction.SELECT_FOLDER, self.t("choose_folder"), self.t("back")
        )
        dialog.connect("response", lambda chooser, response: self._on_folder_response(chooser, response, entry))
        dialog.show()

    def _on_folder_response(self, dialog: Gtk.FileChooserNative, response: int, entry: Gtk.Entry) -> None:
        if response == Gtk.ResponseType.ACCEPT:
            file = dialog.get_file()
            if file and file.get_path():
                entry.set_text(file.get_path())
        dialog.destroy()

    def _reset_paths(self, *_args) -> None:
        defaults = Settings.defaults()
        for key in ("appimage_dir", "desktop_dir", "icons_dir"):
            entry = self._settings_widgets.get(key)
            if entry:
                entry.set_text(getattr(defaults, key))

    def _switch_row(self, key: str, label: str, active: bool) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        text = Gtk.Label(label=label)
        text.set_xalign(0)
        text.set_hexpand(True)
        switch = Gtk.Switch()
        switch.set_active(active)
        switch.set_valign(Gtk.Align.CENTER)
        row.append(text)
        row.append(switch)
        self._switches[key] = switch
        return row

    def _dropdown(self, options: list[str], selected: int) -> Gtk.DropDown:
        model = Gtk.StringList.new(options)
        dropdown = Gtk.DropDown(model=model)
        dropdown.set_selected(selected)
        dropdown.set_hexpand(True)
        return dropdown

    def _labeled_widget(self, title: str, widget: Gtk.Widget) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        label = Gtk.Label(label=title)
        label.set_xalign(0)
        label.set_hexpand(True)
        row.append(label)
        widget.set_size_request(220, -1)
        row.append(widget)
        return row

    def _save_settings(self, *_args) -> None:
        if self._settings_save_in_progress:
            return

        old_settings = copy.deepcopy(self.settings)
        candidate = copy.deepcopy(self.settings)
        for key, entry in self._settings_widgets.items():
            value = entry.get_text().strip()
            if not value:
                self.toast(f"{key}: {self.t('missing_folder')}")
                return
            setattr(candidate, key, str(Path(value).expanduser()))

        candidate.auto_refresh = self._switches["auto_refresh"].get_active()
        candidate.backup_desktop = self._switches["backup_desktop"].get_active()
        candidate.check_executable = self._switches["check_executable"].get_active()
        candidate.show_hidden_info = self._switches["show_hidden_info"].get_active()
        candidate.desktop_fields = [
            key for key, check in self._desktop_field_checks.items()
            if key in DESKTOP_OPTIONAL_FIELDS and check.get_active()
        ]
        candidate.multiple_desktop_policy = (
            "newest" if self._multi_policy_dropdown.get_selected() == 1 else "manual"
        )
        candidate.theme = ["system", "light", "dark"][self._theme_dropdown.get_selected()]
        candidate.accent_color = self._accent_values[self._accent_dropdown.get_selected()]
        candidate.language = ["system", "ru", "en"][self._language_dropdown.get_selected()]

        paths_changed = any(
            Path(getattr(old_settings, key)).expanduser().resolve()
            != Path(getattr(candidate, key)).expanduser().resolve()
            for key in ("appimage_dir", "desktop_dir", "icons_dir")
        )
        if not paths_changed:
            try:
                candidate.save()
            except OSError as exc:
                self.toast(str(exc))
                return
            self._apply_saved_settings(candidate, None, False)
            return

        self._settings_save_in_progress = True
        self._show_migration_progress()

        def report(fraction: float, message: str) -> None:
            GLib.idle_add(self._update_migration_progress, fraction, message)

        def worker() -> None:
            summary: MigrationSummary | None = None
            error: str | None = None
            try:
                summary = StorageMigrator().migrate(
                    old_settings,
                    candidate,
                    progress=report,
                    persist=candidate.save,
                )
            except Exception as exc:
                error = str(exc)
            GLib.idle_add(
                self._finish_settings_save,
                candidate,
                summary,
                error,
            )

        threading.Thread(target=worker, name="appimage-storage-migration", daemon=True).start()

    def _show_migration_progress(self) -> None:
        window = Gtk.Window(title=self.t("moving_data"))
        window.set_transient_for(self)
        window.set_modal(True)
        window.set_deletable(False)
        window.set_resizable(False)
        window.set_default_size(430, 135)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        content.set_margin_start(24)
        content.set_margin_end(24)
        content.set_margin_top(22)
        content.set_margin_bottom(22)

        label = Gtk.Label(label=self.t("migration_starting"))
        label.set_xalign(0)
        label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        progress = Gtk.ProgressBar()
        progress.set_show_text(True)
        progress.set_fraction(0.0)

        content.append(label)
        content.append(progress)
        window.set_child(content)
        self._migration_window = window
        self._migration_label = label
        self._migration_progress = progress
        progress.set_pulse_step(0.06)
        self._migration_pulse_timeout = GLib.timeout_add(110, self._pulse_migration_progress)
        window.present()

    def _pulse_migration_progress(self) -> bool:
        if not self._migration_progress:
            self._migration_pulse_timeout = 0
            return GLib.SOURCE_REMOVE
        self._migration_progress.pulse()
        return GLib.SOURCE_CONTINUE

    def _update_migration_progress(self, fraction: float, message: str) -> bool:
        if self._migration_progress:
            self._migration_progress.set_fraction(max(0.0, min(1.0, fraction)))
            self._migration_progress.set_text(f"{int(fraction * 100)}%")
        if self._migration_label:
            if message == "starting":
                text = self.t("migration_starting")
            elif message == "done":
                text = self.t("migration_done")
            else:
                kind, _, filename = message.partition(":")
                kind_key = {
                    "appimage": "migration_appimage",
                    "icon": "migration_icon",
                    "desktop": "migration_desktop",
                    "backup": "migration_backup",
                }.get(kind)
                title = self.t(kind_key) if kind_key else self.t("moving_data")
                text = f"{title}: {filename}" if filename else title
            self._migration_label.set_text(text)
        return GLib.SOURCE_REMOVE

    def _finish_settings_save(
        self,
        candidate: Settings,
        summary: MigrationSummary | None,
        error: str | None,
    ) -> bool:
        self._settings_save_in_progress = False
        if self._migration_pulse_timeout:
            GLib.source_remove(self._migration_pulse_timeout)
            self._migration_pulse_timeout = 0
        if self._migration_window:
            self._migration_window.destroy()
        self._migration_window = None
        self._migration_label = None
        self._migration_progress = None

        if error:
            self.toast(f"{self.t('migration_failed')}: {self._localize_error(error)}")
            return GLib.SOURCE_REMOVE

        self._apply_saved_settings(candidate, summary, True)
        return GLib.SOURCE_REMOVE

    def _apply_saved_settings(
        self,
        candidate: Settings,
        summary: MigrationSummary | None,
        paths_changed: bool,
    ) -> None:
        self.settings = candidate
        self.tr = translator(self.settings.language)
        self.manager = AppImageManager(self.settings)
        self.search_entry.set_placeholder_text(self.t("search"))
        self.refresh_button.set_tooltip_text(self.t("scan_now"))
        self.header_view_button.set_tooltip_text(self.t("settings"))
        self.header_scan_button.set_tooltip_text(self.t("scanner_button"))
        self.add_button.set_tooltip_text(self.t("add_app"))
        self._apply_theme()
        self._connect_monitors()

        if summary and summary.warnings:
            self.toast(self.t("migration_warning"))
        else:
            self.toast(self.t("settings_saved"))

        if paths_changed:
            self.show_overview()
            self.refresh_records()
            return

        return_to = self._settings_return_to
        if return_to == "editor" and self.current_record:
            self.open_editor(self.current_record)
        else:
            self.show_overview()
        self.refresh_records()

    def _connect_monitors(self) -> None:
        for monitor in self._monitors:
            try:
                monitor.cancel()
            except Exception:
                pass
        self._monitors.clear()
        if not self.settings.auto_refresh:
            return
        for folder in (self.settings.appimage_dir, self.settings.desktop_dir):
            path = Path(folder).expanduser()
            if not path.is_dir():
                continue
            try:
                monitor = Gio.File.new_for_path(str(path)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
                monitor.connect("changed", self._on_directory_changed)
                self._monitors.append(monitor)
            except Exception:
                continue

    def _on_directory_changed(self, *_args) -> None:
        if self._scan_timeout:
            GLib.source_remove(self._scan_timeout)
        self._scan_timeout = GLib.timeout_add(650, self._debounced_refresh)

    def _debounced_refresh(self) -> bool:
        self._scan_timeout = 0
        self.refresh_records()
        return GLib.SOURCE_REMOVE

    def _display_version(self, version: str) -> str:
        return self.t("unknown_version") if version in {"—", "", None} else version

    def _required_message(self, field: str) -> str:
        if language_for(self.settings.language) == "en":
            return f"Required field is empty: {field}"
        return f"Не заполнено обязательное поле: {field}"

    def _localize_error(self, message: str) -> str:
        if language_for(self.settings.language) != "en":
            return message
        replacements = {
            "У AppImage отсутствует право на исполнение": "AppImage is not executable",
            "Не заполнено обязательное поле: ": "Required field is empty: ",
            "Type должен иметь значение Application": "Type must be Application",
            "Поле Terminal должно иметь значение true или false": "Terminal must be either true or false",
            "Exec не указывает на этот AppImage": "Exec does not point to this AppImage",
            "Иконка не найдена: ": "Icon not found: ",
            "Найдено несколько связанных .desktop-файлов: ": "Multiple matching .desktop files found: ",
            "Не найдена секция [Desktop Entry]": "[Desktop Entry] section is missing",
            "Поле Exec обязательно": "Exec is required",
            "Поле Exec должно указывать на выбранный AppImage": "Exec must point to the selected AppImage",
            "Поле Exec должно содержать только путь к AppImage": "Exec must contain only the path to the AppImage",
            "Выберите иконку или заполните поле Icon": "Choose an icon or fill in Icon",
            "Файл иконки не найден: ": "Icon file not found: ",
            "Имя файла .desktop не может быть пустым": "Desktop filename cannot be empty",
            "Имя файла .desktop не должно содержать путь": "Desktop filename must not contain a path",
            "Файл .desktop уже существует: ": "A .desktop file already exists: ",
            "Поддерживаются PNG, SVG и XPM": "Supported formats: PNG, SVG and XPM",
            "Некорректный raw .desktop:": "Invalid raw .desktop:",
            "Не найден unsquashfs (пакет squashfs-tools)": "unsquashfs is missing (install squashfs-tools)",
            "Не удалось прочитать SquashFS: ": "Could not read the SquashFS image: ",
            "Версия приложения не найдена во встроенных метаданных. В AppImage нет обязательного универсального поля версии.": "The application version was not found in embedded metadata. AppImage does not require a universal version field.",
            "Укажите полный HTTP- или HTTPS-адрес изображения": "Enter a full HTTP or HTTPS image URL",
            "Размер изображения превышает 12 МБ": "Image size exceeds 12 MB",
            "Сервер вернул пустой файл": "The server returned an empty file",
            "Сервер вернул HTTP ": "The server returned HTTP ",
            "Не удалось загрузить изображение: ": "Could not download image: ",
            "Истекло время ожидания загрузки изображения": "Image download timed out",
            "Укажите полный HTTP- или HTTPS-адрес AppImage": "Enter a full HTTP or HTTPS AppImage URL",
            "Файл не является ELF AppImage:": "File is not an ELF AppImage:",
            "Файл слишком мал для AppImage:": "File is too small to be an AppImage:",
            "Размер AppImage превышает допустимые 4 ГБ": "AppImage exceeds the 4 GB limit",
            "Сначала выберите AppImage": "Select an AppImage first",
            "Не удалось переместить в корзину:": "Could not move to Trash:",
            "Сервер перенаправил запрос на неподдерживаемый адрес": "The server redirected to an unsupported address",
            "Сервер вернул файл, который не удалось распознать как изображение": "The server returned a file that is not a supported image",
            "Не удалось загрузить GdkPixbuf для обработки изображения": "Could not load GdkPixbuf to process the image",
            "Строка ": "Line ",
            ": ожидалось значение в формате ключ=значение": ": expected key=value",
            ": пустое имя ключа": ": empty key name",
        }
        result = message
        for source, target in replacements.items():
            result = result.replace(source, target)
        return result

    def _format_size(self, size: int) -> str:
        value = float(size)
        units = ("B", "KB", "MB", "GB", "TB") if language_for(self.settings.language) == "en" else ("Б", "КБ", "МБ", "ГБ", "ТБ")
        for index, unit in enumerate(units):
            if value < 1024 or index == len(units) - 1:
                return f"{value:.1f} {unit}"
            value /= 1024
        return f"{value:.1f} {units[0]}"


class AppImageManagerApplication(Adw.Application):
    def __init__(self):
        from appimage_manager import APP_ID
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window: MainWindow | None = None

    def do_activate(self) -> None:
        if not self.window:
            self.window = MainWindow(self)
        self.window.present()
