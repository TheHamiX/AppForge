#!/usr/bin/env python3
"""AppForge 4.0 — Workbench UI/UX for AppImage, Debian (.deb), and RPM packages on Fedora.

Created by TheHamiX (https://github.com/TheHamiX/AppForge).
"""

import json
import math
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import cairo
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango
try:
    gi.require_version('GioUnix', '2.0')
    from gi.repository import GioUnix
    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ValueError, ImportError):
    DesktopAppInfo = Gio.DesktopAppInfo

from appforge_core import (
    APPS_DIR, InstalledApp, convert_deb_to_rpm, get_system_diagnostics,
    has_fuse2, inspect_package, install_appimage, install_deb_local,
    install_rpm_with_pkexec, is_app_healthy, list_installed_apps,
    refresh_desktop_caches, uninstall_app, update_app_shortcut,
)

VERSION = '4.0.0'
AUTHOR = 'TheHamiX'
REPO_URL = 'https://github.com/TheHamiX/AppForge'
DOWNLOADS_DIR = Path.home() / 'Downloads'
SETTINGS_PATH = Path.home() / '.config' / 'appforge' / 'settings.json'
LOGO_PATH = Path(__file__).resolve().parent / 'assets' / 'appforge.svg'
SUPPORTED_SUFFIXES = ('.appimage', '.deb', '.rpm')
FLAG_PRESETS = ('--no-sandbox', '--ozone-platform=wayland', '--disable-gpu')

CSS = """
/* Sidebar & Brand */
.sidebar-brand {
  padding: 6px 4px;
}
.brand-name {
  font-weight: 800;
  font-size: 1.05em;
  letter-spacing: -0.01em;
}
.brand-ver {
  background-color: alpha(@accent_bg_color, 0.16);
  color: @accent_color;
  border-radius: 6px;
  padding: 1px 7px;
  font-size: 0.72em;
  font-weight: 700;
}
.nav-list {
  background: transparent;
  padding: 6px 8px;
}
.nav-list > row {
  border-radius: 10px;
  margin-bottom: 3px;
  padding: 8px 10px;
  transition: background-color 140ms cubic-bezier(0.23, 1, 0.32, 1);
}
.nav-count {
  background-color: alpha(currentColor, 0.09);
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 0.75em;
  font-weight: 700;
}
.sidebar-footer {
  padding: 12px 14px;
  border-top: 1px solid alpha(currentColor, 0.08);
}

/* Tactile Press Feedback (Emil Kowalski principle: explicit properties, <200ms ease-out) */
.tactile {
  transition: transform 140ms cubic-bezier(0.23, 1, 0.32, 1),
              background-color 150ms cubic-bezier(0.23, 1, 0.32, 1),
              border-color 150ms cubic-bezier(0.23, 1, 0.32, 1),
              box-shadow 150ms cubic-bezier(0.23, 1, 0.32, 1);
}
.tactile:active {
  transform: scale(0.97);
}

/* Drop Stage Workbench */
.drop-stage {
  background-color: @card_bg_color;
  border: 1.5px dashed alpha(@accent_color, 0.42);
  border-radius: 18px;
  padding: 26px 28px;
  transition: border-color 160ms cubic-bezier(0.23, 1, 0.32, 1),
              background-color 160ms cubic-bezier(0.23, 1, 0.32, 1),
              box-shadow 160ms cubic-bezier(0.23, 1, 0.32, 1);
}
.drop-stage:hover, .drop-stage-active {
  border-color: @accent_color;
  background-color: alpha(@accent_bg_color, 0.05);
  box-shadow: 0 8px 24px alpha(black, 0.08);
}
.stage-headline {
  font-size: 1.45em;
  font-weight: 800;
  letter-spacing: -0.015em;
}
.stage-sub {
  font-size: 0.94em;
  opacity: 0.74;
}

/* Format Capabilities Strip */
.cap-card {
  background-color: @card_bg_color;
  border: 1px solid alpha(currentColor, 0.08);
  border-radius: 14px;
  padding: 13px 15px;
}
.cap-dot-blue {
  background-color: #3b82f6;
  border-radius: 999px;
  min-width: 10px;
  min-height: 10px;
}
.cap-dot-amber {
  background-color: #f59e0b;
  border-radius: 999px;
  min-width: 10px;
  min-height: 10px;
}
.cap-dot-emerald {
  background-color: #10b981;
  border-radius: 999px;
  min-width: 10px;
  min-height: 10px;
}

/* Staged Package Header & 4-Step Pipeline */
.staged-card {
  background-color: @card_bg_color;
  border: 1px solid alpha(@accent_color, 0.32);
  border-radius: 16px;
  padding: 16px 18px;
}
.staged-title {
  font-size: 1.16em;
  font-weight: 800;
}
.pipeline-bar {
  background-color: @card_bg_color;
  border: 1px solid alpha(currentColor, 0.08);
  border-radius: 14px;
  padding: 12px 16px;
}
.step-chip {
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 0.8em;
  font-weight: 700;
  background-color: alpha(currentColor, 0.05);
  color: alpha(currentColor, 0.55);
  transition: background-color 160ms cubic-bezier(0.23, 1, 0.32, 1),
              color 160ms cubic-bezier(0.23, 1, 0.32, 1);
}
.step-chip-active {
  background-color: alpha(@accent_bg_color, 0.18);
  color: @accent_color;
}
.step-chip-done {
  background-color: alpha(@success_color, 0.16);
  color: @success_color;
}
.step-chip-error {
  background-color: alpha(@error_color, 0.16);
  color: @error_color;
}

/* Status Banner Card */
.status-card {
  background-color: @card_bg_color;
  border-radius: 14px;
  padding: 12px 16px;
  border: 1px solid alpha(currentColor, 0.08);
  transition: border-color 160ms cubic-bezier(0.23, 1, 0.32, 1),
              background-color 160ms cubic-bezier(0.23, 1, 0.32, 1);
}
.status-card.status-success {
  border-color: alpha(@success_color, 0.48);
  background-color: alpha(@success_color, 0.08);
}
.status-card.status-error {
  border-color: alpha(@error_color, 0.48);
  background-color: alpha(@error_color, 0.08);
}
.status-card.status-busy {
  border-color: alpha(@accent_color, 0.48);
}
.status-icon-success { color: @success_color; }
.status-icon-error { color: @error_color; }
.status-icon-idle { color: @accent_color; }

/* App Library Cards */
.app-card {
  background-color: @card_bg_color;
  border-radius: 16px;
  border: 1.5px solid alpha(currentColor, 0.08);
  padding: 14px;
  transition: border-color 150ms cubic-bezier(0.23, 1, 0.32, 1),
              box-shadow 150ms cubic-bezier(0.23, 1, 0.32, 1),
              transform 130ms cubic-bezier(0.23, 1, 0.32, 1);
}
.app-card:hover {
  border-color: alpha(@accent_color, 0.45);
  box-shadow: 0 6px 18px alpha(black, 0.09);
}
.app-card-selected {
  border-color: @accent_color;
  background-color: alpha(@accent_bg_color, 0.05);
}
.app-icon-plate {
  background-color: alpha(currentColor, 0.045);
  border: 1px solid alpha(currentColor, 0.06);
  border-radius: 13px;
  padding: 7px;
}
.app-title {
  font-size: 1.02em;
  font-weight: 800;
}
.app-path {
  font-size: 0.78em;
  opacity: 0.62;
}
.pin-active {
  color: #f59e0b;
}

/* Right Master-Detail Inspector Pane */
.inspector-pane {
  background-color: @card_bg_color;
  border-left: 1px solid alpha(currentColor, 0.09);
  padding: 16px;
}
.inspector-title {
  font-size: 1.15em;
  font-weight: 800;
}
.flag-chip {
  font-size: 0.76em;
  padding: 3px 9px;
  border-radius: 999px;
}

/* Downloads Inbox Cards */
.inbox-row {
  background-color: @card_bg_color;
  border: 1px solid alpha(currentColor, 0.08);
  border-radius: 14px;
  padding: 12px 15px;
  transition: border-color 150ms cubic-bezier(0.23, 1, 0.32, 1);
}
.inbox-row:hover {
  border-color: alpha(@accent_color, 0.45);
}

/* System Health Cards */
.health-panel {
  background-color: @card_bg_color;
  border: 1px solid alpha(currentColor, 0.08);
  border-radius: 16px;
  padding: 18px;
}
.metric-big {
  font-size: 1.55em;
  font-weight: 900;
  letter-spacing: -0.02em;
}

/* Activity Log */
.log-card {
  background-color: alpha(currentColor, 0.03);
  border-radius: 10px;
  margin: 4px 12px 12px 12px;
  border: 1px solid alpha(currentColor, 0.07);
}
.log-view, .log-view > text {
  background-color: transparent;
  font-size: 0.88em;
}

/* Global Drop Overlay */
.drop-tint {
  background-color: alpha(@accent_bg_color, 0.18);
}
.drop-card {
  background-color: @card_bg_color;
  border: 2px solid @accent_color;
  border-radius: 20px;
  padding: 32px 44px;
  box-shadow: 0 16px 40px alpha(black, 0.24);
}

/* Semantic Pills */
.badge {
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 0.74em;
  font-weight: 700;
}
.badge-appimage {
  background-color: alpha(#3b82f6, 0.15);
  color: #3b82f6;
}
.badge-deb {
  background-color: alpha(#f59e0b, 0.17);
  color: #d97706;
}
.badge-rpm {
  background-color: alpha(#10b981, 0.16);
  color: #059669;
}
.badge-neutral {
  background-color: alpha(currentColor, 0.08);
  color: alpha(currentColor, 0.75);
}
.badge-ok {
  background-color: alpha(@success_color, 0.16);
  color: @success_color;
}
.badge-missing {
  background-color: alpha(@error_color, 0.16);
  color: @error_color;
}
.destructive-icon:hover {
  color: @error_color;
  background-color: alpha(@error_color, 0.12);
}
.keycap {
  background-color: alpha(currentColor, 0.08);
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 0.84em;
  font-weight: 600;
}
flowboxchild {
  padding: 0;
  background: transparent;
}
flowboxchild:selected {
  background: transparent;
}
"""


# ----------------------------------------------------------------- persistence

def _load_settings() -> dict:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_settings(data: dict) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    except OSError:
        pass


def _apply_theme_scheme(choice: str) -> None:
    manager = Adw.StyleManager.get_default()
    scheme = {
        'light': Adw.ColorScheme.FORCE_LIGHT,
        'dark': Adw.ColorScheme.FORCE_DARK,
    }.get(choice, Adw.ColorScheme.DEFAULT)
    manager.set_color_scheme(scheme)


# -------------------------------------------------------------- custom canvases

class DropReticleCanvas(Gtk.DrawingArea):
    """Precision vector package reticle rendered with Cairo."""

    def __init__(self, size: int = 92):
        super().__init__(content_width=size, content_height=size, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self._active = False
        self.set_draw_func(self._draw)

    def set_active(self, active: bool):
        if self._active != active:
            self._active = active
            self.queue_draw()

    def _draw(self, _area, cr: cairo.Context, width: int, height: int):
        is_dark = Adw.StyleManager.get_default().get_dark()
        cx, cy = width / 2.0, height / 2.0
        r = min(width, height) / 2.0 - 4.0

        # Soft radial accent disc
        pat = cairo.RadialGradient(cx, cy, 4, cx, cy, r)
        alpha_inner = 0.26 if self._active else (0.18 if is_dark else 0.13)
        pat.add_color_stop_rgba(0.0, 0.23, 0.51, 0.96, alpha_inner)
        pat.add_color_stop_rgba(1.0, 0.23, 0.51, 0.96, 0.0)
        cr.set_source(pat)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()

        # Technical corner brackets
        b = r * 0.76
        arm = 9.0
        cr.set_line_width(2.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(0.23, 0.51, 0.96, 0.85 if self._active else 0.45)
        for sx in (-1, 1):
            for sy in (-1, 1):
                x0, y0 = cx + sx * b, cy + sy * b
                cr.move_to(x0 - sx * arm, y0)
                cr.line_to(x0, y0)
                cr.line_to(x0, y0 - sy * arm)
                cr.stroke()

        # Isometric package cube in center
        s = r * 0.42
        dx = s * 0.866
        dy = s * 0.5

        # Top face
        cr.move_to(cx, cy - s)
        cr.line_to(cx + dx, cy - s + dy)
        cr.line_to(cx, cy - s + 2 * dy)
        cr.line_to(cx - dx, cy - s + dy)
        cr.close_path()
        cr.set_source_rgba(0.38, 0.65, 0.98, 0.95)
        cr.fill()

        # Left face
        cr.move_to(cx - dx, cy - s + dy)
        cr.line_to(cx, cy - s + 2 * dy)
        cr.line_to(cx, cy + s)
        cr.line_to(cx - dx, cy + s - dy)
        cr.close_path()
        cr.set_source_rgba(0.23, 0.51, 0.96, 0.92)
        cr.fill()

        # Right face
        cr.move_to(cx + dx, cy - s + dy)
        cr.line_to(cx, cy - s + 2 * dy)
        cr.line_to(cx, cy + s)
        cr.line_to(cx + dx, cy + s - dy)
        cr.close_path()
        cr.set_source_rgba(0.15, 0.39, 0.92, 0.92)
        cr.fill()


class SegmentedStorageBar(Gtk.DrawingArea):
    """Hardware-instrument segmented horizontal bar drawn via Cairo."""

    def __init__(self, height: int = 12):
        super().__init__(content_height=height, hexpand=True)
        self._segments: list[tuple[float, tuple[float, float, float]]] = []
        self.set_draw_func(self._draw)

    def set_values(self, appimage_bytes: int, deb_bytes: int, other_bytes: int):
        total = max(1, appimage_bytes + deb_bytes + other_bytes)
        segs = []
        if appimage_bytes > 0:
            segs.append((appimage_bytes / total, (0.231, 0.510, 0.965)))  # Cobalt
        if deb_bytes > 0:
            segs.append((deb_bytes / total, (0.961, 0.620, 0.043)))       # Amber
        if other_bytes > 0:
            segs.append((other_bytes / total, (0.392, 0.455, 0.545)))     # Slate
        self._segments = segs
        self.queue_draw()

    @staticmethod
    def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float):
        r = min(r, w / 2.0, h / 2.0)
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _draw(self, _area, cr: cairo.Context, width: int, height: int):
        is_dark = Adw.StyleManager.get_default().get_dark()
        radius = height / 2.0

        # Track background
        self._rounded_rect(cr, 0, 0, width, height, radius)
        cr.set_source_rgba(1, 1, 1, 0.09) if is_dark else cr.set_source_rgba(0, 0, 0, 0.08)
        cr.fill()

        if not self._segments:
            return

        # Clip to pill track
        self._rounded_rect(cr, 0, 0, width, height, radius)
        cr.clip()

        x = 0.0
        gap = 2.0 if len(self._segments) > 1 else 0.0
        usable = max(0.0, width - gap * (len(self._segments) - 1))
        for idx, (ratio, rgb) in enumerate(self._segments):
            seg_w = max(4.0, usable * ratio)
            if idx == len(self._segments) - 1:
                seg_w = max(4.0, width - x)
            cr.rectangle(x, 0, seg_w, height)
            cr.set_source_rgb(*rgb)
            cr.fill()
            x += seg_w + gap


# ------------------------------------------------------------------ utilities

def _button_with_icon(label: str, icon_name: str) -> Gtk.Button:
    button = Gtk.Button()
    button.set_child(Adw.ButtonContent(icon_name=icon_name, label=label))
    button.add_css_class('tactile')
    return button


def _make_badge(text: str, css_class: str) -> Gtk.Label:
    label = Gtk.Label(label=text, valign=Gtk.Align.CENTER)
    label.add_css_class('badge')
    label.add_css_class(css_class)
    return label


def _make_logo_image(pixel_size: int) -> Gtk.Image:
    if LOGO_PATH.is_file():
        img = Gtk.Image.new_from_file(str(LOGO_PATH))
        img.set_pixel_size(pixel_size)
        return img
    return Gtk.Image(icon_name='appforge', pixel_size=pixel_size)


def _pretty_path(path_value) -> str:
    text = str(path_value or '')
    home = str(Path.home())
    if text == home:
        return '~'
    if text.startswith(home + '/'):
        return '~' + text[len(home):]
    return text


def _relative_time(mtime: float) -> str:
    delta = max(0, int(time.time() - mtime))
    if delta < 60:
        return 'just now'
    if delta < 3600:
        return f'{delta // 60}m ago'
    if delta < 86400:
        return f'{delta // 3600}h ago'
    return f'{delta // 86400}d ago'


def _dir_or_file_size(path_str: str) -> int:
    if not path_str:
        return 0
    p = Path(path_str)
    try:
        if p.is_file():
            return p.stat().st_size
        if p.is_dir():
            total = 0
            for child in p.rglob('*'):
                if child.is_file() and not child.is_symlink():
                    try:
                        total += child.stat().st_size
                    except OSError:
                        pass
            return total
    except OSError:
        pass
    return 0


def _app_footprint(app: InstalledApp) -> int:
    if app.kind == 'deb-local' and app.install_dir:
        return _dir_or_file_size(app.install_dir)
    return _dir_or_file_size(app.exec_path)


# --------------------------------------------------------------- main window

class AppForgeWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, initial_files: list[Path] | None = None):
        super().__init__(application=app, title='AppForge')
        # Sized specifically to fit 1366x768 displays comfortably while scaling cleanly on larger monitors
        self.set_default_size(1060, 680)
        self.set_size_request(560, 440)
        self.set_icon_name('appforge')

        self.settings = _load_settings()
        self.view_mode = self.settings.get('view_mode', 'grid')
        if self.view_mode not in ('grid', 'list'):
            self.view_mode = 'grid'
        raw_pins = self.settings.get('pinned_ids', [])
        self.pinned_ids: set[str] = set(raw_pins) if isinstance(raw_pins, list) else set()

        self.selected_files: list[Path] = []
        self.last_rpm: Path | None = None
        self.last_installed_app: InstalledApp | None = None
        self.inspected_app: InstalledApp | None = None
        self._inspector_custom_icon: Path | None = None
        self.busy = False
        self.apps: list[InstalledApp] = []
        self.downloads_cache: list[tuple[float, int, Path]] = []
        self._size_cache: dict[str, int] = {}
        self._refreshing = False
        self._refresh_serial = 0
        self._inspect_serial = 0
        self._pulse_source = None

        self.connect('close-request', self._on_close_request)
        self._install_actions()
        self._build_ui()

        saved_theme = self.settings.get('theme', 'system')
        _apply_theme_scheme(saved_theme)
        self._update_theme_toggle_icon()

        self._refresh_downloads_inbox()
        self._refresh_installed_list()
        self._refresh_health_page()
        if initial_files:
            self._set_selected_files(initial_files)

    # ---------------------------------------------------------------- actions

    def _install_actions(self):
        for name, callback in (
            ('refresh', self._on_refresh_action),
            ('choose-file', lambda: self._on_pick_file()),
            ('search', self._on_search_action),
            ('open-applications-folder', self._on_open_apps_folder),
            ('rebuild-caches', self._on_rebuild_caches),
            ('shortcuts', self._show_shortcuts),
            ('clear-selection', self._on_escape),
            ('nav-install', lambda: self._switch_workspace('install')),
            ('nav-downloads', lambda: self._switch_workspace('downloads')),
            ('nav-library', lambda: self._switch_workspace('library')),
            ('nav-health', lambda: self._switch_workspace('health')),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', lambda _action, _param, cb=callback: cb())
            self.add_action(action)

        saved_theme = self.settings.get('theme', 'system')
        if saved_theme not in ('system', 'light', 'dark'):
            saved_theme = 'system'
        self.theme_action = Gio.SimpleAction.new_stateful(
            'theme', GLib.VariantType.new('s'), GLib.Variant.new_string(saved_theme)
        )
        self.theme_action.connect('change-state', self._on_theme_changed)
        self.add_action(self.theme_action)

    def _on_escape(self):
        current = self.workspace_stack.get_visible_child_name()
        if current == 'library' and self.inspector_revealer.get_reveal_child():
            self._close_inspector()
        elif current == 'install' and self.selected_files:
            self._clear_selection()

    def _on_theme_changed(self, action, value):
        choice = value.get_string()
        action.set_state(value)
        self.settings['theme'] = choice
        _save_settings(self.settings)
        _apply_theme_scheme(choice)
        self._update_theme_toggle_icon()
        self.reticle_canvas.queue_draw()
        self.sidebar_storage_bar.queue_draw()
        self.health_storage_bar.queue_draw()

    def _on_quick_theme_toggle(self, _btn):
        manager = Adw.StyleManager.get_default()
        next_choice = 'light' if manager.get_dark() else 'dark'
        self.theme_action.change_state(GLib.Variant.new_string(next_choice))

    def _update_theme_toggle_icon(self):
        if hasattr(self, 'theme_toggle_btn'):
            is_dark = Adw.StyleManager.get_default().get_dark()
            self.theme_toggle_btn.set_icon_name(
                'weather-clear-symbolic' if is_dark else 'weather-clear-night-symbolic'
            )
            self.theme_toggle_btn.set_tooltip_text(
                'Switch to Light theme' if is_dark else 'Switch to Dark theme'
            )

    def _on_refresh_action(self):
        self._refresh_downloads_inbox()
        self._refresh_installed_list()
        self._refresh_health_page()

    def _on_search_action(self):
        self._switch_workspace('library')
        self.search_entry.grab_focus()

    def _on_open_apps_folder(self):
        folder = APPS_DIR if APPS_DIR.is_dir() else Path.home()
        try:
            Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)
        except Exception as exc:
            self._toast(f'Could not open folder: {exc}')

    def _on_rebuild_caches(self):
        if self.busy:
            return
        self._start_operation(
            refresh_desktop_caches,
            'Rebuilding desktop and icon caches…',
            lambda _: 'Desktop and icon caches rebuilt',
        )

    # ------------------------------------------------------------ shell & nav

    def _build_ui(self):
        self.split_view = Adw.OverlaySplitView(
            min_sidebar_width=210,
            max_sidebar_width=240,
            sidebar_width_fraction=0.22,
        )
        self.split_view.set_sidebar(self._build_sidebar())
        self.split_view.set_content(self._build_main_area())

        overlay = Gtk.Overlay()
        overlay.set_child(self.split_view)
        overlay.add_overlay(self._build_drop_overlay())
        self.set_content(overlay)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect('drop', self._on_drop)
        self.add_controller(drop)

        motion = Gtk.DropControllerMotion()
        motion.connect('enter', self._on_drag_enter)
        motion.connect('leave', self._on_drag_leave)
        self.add_controller(motion)

        self._add_breakpoint()
        self._switch_workspace('install')

    def _on_drag_enter(self, *_args):
        if not self.busy:
            self.drop_overlay.set_visible(True)
            self.reticle_canvas.set_active(True)

    def _on_drag_leave(self, *_args):
        self.drop_overlay.set_visible(False)
        self.reticle_canvas.set_active(False)

    def _add_breakpoint(self):
        if not hasattr(Adw, 'Breakpoint'):
            return
        try:
            bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 780sp'))
            bp.add_setter(self.split_view, 'collapsed', True)
            bp.add_setter(self.sidebar_toggle_btn, 'visible', True)
            self.add_breakpoint(bp)
        except (AttributeError, TypeError, GLib.Error):
            pass

    def _build_sidebar(self) -> Gtk.Widget:
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)

        brand = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        brand.add_css_class('sidebar-brand')
        brand.append(_make_logo_image(24))
        name_lbl = Gtk.Label(label='AppForge')
        name_lbl.add_css_class('brand-name')
        brand.append(name_lbl)
        ver_lbl = Gtk.Label(label='4.0')
        ver_lbl.add_css_class('brand-ver')
        brand.append(ver_lbl)
        header.set_title_widget(brand)
        toolbar.add_top_bar(header)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.nav_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, vexpand=True)
        self.nav_list.add_css_class('navigation-sidebar')
        self.nav_list.add_css_class('nav-list')

        self._nav_rows: dict[str, Gtk.ListBoxRow] = {}
        self.nav_badges: dict[str, Gtk.Label] = {}

        nav_items = (
            ('install', 'Install Package', 'system-software-install-symbolic', False),
            ('downloads', 'Downloads Inbox', 'folder-download-symbolic', True),
            ('library', 'App Library', 'view-app-grid-symbolic', True),
            ('health', 'System & Health', 'utilities-system-monitor-symbolic', False),
        )
        for key, label, icon_name, has_count in nav_items:
            row = Gtk.ListBoxRow()
            row.nav_key = key
            hbox = Gtk.Box(spacing=10)
            hbox.append(Gtk.Image(icon_name=icon_name, pixel_size=18))
            lbl = Gtk.Label(label=label, xalign=0, hexpand=True)
            hbox.append(lbl)
            if has_count:
                cnt = Gtk.Label(label='0', visible=False)
                cnt.add_css_class('nav-count')
                hbox.append(cnt)
                self.nav_badges[key] = cnt
            row.set_child(hbox)
            self.nav_list.append(row)
            self._nav_rows[key] = row

        self.nav_list.connect('row-selected', self._on_nav_row_selected)
        body.append(self.nav_list)

        # Sidebar storage mini-gauge footer
        footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        footer.add_css_class('sidebar-footer')
        foot_top = Gtk.Box(spacing=6)
        foot_title = Gtk.Label(label='Local Library', xalign=0, hexpand=True)
        foot_title.add_css_class('caption')
        foot_title.add_css_class('dim-label')
        self.sidebar_size_lbl = Gtk.Label(label='0 MB', xalign=1)
        self.sidebar_size_lbl.add_css_class('caption')
        self.sidebar_size_lbl.add_css_class('heading')
        foot_top.append(foot_title)
        foot_top.append(self.sidebar_size_lbl)
        footer.append(foot_top)

        self.sidebar_storage_bar = SegmentedStorageBar(height=8)
        footer.append(self.sidebar_storage_bar)
        body.append(footer)

        toolbar.set_content(body)
        return toolbar

    def _build_main_area(self) -> Gtk.Widget:
        self.main_toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        self.sidebar_toggle_btn = Gtk.Button(
            icon_name='sidebar-show-symbolic',
            tooltip_text='Toggle navigation sidebar',
            visible=False,
        )
        self.sidebar_toggle_btn.connect(
            'clicked',
            lambda *_: self.split_view.set_show_sidebar(not self.split_view.get_show_sidebar()),
        )
        header.pack_start(self.sidebar_toggle_btn)

        self.header_title = Adw.WindowTitle(title='Install Package', subtitle='Stage .AppImage, .deb, or .rpm files')
        header.set_title_widget(self.header_title)

        header.pack_end(self._build_menu())
        self.theme_toggle_btn = Gtk.Button(
            icon_name='weather-clear-night-symbolic',
            tooltip_text='Toggle Light / Dark theme',
        )
        self.theme_toggle_btn.connect('clicked', self._on_quick_theme_toggle)
        header.pack_end(self.theme_toggle_btn)

        quick_open = _button_with_icon('Open…', 'document-open-symbolic')
        quick_open.set_tooltip_text('Browse local packages (Ctrl+O)')
        quick_open.connect('clicked', lambda *_: self._on_pick_file())
        header.pack_end(quick_open)

        self.main_toolbar.add_top_bar(header)

        content_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.fuse_banner = Adw.Banner(
            title='FUSE 2 is not installed. Older AppImages require fuse-libs to run.',
            button_label='Install fuse-libs',
        )
        self.fuse_banner.set_revealed(not has_fuse2())
        self.fuse_banner.connect('button-clicked', self._on_install_fuse)
        content_col.append(self.fuse_banner)

        # Instant workspace switching (no slow animation on keyboard/sidebar navigation)
        self.workspace_stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.NONE)
        self.workspace_stack.add_named(self._build_install_workspace(), 'install')
        self.workspace_stack.add_named(self._build_downloads_workspace(), 'downloads')
        self.workspace_stack.add_named(self._build_library_workspace(), 'library')
        self.workspace_stack.add_named(self._build_health_workspace(), 'health')

        self.toast_overlay = Adw.ToastOverlay(vexpand=True)
        self.toast_overlay.set_child(self.workspace_stack)
        content_col.append(self.toast_overlay)

        self.main_toolbar.set_content(content_col)
        return self.main_toolbar

    def _on_nav_row_selected(self, _listbox, row):
        if row is not None and hasattr(row, 'nav_key'):
            self._activate_workspace_UI(row.nav_key)
            if self.split_view.get_collapsed():
                self.split_view.set_show_sidebar(False)

    def _switch_workspace(self, key: str):
        row = self._nav_rows.get(key)
        if row is not None and self.nav_list.get_selected_row() is not row:
            self.nav_list.select_row(row)
        else:
            self._activate_workspace_UI(key)

    def _activate_workspace_UI(self, key: str):
        titles = {
            'install': ('Install Package', 'Drop or browse .AppImage, .deb, and .rpm packages'),
            'downloads': ('Downloads Inbox', _pretty_path(DOWNLOADS_DIR)),
            'library': ('App Library', 'Launch, pin, and configure your integrated apps'),
            'health': ('System & Health', 'Fedora runtime readiness and storage breakdown'),
        }
        title, sub = titles.get(key, ('AppForge', ''))
        self.header_title.set_title(title)
        self.header_title.set_subtitle(sub)
        self.workspace_stack.set_visible_child_name(key)

    def _build_menu(self):
        menu = Gio.Menu()

        actions_sec = Gio.Menu()
        actions_sec.append('Browse Package…', 'win.choose-file')
        actions_sec.append('Refresh All', 'win.refresh')
        actions_sec.append('Open ~/Applications', 'win.open-applications-folder')
        actions_sec.append('Rebuild Menu & Icon Cache', 'win.rebuild-caches')
        menu.append_section(None, actions_sec)

        appearance = Gio.Menu()
        appearance.append('Follow System', 'win.theme::system')
        appearance.append('Light', 'win.theme::light')
        appearance.append('Dark', 'win.theme::dark')
        appearance_sec = Gio.Menu()
        appearance_sec.append_submenu('Appearance', appearance)
        menu.append_section(None, appearance_sec)

        help_sec = Gio.Menu()
        help_sec.append('Keyboard Shortcuts', 'win.shortcuts')
        help_sec.append('About AppForge', 'app.about')
        menu.append_section(None, help_sec)
        return Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu, tooltip_text='Main menu')

    def _build_drop_overlay(self):
        tint = Gtk.Box(hexpand=True, vexpand=True)
        tint.add_css_class('drop-tint')
        card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10,
            halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
        )
        card.add_css_class('drop-card')
        card.append(_make_logo_image(56))
        title = Gtk.Label(label='Release to stage packages')
        title.add_css_class('title-2')
        hint = Gtk.Label(label='Supports single or multiple .AppImage, .deb, and .rpm files')
        hint.add_css_class('dim-label')
        card.append(title)
        card.append(hint)
        stage = Gtk.Overlay()
        stage.set_child(tint)
        stage.add_overlay(card)
        stage.set_can_target(False)
        stage.set_can_focus(False)
        stage.set_visible(False)
        self.drop_overlay = stage
        return stage

    # ---------------------------------------------------- workspace 1: install

    def _build_install_workspace(self) -> Gtk.Widget:
        self.install_stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=150)
        self.install_stack.add_named(self._build_install_empty(), 'empty')
        self.install_stack.add_named(self._build_install_staged(), 'selected')
        self.install_stack.set_visible_child_name('empty')
        return self.install_stack

    def _build_install_empty(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, valign=Gtk.Align.CENTER)
        clamp = Adw.Clamp(
            maximum_size=760, margin_top=18, margin_bottom=20,
            margin_start=20, margin_end=20, tightening_threshold=560,
        )
        clamp.set_child(outer)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        # Interactive Cairo Drop Stage
        stage = Gtk.Box(spacing=22, valign=Gtk.Align.CENTER)
        stage.add_css_class('drop-stage')

        self.reticle_canvas = DropReticleCanvas(size=92)
        stage.append(self.reticle_canvas)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True, valign=Gtk.Align.CENTER)
        headline = Gtk.Label(label='Drop Linux packages to integrate', xalign=0, wrap=True)
        headline.add_css_class('stage-headline')
        col.append(headline)

        sub = Gtk.Label(
            label='Drag one or more .AppImage, .deb, or .rpm files into this window, or choose from disk. '
                  'AppImages and local Debian packages install inside your home folder without root access.',
            xalign=0, wrap=True,
        )
        sub.add_css_class('stage-sub')
        col.append(sub)

        btn_row = Gtk.Box(spacing=10, margin_top=8)
        browse = _button_with_icon('Choose Packages…', 'document-open-symbolic')
        browse.add_css_class('suggested-action')
        browse.add_css_class('pill')
        browse.connect('clicked', lambda *_: self._on_pick_file())
        btn_row.append(browse)

        self.inbox_jump_btn = _button_with_icon('Check Downloads', 'folder-download-symbolic')
        self.inbox_jump_btn.add_css_class('pill')
        self.inbox_jump_btn.connect('clicked', lambda *_: self._switch_workspace('downloads'))
        btn_row.append(self.inbox_jump_btn)

        col.append(btn_row)
        stage.append(col)
        outer.append(stage)

        # Compact 3-column Format Capabilities Strip
        caps = Gtk.Box(spacing=12, homogeneous=True)
        for dot_cls, fmt, detail in (
            ('cap-dot-blue', 'AppImage', 'Extracts icon, sets +x, moves to ~/Applications & adds launcher'),
            ('cap-dot-amber', 'Debian (.deb)', 'Extracts locally with zero sudo, or converts to Fedora RPM'),
            ('cap-dot-emerald', 'Fedora (.rpm)', 'Reads RPM metadata and installs system-wide via dnf'),
        ):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            card.add_css_class('cap-card')
            top = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
            dot = Gtk.Box(valign=Gtk.Align.CENTER)
            dot.add_css_class(dot_cls)
            top.append(dot)
            t = Gtk.Label(label=fmt, xalign=0)
            t.add_css_class('heading')
            top.append(t)
            card.append(top)
            d = Gtk.Label(label=detail, xalign=0, wrap=True)
            d.add_css_class('caption')
            d.add_css_class('dim-label')
            card.append(d)
            caps.append(card)
        outer.append(caps)

        # Inline quick-pick strip for top 3 recent downloads
        self.quick_recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        outer.append(self.quick_recent_box)

        return scroll

    def _build_install_staged(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp = Adw.Clamp(
            maximum_size=760, margin_top=18, margin_bottom=20,
            margin_start=20, margin_end=20, tightening_threshold=560,
        )
        clamp.set_child(box)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        # Staged package summary card
        staged = Gtk.Box(spacing=14, valign=Gtk.Align.CENTER)
        staged.add_css_class('staged-card')

        self.file_icon = Gtk.Image(icon_name='package-x-generic-symbolic', pixel_size=36)
        self.file_icon.add_css_class('file-icon')
        staged.append(self.file_icon)

        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        title_row = Gtk.Box(spacing=8)
        self.file_title_lbl = Gtk.Label(label='No package staged', xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.file_title_lbl.add_css_class('staged-title')
        title_row.append(self.file_title_lbl)
        self.file_kind_badge = _make_badge('Package', 'badge-appimage')
        title_row.append(self.file_kind_badge)
        info_col.append(title_row)

        self.file_sub_lbl = Gtk.Label(label='', xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.file_sub_lbl.add_css_class('caption')
        self.file_sub_lbl.add_css_class('dim-label')
        info_col.append(self.file_sub_lbl)

        self.inspect_lbl = Gtk.Label(label='', xalign=0, wrap=True, visible=False)
        self.inspect_lbl.add_css_class('caption')
        info_col.append(self.inspect_lbl)
        staged.append(info_col)

        btns = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        self.pick_btn = _button_with_icon('Change…', 'document-open-symbolic')
        self.pick_btn.connect('clicked', lambda *_: self._on_pick_file())
        btns.append(self.pick_btn)
        clear_btn = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Unstage package (Esc)')
        clear_btn.add_css_class('flat')
        clear_btn.connect('clicked', lambda *_: self._clear_selection())
        btns.append(clear_btn)
        staged.append(btns)
        box.append(staged)

        # 4-Stage Visual Pipeline Bar
        pipe = Gtk.Box(spacing=8, homogeneous=True)
        pipe.add_css_class('pipeline-bar')
        self.pipeline_chips: list[Gtk.Label] = []
        for step_label in ('1 · Verify', '2 · Extract', '3 · Integrate', '4 · Ready'):
            chip = Gtk.Label(label=step_label, halign=Gtk.Align.FILL, xalign=0.5)
            chip.add_css_class('step-chip')
            pipe.append(chip)
            self.pipeline_chips.append(chip)
        box.append(pipe)

        self.rpm_banner = Adw.Banner(title='RPM package created', button_label='Install with dnf')
        self.rpm_banner.set_revealed(False)
        self.rpm_banner.connect('button-clicked', lambda *_: self._on_install_last_rpm())
        box.append(self.rpm_banner)

        # Compact Installation Options
        self.options_group = Adw.PreferencesGroup(title='Options')
        self.move_row = Adw.SwitchRow(
            title='Store AppImage in ~/Applications',
            subtitle='Moves the executable into ~/Applications after integration',
            active=True,
        )
        self.sandbox_row = Adw.SwitchRow(
            title='Add --no-sandbox flag',
            subtitle='Enable only for Electron apps that refuse to start without it',
        )
        self.extra_flags_row = Adw.EntryRow(title='Custom launch flags')
        self.extra_flags_row.set_tooltip_text('Example: --ozone-platform=wayland --disable-gpu')
        self.deb_mode_row = Adw.ComboRow(
            title='Debian (.deb) mode',
            subtitle='Extract into ~/.local/share/appforge-apps without administrator rights',
        )
        self.deb_mode_row.set_model(Gtk.StringList.new(['Install locally (no sudo)', 'Convert to Fedora RPM']))
        self.deb_mode_row.connect('notify::selected', lambda *_: self._on_deb_mode_changed())
        for row in (self.move_row, self.sandbox_row, self.extra_flags_row, self.deb_mode_row):
            self.options_group.add(row)
        box.append(self.options_group)

        # Primary CTA + Live Status Bar on one compact horizontal row
        action_bar = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        self.run_btn = _button_with_icon('Install Package', 'system-software-install-symbolic')
        self.run_btn.set_sensitive(False)
        self.run_btn.add_css_class('suggested-action')
        self.run_btn.add_css_class('pill')
        self.run_btn.connect('clicked', lambda *_: self._on_run())
        action_bar.append(self.run_btn)

        self.status_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        self.status_card.add_css_class('status-card')
        top = Gtk.Box(spacing=10)
        self.spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        top.append(self.spinner)
        self.status_icon = Gtk.Image(icon_name='emblem-default-symbolic', pixel_size=16, valign=Gtk.Align.CENTER)
        self.status_icon.add_css_class('status-icon-idle')
        top.append(self.status_icon)
        self.status_label = Gtk.Label(label='Ready to install', xalign=0, wrap=True, hexpand=True)
        top.append(self.status_label)
        self.quick_launch_btn = _button_with_icon('Launch App', 'media-playback-start-symbolic')
        self.quick_launch_btn.add_css_class('suggested-action')
        self.quick_launch_btn.add_css_class('pill')
        self.quick_launch_btn.set_visible(False)
        self.quick_launch_btn.connect('clicked', lambda *_: self._on_quick_launch())
        top.append(self.quick_launch_btn)
        self.status_card.append(top)
        self.progress = Gtk.ProgressBar(visible=False)
        self.status_card.append(self.progress)
        action_bar.append(self.status_card)
        box.append(action_bar)

        # Collapsible Activity Log
        log_group = Adw.PreferencesGroup()
        self.log_expander = Adw.ExpanderRow(
            title='Activity Log',
            subtitle='Command output from extraction and desktop integration',
        )
        self.log_expander.add_prefix(Gtk.Image(icon_name='utilities-terminal-symbolic'))
        copy_btn = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copy log', valign=Gtk.Align.CENTER)
        copy_btn.add_css_class('flat')
        copy_btn.connect('clicked', self._copy_log)
        self.log_expander.add_suffix(copy_btn)
        clear_log = Gtk.Button(icon_name='user-trash-symbolic', tooltip_text='Clear log', valign=Gtk.Align.CENTER)
        clear_log.add_css_class('flat')
        clear_log.connect('clicked', lambda *_: self.log_view.get_buffer().set_text(''))
        self.log_expander.add_suffix(clear_log)

        log_card = Gtk.Box()
        log_card.add_css_class('log-card')
        self.log_scroll = Gtk.ScrolledWindow(min_content_height=120, max_content_height=200, hexpand=True)
        self.log_view = Gtk.TextView(
            editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
            top_margin=8, bottom_margin=8, left_margin=10, right_margin=10,
        )
        self.log_view.add_css_class('log-view')
        self.log_scroll.set_child(self.log_view)
        self.log_placeholder = Gtk.Label(label='No log output yet.')
        self.log_placeholder.add_css_class('dim-label')
        self.log_placeholder.set_valign(Gtk.Align.CENTER)
        self.log_placeholder.set_halign(Gtk.Align.CENTER)
        self.log_placeholder.set_can_target(False)
        log_overlay = Gtk.Overlay(hexpand=True)
        log_overlay.set_child(self.log_scroll)
        log_overlay.add_overlay(self.log_placeholder)
        log_card.append(log_overlay)
        self.log_expander.add_row(log_card)
        log_group.add(self.log_expander)
        self.log_view.get_buffer().connect('changed', lambda *_: self._update_log_placeholder())
        self._update_log_placeholder()
        box.append(log_group)
        return scroll

    def _set_pipeline_stage(self, stage_index: int, failed: bool = False):
        """stage_index: 0=staged(step 1 active), 1=extracting, 2=integrating, 4=all done."""
        for idx, chip in enumerate(self.pipeline_chips):
            for cls in ('step-chip-active', 'step-chip-done', 'step-chip-error'):
                chip.remove_css_class(cls)
            if failed and idx == stage_index:
                chip.add_css_class('step-chip-error')
            elif idx < stage_index:
                chip.add_css_class('step-chip-done')
            elif idx == stage_index:
                chip.add_css_class('step-chip-active')

    # -------------------------------------------------- workspace 2: downloads

    def _build_downloads_workspace(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp = Adw.Clamp(
            maximum_size=820, margin_top=18, margin_bottom=22,
            margin_start=20, margin_end=20, tightening_threshold=580,
        )
        clamp.set_child(box)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        bar = Gtk.Box(spacing=8)
        desc = Gtk.Label(
            label='Packages detected in ~/Downloads ready for staging or direct installation.',
            xalign=0, hexpand=True, wrap=True,
        )
        desc.add_css_class('dim-label')
        bar.append(desc)

        open_dl = _button_with_icon('Open Downloads', 'folder-open-symbolic')
        open_dl.connect('clicked', lambda *_: self._open_directory(DOWNLOADS_DIR))
        bar.append(open_dl)

        rescan = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Rescan ~/Downloads')
        rescan.connect('clicked', lambda *_: self._refresh_downloads_inbox())
        bar.append(rescan)
        box.append(bar)

        self.downloads_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.append(self.downloads_list_box)
        return scroll

    def _open_directory(self, folder: Path):
        target = folder if folder.is_dir() else Path.home()
        try:
            Gio.AppInfo.launch_default_for_uri(target.as_uri(), None)
        except Exception as exc:
            self._toast(f'Could not open folder: {exc}')

    def _refresh_downloads_inbox(self):
        candidates: list[tuple[float, int, Path]] = []
        if DOWNLOADS_DIR.is_dir():
            try:
                for entry in DOWNLOADS_DIR.iterdir():
                    if entry.is_file() and entry.suffix.lower() in SUPPORTED_SUFFIXES:
                        try:
                            st = entry.stat()
                            if st.st_size > 0:
                                candidates.append((st.st_mtime, st.st_size, entry))
                        except OSError:
                            continue
            except OSError:
                pass
        candidates.sort(key=lambda item: item[0], reverse=True)
        self.downloads_cache = candidates

        # Update sidebar badge + Install jump button
        cnt = len(candidates)
        badge = self.nav_badges.get('downloads')
        if badge is not None:
            badge.set_label(str(cnt))
            badge.set_visible(cnt > 0)
        if hasattr(self, 'inbox_jump_btn'):
            child = self.inbox_jump_btn.get_child()
            if isinstance(child, Adw.ButtonContent):
                child.set_label(f'Downloads ({cnt})' if cnt else 'Downloads Inbox')

        # Populate Install workspace quick-pick strip (top 3)
        while child := self.quick_recent_box.get_first_child():
            self.quick_recent_box.remove(child)
        if candidates:
            hdr = Gtk.Label(label='Waiting in ~/Downloads', xalign=0)
            hdr.add_css_class('heading')
            self.quick_recent_box.append(hdr)
            for mtime, size, path in candidates[:3]:
                self.quick_recent_box.append(self._make_download_card(mtime, size, path, compact=True))
            self.quick_recent_box.set_visible(True)
        else:
            self.quick_recent_box.set_visible(False)

        # Populate Downloads Inbox workspace (all items)
        while child := self.downloads_list_box.get_first_child():
            self.downloads_list_box.remove(child)
        if not candidates:
            empty = Adw.StatusPage(
                icon_name='folder-download-symbolic',
                title='No packages in Downloads',
                description='Any .AppImage, .deb, or .rpm saved to ~/Downloads appears here automatically.',
            )
            browse = _button_with_icon('Browse Another Folder…', 'document-open-symbolic')
            browse.add_css_class('pill')
            browse.set_halign(Gtk.Align.CENTER)
            browse.connect('clicked', lambda *_: self._on_pick_file())
            empty.set_child(browse)
            self.downloads_list_box.append(empty)
            return

        for mtime, size, path in candidates:
            self.downloads_list_box.append(self._make_download_card(mtime, size, path, compact=False))

    def _make_download_card(self, mtime: float, size: int, path: Path, compact: bool) -> Gtk.Widget:
        suf = path.suffix.lower()
        badge_text, badge_cls, icon_name = self._suffix_visuals(suf)

        row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        row.add_css_class('inbox-row')

        ico = Gtk.Image(icon_name=icon_name, pixel_size=26)
        ico.add_css_class('file-icon')
        row.append(ico)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        name_lbl = Gtk.Label(label=path.name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        name_lbl.add_css_class('heading')
        mid.append(name_lbl)

        meta = Gtk.Box(spacing=8)
        meta.append(_make_badge(badge_text, badge_cls))
        sub = Gtk.Label(label=f'{self._format_size(size)}  ·  {_relative_time(mtime)}', xalign=0)
        sub.add_css_class('caption')
        sub.add_css_class('dim-label')
        meta.append(sub)
        mid.append(meta)
        row.append(mid)

        stage_btn = _button_with_icon('Stage' if compact else 'Stage & Configure', 'go-next-symbolic')
        if not compact:
            stage_btn.add_css_class('suggested-action')
        stage_btn.connect('clicked', lambda _b, p=path: self._set_selected_files([p]))
        row.append(stage_btn)
        return row

    # ---------------------------------------------------- workspace 3: library

    def _build_library_workspace(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True, vexpand=True)

        # Left/Main Library Browser
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True,
                           margin_top=14, margin_bottom=16, margin_start=18, margin_end=18)

        tools = Gtk.Box(spacing=8)
        self.search_entry = Gtk.SearchEntry(placeholder_text='Filter by name or path…', hexpand=True)
        self.search_entry.set_tooltip_text('Search applications (Ctrl+F)')
        self.search_entry.connect('search-changed', lambda *_: self._render_installed_list())
        tools.append(self.search_entry)

        self.kind_filter = Gtk.DropDown.new_from_strings(['All formats', 'AppImages', 'Debian', 'Pinned'])
        self.kind_filter.connect('notify::selected', lambda *_: self._render_installed_list())
        tools.append(self.kind_filter)

        self.sort_filter = Gtk.DropDown.new_from_strings(['Name A–Z', 'Format', 'Largest'])
        self.sort_filter.connect('notify::selected', lambda *_: self._render_installed_list())
        tools.append(self.sort_filter)

        view_box = Gtk.Box()
        view_box.add_css_class('linked')
        self.grid_view_btn = Gtk.ToggleButton(
            icon_name='view-grid-symbolic', tooltip_text='Card Grid', active=(self.view_mode == 'grid')
        )
        self.list_view_btn = Gtk.ToggleButton(
            icon_name='view-list-symbolic', tooltip_text='Compact List', active=(self.view_mode == 'list')
        )
        self.list_view_btn.set_group(self.grid_view_btn)
        self.grid_view_btn.connect('toggled', self._on_view_mode_toggled)
        view_box.append(self.grid_view_btn)
        view_box.append(self.list_view_btn)
        tools.append(view_box)

        self.refresh_btn = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Refresh library (Ctrl+R)')
        self.refresh_btn.connect('clicked', lambda *_: self._refresh_installed_list())
        tools.append(self.refresh_btn)
        left_col.append(tools)

        lib_scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.installed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        lib_scroll.set_child(self.installed_box)
        left_col.append(lib_scroll)
        outer.append(left_col)

        # Right Master-Detail Inspector Pane (slides open smoothly without modal blocking)
        self.inspector_revealer = Gtk.Revealer(
            transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT,
            transition_duration=170,
            reveal_child=False,
        )
        self.inspector_revealer.set_child(self._build_inspector_pane())
        outer.append(self.inspector_revealer)
        return outer

    def _build_inspector_pane(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            min_content_width=295,
            max_content_width=320,
            vexpand=True,
        )
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        pane.add_css_class('inspector-pane')
        scroll.set_child(pane)

        # Top header bar of inspector
        top = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.insp_pin_btn = Gtk.ToggleButton(icon_name='starred-symbolic', tooltip_text='Pin to top of library')
        self.insp_pin_btn.add_css_class('flat')
        self.insp_pin_btn.connect('clicked', self._on_toggle_pin_inspected)
        top.append(self.insp_pin_btn)
        top.append(Gtk.Box(hexpand=True))
        close_btn = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Close inspector (Esc)')
        close_btn.add_css_class('flat')
        close_btn.connect('clicked', lambda *_: self._close_inspector())
        top.append(close_btn)
        pane.append(top)

        # App identity block
        id_row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        icon_plate = Gtk.Box(valign=Gtk.Align.CENTER)
        icon_plate.add_css_class('app-icon-plate')
        self.insp_icon = Gtk.Image(pixel_size=48)
        icon_plate.append(self.insp_icon)
        id_row.append(icon_plate)

        id_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        self.insp_title_lbl = Gtk.Label(label='Application', xalign=0, wrap=True)
        self.insp_title_lbl.add_css_class('inspector-title')
        id_col.append(self.insp_title_lbl)
        self.insp_badges_box = Gtk.Box(spacing=6)
        id_col.append(self.insp_badges_box)
        id_row.append(id_col)
        pane.append(id_row)

        # Primary quick actions
        act_row = Gtk.Box(spacing=8)
        self.insp_launch_btn = _button_with_icon('Launch', 'media-playback-start-symbolic')
        self.insp_launch_btn.add_css_class('suggested-action')
        self.insp_launch_btn.set_hexpand(True)
        self.insp_launch_btn.connect('clicked', lambda *_: self.inspected_app and self._on_launch(self.inspected_app))
        act_row.append(self.insp_launch_btn)

        folder_btn = Gtk.Button(icon_name='folder-open-symbolic', tooltip_text='Show in Files')
        folder_btn.connect('clicked', lambda *_: self.inspected_app and self._on_show_folder(self.inspected_app))
        act_row.append(folder_btn)

        copy_path_btn = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copy executable path')
        copy_path_btn.connect('clicked', self._on_copy_inspected_path)
        act_row.append(copy_path_btn)
        pane.append(act_row)

        # Metadata readout
        meta_grp = Adw.PreferencesGroup(title='Details')
        self.insp_size_row = Adw.ActionRow(title='Footprint')
        self.insp_exec_row = Adw.ActionRow(title='Executable')
        self.insp_exec_row.set_subtitle_lines(2)
        self.insp_exec_row.set_subtitle_selectable(True)
        self.insp_desktop_row = Adw.ActionRow(title='Launcher')
        self.insp_desktop_row.set_subtitle_lines(2)
        for r in (self.insp_size_row, self.insp_exec_row, self.insp_desktop_row):
            r.set_use_markup(False)
            meta_grp.add(r)
        pane.append(meta_grp)

        # Inline Shortcut & Flags Editor (shown for AppForge-managed apps)
        self.insp_edit_group = Adw.PreferencesGroup(title='Edit Launcher')
        self.insp_name_entry = Adw.EntryRow(title='Display Name')
        self.insp_flags_entry = Adw.EntryRow(title='Launch Flags')
        self.insp_icon_row = Adw.ActionRow(title='Icon', subtitle='Default')
        self.insp_icon_row.set_use_markup(False)
        pick_ico = Gtk.Button(icon_name='image-x-generic-symbolic', tooltip_text='Choose custom .png/.svg icon',
                              valign=Gtk.Align.CENTER)
        pick_ico.add_css_class('flat')
        pick_ico.connect('clicked', self._on_pick_inspector_icon)
        self.insp_icon_row.add_suffix(pick_ico)
        for r in (self.insp_name_entry, self.insp_flags_entry, self.insp_icon_row):
            self.insp_edit_group.add(r)
        pane.append(self.insp_edit_group)

        # 1-click flag preset chips
        self.insp_presets_box = Gtk.Box(spacing=6)
        for preset in ('--no-sandbox', '--ozone-platform=wayland'):
            chip = Gtk.Button(label=f'+ {preset}')
            chip.add_css_class('flag-chip')
            chip.connect('clicked', lambda _b, flag=preset: self._toggle_inspector_flag(flag))
            self.insp_presets_box.append(chip)
        pane.append(self.insp_presets_box)

        self.insp_save_btn = _button_with_icon('Save Launcher', 'document-save-symbolic')
        self.insp_save_btn.connect('clicked', self._on_save_inspector)
        pane.append(self.insp_save_btn)

        pane.append(Gtk.Separator(margin_top=4, margin_bottom=2))

        self.insp_remove_btn = _button_with_icon('Uninstall Application', 'user-trash-symbolic')
        self.insp_remove_btn.add_css_class('destructive-action')
        self.insp_remove_btn.connect('clicked', lambda *_: self.inspected_app and self._on_uninstall(self.inspected_app))
        pane.append(self.insp_remove_btn)
        return scroll

    def _inspect_app(self, app: InstalledApp):
        self.inspected_app = app
        self._inspector_custom_icon = None
        healthy = is_app_healthy(app)
        size_bytes = self._size_cache.get(app.id, 0)

        self._apply_app_icon(self.insp_icon, app)
        self.insp_title_lbl.set_label(app.name)

        pinned = app.id in self.pinned_ids
        self.insp_pin_btn.set_active(pinned)
        if pinned:
            self.insp_pin_btn.add_css_class('pin-active')
        else:
            self.insp_pin_btn.remove_css_class('pin-active')

        while child := self.insp_badges_box.get_first_child():
            self.insp_badges_box.remove(child)
        self.insp_badges_box.append(
            _make_badge('AppImage' if app.kind == 'appimage' else 'Debian',
                        'badge-appimage' if app.kind == 'appimage' else 'badge-deb')
        )
        self.insp_badges_box.append(
            _make_badge('Ready' if healthy else 'Missing', 'badge-ok' if healthy else 'badge-missing')
        )
        if not app.managed:
            self.insp_badges_box.append(_make_badge('External', 'badge-neutral'))

        self.insp_launch_btn.set_sensitive(healthy)
        self.insp_size_row.set_subtitle(self._format_size(size_bytes) if size_bytes else 'Unknown')
        self.insp_exec_row.set_subtitle(_pretty_path(app.exec_path))
        self.insp_desktop_row.set_subtitle(_pretty_path(app.desktop_file) if app.desktop_file else 'None')

        can_edit = app.managed
        self.insp_edit_group.set_visible(can_edit)
        self.insp_presets_box.set_visible(can_edit)
        self.insp_save_btn.set_visible(can_edit)
        if can_edit:
            self.insp_name_entry.set_text(app.name)
            existing_flags = [
                tok for tok in (app.launch_argv[1:] if len(app.launch_argv) > 1 else [])
                if not tok.startswith('%')
            ]
            self.insp_flags_entry.set_text(' '.join(shlex.quote(tok) for tok in existing_flags))
            self.insp_icon_row.set_subtitle(Path(app.icon_path).name if app.icon_path else 'Default')

        removes_pkg = app.managed and (app.kind != 'appimage' or getattr(app, 'owns_executable', True))
        rm_child = self.insp_remove_btn.get_child()
        if isinstance(rm_child, Adw.ButtonContent):
            rm_child.set_label('Uninstall Application' if removes_pkg else 'Remove Shortcut')

        self.inspector_revealer.set_reveal_child(True)
        self._highlight_selected_card()

    def _close_inspector(self):
        self.inspected_app = None
        self.inspector_revealer.set_reveal_child(False)
        self._highlight_selected_card()

    def _highlight_selected_card(self):
        target_id = self.inspected_app.id if self.inspected_app else None
        for widget in getattr(self, '_rendered_cards', []):
            if getattr(widget, 'app_id', None) == target_id:
                widget.add_css_class('app-card-selected')
            else:
                widget.remove_css_class('app-card-selected')

    def _on_toggle_pin_inspected(self, btn):
        if not self.inspected_app:
            return
        aid = self.inspected_app.id
        if btn.get_active():
            self.pinned_ids.add(aid)
            btn.add_css_class('pin-active')
        else:
            self.pinned_ids.discard(aid)
            btn.remove_css_class('pin-active')
        self.settings['pinned_ids'] = sorted(self.pinned_ids)
        _save_settings(self.settings)
        self._render_installed_list()

    def _on_copy_inspected_path(self, _btn):
        if self.inspected_app:
            self.get_clipboard().set(self.inspected_app.exec_path)
            self._toast('Executable path copied')

    def _toggle_inspector_flag(self, flag: str):
        raw = self.insp_flags_entry.get_text().strip()
        try:
            tokens = shlex.split(raw) if raw else []
        except ValueError:
            tokens = raw.split()
        if flag in tokens:
            tokens = [t for t in tokens if t != flag]
        else:
            tokens.append(flag)
        self.insp_flags_entry.set_text(' '.join(shlex.quote(t) for t in tokens))

    def _on_pick_inspector_icon(self, _btn):
        fd = Gtk.FileDialog(title='Choose custom icon')
        flt = Gtk.FileFilter()
        flt.set_name('Images (.png, .svg)')
        for pat in ('*.png', '*.svg', '*.PNG', '*.SVG'):
            flt.add_pattern(pat)
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        fd.set_filters(store)

        def done(d, res):
            try:
                f = d.open_finish(res)
                if f and f.get_path():
                    self._inspector_custom_icon = Path(f.get_path())
                    self.insp_icon_row.set_subtitle(self._inspector_custom_icon.name)
            except GLib.Error:
                pass
        fd.open(self, None, done)

    def _on_save_inspector(self, _btn):
        if not self.inspected_app or not self.inspected_app.managed:
            return
        new_name = self.insp_name_entry.get_text().strip()
        flags_text = self.insp_flags_entry.get_text().strip()
        try:
            updated = update_app_shortcut(
                self.inspected_app, new_name, flags_text, self._inspector_custom_icon
            )
            self.inspected_app = updated
            self._toast(f'Saved launcher for {updated.name}')
            self._refresh_installed_list()
        except Exception as exc:
            self._toast(f'Could not save launcher: {exc}')

    # ----------------------------------------------------- workspace 4: health

    def _build_health_workspace(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp = Adw.Clamp(
            maximum_size=780, margin_top=18, margin_bottom=22,
            margin_start=20, margin_end=20, tightening_threshold=560,
        )
        clamp.set_child(box)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        # Graphical Cairo Storage Breakdown Panel
        storage_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        storage_panel.add_css_class('health-panel')

        st_top = Gtk.Box(spacing=12, valign=Gtk.Align.END)
        st_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        st_lbl = Gtk.Label(label='Integrated Package Footprint', xalign=0)
        st_lbl.add_css_class('heading')
        st_col.append(st_lbl)
        self.health_summary_lbl = Gtk.Label(label='0 applications integrated', xalign=0)
        self.health_summary_lbl.add_css_class('caption')
        self.health_summary_lbl.add_css_class('dim-label')
        st_col.append(self.health_summary_lbl)
        st_top.append(st_col)

        self.health_total_size_lbl = Gtk.Label(label='0 MB', xalign=1)
        self.health_total_size_lbl.add_css_class('metric-big')
        st_top.append(self.health_total_size_lbl)
        storage_panel.append(st_top)

        self.health_storage_bar = SegmentedStorageBar(height=14)
        storage_panel.append(self.health_storage_bar)

        legend = Gtk.Box(spacing=18)
        self.leg_appimage = self._make_legend_item('cap-dot-blue', 'AppImages: 0 MB')
        self.leg_deb = self._make_legend_item('cap-dot-amber', 'Debian Local: 0 MB')
        self.leg_ext = self._make_legend_item('cap-dot-emerald', 'External: 0 MB')
        legend.append(self.leg_appimage)
        legend.append(self.leg_deb)
        legend.append(self.leg_ext)
        storage_panel.append(legend)
        box.append(storage_panel)

        # Maintenance Quick Actions
        maint_grp = Adw.PreferencesGroup(
            title='Desktop Maintenance',
            description='Keep your GNOME application menu and icon caches synchronized.',
        )
        cache_row = Adw.ActionRow(
            title='Rebuild Desktop and Icon Caches',
            subtitle='Runs update-desktop-database and gtk-update-icon-cache for ~/.local/share',
        )
        cache_row.set_use_markup(False)
        cache_btn = _button_with_icon('Rebuild Now', 'view-refresh-symbolic')
        cache_btn.set_valign(Gtk.Align.CENTER)
        cache_btn.connect('clicked', lambda *_: self._on_rebuild_caches())
        cache_row.add_suffix(cache_btn)
        maint_grp.add(cache_row)

        self.broken_row = Adw.ActionRow(
            title='Broken Shortcut Scanner',
            subtitle='All application shortcuts point to valid executables',
        )
        self.clean_broken_btn = _button_with_icon('Clean Broken', 'edit-clear-all-symbolic')
        self.clean_broken_btn.set_valign(Gtk.Align.CENTER)
        self.clean_broken_btn.set_sensitive(False)
        self.clean_broken_btn.connect('clicked', self._on_clean_broken_shortcuts)
        self.broken_row.add_suffix(self.clean_broken_btn)
        maint_grp.add(self.broken_row)
        box.append(maint_grp)

        # Live Fedora Runtime Diagnostics
        self.diag_group = Adw.PreferencesGroup(
            title='Fedora Runtime Capabilities',
            description='System tools used by AppForge for package extraction and RPM conversion.',
        )
        self._diag_rows: list[Gtk.Widget] = []
        box.append(self.diag_group)
        return scroll

    @staticmethod
    def _make_legend_item(dot_cls: str, text: str) -> Gtk.Label:
        box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        dot.add_css_class(dot_cls)
        box.append(dot)
        lbl = Gtk.Label(label=text, xalign=0)
        lbl.add_css_class('caption')
        lbl.add_css_class('dim-label')
        box.append(lbl)
        box.label_widget = lbl
        return box

    def _refresh_health_page(self):
        for r in self._diag_rows:
            self.diag_group.remove(r)
        self._diag_rows.clear()

        for item in get_system_diagnostics():
            row = Adw.ActionRow()
            row.set_use_markup(False)
            row.set_title(item['title'])
            row.set_subtitle(item['status'])
            row.add_suffix(_make_badge('Ready' if item['ok'] else 'Optional',
                                       'badge-ok' if item['ok'] else 'badge-neutral'))
            if item['action'] == 'install-fuse':
                btn = Gtk.Button(label='Install', valign=Gtk.Align.CENTER)
                btn.add_css_class('suggested-action')
                btn.connect('clicked', self._on_install_fuse)
                row.add_suffix(btn)
            self.diag_group.add(row)
            self._diag_rows.append(row)

    def _on_clean_broken_shortcuts(self, _btn):
        broken = [a for a in self.apps if not is_app_healthy(a)]
        if not broken or self.busy:
            return
        def clean():
            for app in broken:
                uninstall_app(app)
            return len(broken)
        self._start_operation(
            clean,
            f'Cleaning {len(broken)} broken shortcut(s)…',
            lambda count: f'Removed {count} broken shortcut(s)',
        )

    # --------------------------------------------------------------- helpers

    def _on_view_mode_toggled(self, btn):
        self.view_mode = 'grid' if btn.get_active() else 'list'
        self.settings['view_mode'] = self.view_mode
        _save_settings(self.settings)
        self._render_installed_list()

    @staticmethod
    def _format_size(size: int) -> str:
        if size >= 1024 ** 3:
            return f'{size / 1024 ** 3:.2f} GB'
        if size >= 1024 * 1024:
            return f'{size / (1024 * 1024):.1f} MB'
        if size > 0:
            return f'{max(1, size // 1024)} KB'
        return '0 MB'

    @staticmethod
    def _suffix_visuals(suffix: str) -> tuple[str, str, str]:
        if suffix == '.appimage':
            return 'AppImage', 'badge-appimage', 'application-x-executable-symbolic'
        if suffix == '.rpm':
            return 'RPM', 'badge-rpm', 'system-software-install-symbolic'
        return 'DEB', 'badge-deb', 'package-x-generic-symbolic'

    @staticmethod
    def _apply_app_icon(image: Gtk.Image, app: InstalledApp):
        icon = app.icon_path or ''
        if icon.startswith('/'):
            if Path(icon).is_file():
                image.set_from_file(icon)
            else:
                image.set_from_icon_name('application-x-executable-symbolic')
        else:
            image.set_from_icon_name(icon or 'application-x-executable-symbolic')

    def _set_status_style(self, state: str, message: str):
        for cls in ('status-success', 'status-error', 'status-busy'):
            self.status_card.remove_css_class(cls)
        for cls in ('status-icon-success', 'status-icon-error', 'status-icon-idle'):
            self.status_icon.remove_css_class(cls)
        self.status_label.remove_css_class('error')

        if state == 'busy':
            self.status_card.add_css_class('status-busy')
            self.status_icon.set_visible(False)
            self.quick_launch_btn.set_visible(False)
        elif state == 'success':
            self.status_card.add_css_class('status-success')
            self.status_icon.set_from_icon_name('emblem-ok-symbolic')
            self.status_icon.add_css_class('status-icon-success')
            self.status_icon.set_visible(True)
            self.quick_launch_btn.set_visible(self.last_installed_app is not None)
        elif state == 'error':
            self.status_card.add_css_class('status-error')
            self.status_icon.set_from_icon_name('dialog-error-symbolic')
            self.status_icon.add_css_class('status-icon-error')
            self.status_icon.set_visible(True)
            self.status_label.add_css_class('error')
            self.quick_launch_btn.set_visible(False)
        else:
            self.status_icon.set_from_icon_name('emblem-default-symbolic')
            self.status_icon.add_css_class('status-icon-idle')
            self.status_icon.set_visible(True)
            self.quick_launch_btn.set_visible(False)

        if message:
            self.status_label.set_label(message)

    # ------------------------------------------------------- library rendering

    def _refresh_installed_list(self):
        if self.busy or self._refreshing:
            return
        self._refresh_serial += 1
        serial = self._refresh_serial
        self._refreshing = True
        self.refresh_btn.set_sensitive(False)

        def worker():
            try:
                apps = list_installed_apps()
                sizes = {a.id: _app_footprint(a) for a in apps}
                error = None
            except Exception as exc:
                apps, sizes, error = [], {}, str(exc)

            def finish():
                if serial != self._refresh_serial:
                    return False
                self._refreshing = False
                self.refresh_btn.set_sensitive(not self.busy)
                if error:
                    self._report_error('Could not read application library', error)
                else:
                    self.apps = apps
                    self._size_cache = sizes
                    self._update_library_metrics()
                    self._render_installed_list()
                    if self.inspected_app:
                        match = next((a for a in apps if a.id == self.inspected_app.id), None)
                        if match:
                            self._inspect_app(match)
                        else:
                            self._close_inspector()
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker, daemon=True).start()

    def _update_library_metrics(self):
        total = len(self.apps)
        badge = self.nav_badges.get('library')
        if badge is not None:
            badge.set_label(str(total))
            badge.set_visible(total > 0)

        ai_bytes = sum(self._size_cache.get(a.id, 0) for a in self.apps if a.kind == 'appimage' and a.managed)
        deb_bytes = sum(self._size_cache.get(a.id, 0) for a in self.apps if a.kind == 'deb-local')
        ext_bytes = sum(self._size_cache.get(a.id, 0) for a in self.apps if not a.managed)
        tot_bytes = ai_bytes + deb_bytes + ext_bytes

        fmt_total = self._format_size(tot_bytes)
        self.sidebar_size_lbl.set_label(fmt_total)
        self.sidebar_storage_bar.set_values(ai_bytes, deb_bytes, ext_bytes)

        self.health_total_size_lbl.set_label(fmt_total)
        self.health_summary_lbl.set_label(f'{total} integrated application{"s" if total != 1 else ""}')
        self.health_storage_bar.set_values(ai_bytes, deb_bytes, ext_bytes)
        self.leg_appimage.label_widget.set_label(f'AppImages: {self._format_size(ai_bytes)}')
        self.leg_deb.label_widget.set_label(f'Debian Local: {self._format_size(deb_bytes)}')
        self.leg_ext.label_widget.set_label(f'External: {self._format_size(ext_bytes)}')

        broken = [a for a in self.apps if not is_app_healthy(a)]
        if broken:
            self.broken_row.set_subtitle(f'{len(broken)} shortcut(s) point to missing executables')
            self.clean_broken_btn.set_sensitive(not self.busy)
        else:
            self.broken_row.set_subtitle('All application shortcuts point to valid executables')
            self.clean_broken_btn.set_sensitive(False)

    def _build_app_card(self, app: InstalledApp) -> Gtk.Widget:
        healthy = is_app_healthy(app)
        size_bytes = self._size_cache.get(app.id, 0)
        pinned = app.id in self.pinned_ids

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True)
        card.app_id = app.id
        card.add_css_class('app-card')
        if self.inspected_app and self.inspected_app.id == app.id:
            card.add_css_class('app-card-selected')

        # Click anywhere on card body to open in right-hand Inspector
        click = Gtk.GestureClick.new()
        click.connect('released', lambda _g, n_press, _x, _y, a=app: (
            self._on_launch(a) if n_press == 2 else self._inspect_app(a)
        ))
        card.add_controller(click)

        top = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        plate = Gtk.Box(valign=Gtk.Align.CENTER)
        plate.add_css_class('app-icon-plate')
        icon = Gtk.Image(pixel_size=42)
        self._apply_app_icon(icon, app)
        plate.append(icon)
        top.append(plate)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        title_line = Gtk.Box(spacing=6)
        if pinned:
            star = Gtk.Image(icon_name='starred-symbolic', pixel_size=14)
            star.add_css_class('pin-active')
            title_line.append(star)
        t_lbl = Gtk.Label(label=app.name, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        t_lbl.add_css_class('app-title')
        title_line.append(t_lbl)
        mid.append(title_line)

        pills = Gtk.Box(spacing=6)
        if not healthy:
            pills.append(_make_badge('Missing', 'badge-missing'))
        pills.append(_make_badge(
            'AppImage' if app.kind == 'appimage' else 'Debian',
            'badge-appimage' if app.kind == 'appimage' else 'badge-deb',
        ))
        if size_bytes:
            pills.append(_make_badge(self._format_size(size_bytes), 'badge-neutral'))
        mid.append(pills)
        top.append(mid)

        # Direct 1-click Launch button on card
        play_btn = Gtk.Button(
            icon_name='media-playback-start-symbolic',
            tooltip_text=f'Launch {app.name}',
            valign=Gtk.Align.CENTER,
            sensitive=healthy,
        )
        play_btn.add_css_class('suggested-action')
        play_btn.add_css_class('circular')
        play_btn.add_css_class('tactile')
        play_btn.connect('clicked', lambda _b, a=app: self._on_launch(a))
        top.append(play_btn)
        card.append(top)

        foot = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        path_lbl = Gtk.Label(label=_pretty_path(app.exec_path), xalign=0, hexpand=True,
                             ellipsize=Pango.EllipsizeMode.MIDDLE)
        path_lbl.add_css_class('app-path')
        foot.append(path_lbl)

        insp_btn = Gtk.Button(icon_name='sidebar-show-right-symbolic', tooltip_text='Inspect & edit')
        insp_btn.add_css_class('flat')
        insp_btn.connect('clicked', lambda _b, a=app: self._inspect_app(a))
        foot.append(insp_btn)
        card.append(foot)
        return card

    def _render_installed_list(self):
        while child := self.installed_box.get_first_child():
            self.installed_box.remove(child)
        self._rendered_cards: list[Gtk.Widget] = []

        query = self.search_entry.get_text().strip().casefold()
        filter_idx = self.kind_filter.get_selected()
        matches = []
        for app in self.apps:
            if filter_idx == 1 and app.kind != 'appimage':
                continue
            if filter_idx == 2 and app.kind != 'deb-local':
                continue
            if filter_idx == 3 and app.id not in self.pinned_ids:
                continue
            if query and query not in f'{app.name} {app.kind} {app.exec_path}'.casefold():
                continue
            matches.append(app)

        if not matches:
            if not self.apps:
                page = Adw.StatusPage(
                    icon_name='view-app-grid-symbolic',
                    title='No applications in your library yet',
                    description='Stage an .AppImage or .deb package to add it to your Fedora menu.',
                )
                btn = _button_with_icon('Stage a Package', 'list-add-symbolic')
                btn.add_css_class('suggested-action')
                btn.add_css_class('pill')
                btn.set_halign(Gtk.Align.CENTER)
                btn.connect('clicked', lambda *_: self._switch_workspace('install'))
                page.set_child(btn)
            else:
                page = Adw.StatusPage(
                    icon_name='system-search-symbolic',
                    title='No matching applications',
                    description='Adjust your search text or format filter.',
                )
                btn = Gtk.Button(label='Reset Filters', halign=Gtk.Align.CENTER)
                btn.add_css_class('pill')
                btn.connect('clicked', lambda *_: self._clear_filters())
                page.set_child(btn)
            self.installed_box.append(page)
            self.installed_box.set_sensitive(not self.busy)
            return

        sort_mode = self.sort_filter.get_selected()
        def sort_key(item: InstalledApp):
            pin_rank = 0 if item.id in self.pinned_ids else 1
            if sort_mode == 1:
                return (pin_rank, item.kind, item.name.casefold())
            if sort_mode == 2:
                return (pin_rank, -self._size_cache.get(item.id, 0), item.name.casefold())
            return (pin_rank, item.name.casefold())

        matches.sort(key=sort_key)

        if self.view_mode == 'grid':
            flow = Gtk.FlowBox(
                selection_mode=Gtk.SelectionMode.NONE,
                homogeneous=True,
                min_children_per_line=1,
                max_children_per_line=2,
                row_spacing=12,
                column_spacing=12,
            )
            for app in matches:
                card = self._build_app_card(app)
                flow.append(card)
                self._rendered_cards.append(card)
            self.installed_box.append(flow)
        else:
            group = Adw.PreferencesGroup()
            for app in matches:
                healthy = is_app_healthy(app)
                size_bytes = self._size_cache.get(app.id, 0)
                row = Adw.ActionRow()
                row.set_use_markup(False)
                row.set_title(app.name)
                row.set_subtitle(_pretty_path(app.exec_path))
                row.set_subtitle_lines(1)
                row.set_activatable(True)
                row.connect('activated', lambda _r, a=app: self._inspect_app(a))

                icon = Gtk.Image(pixel_size=34)
                self._apply_app_icon(icon, app)
                row.add_prefix(icon)

                if app.id in self.pinned_ids:
                    star = Gtk.Image(icon_name='starred-symbolic')
                    star.add_css_class('pin-active')
                    row.add_suffix(star)

                row.add_suffix(_make_badge(
                    'AppImage' if app.kind == 'appimage' else 'Debian',
                    'badge-appimage' if app.kind == 'appimage' else 'badge-deb',
                ))
                if size_bytes:
                    row.add_suffix(_make_badge(self._format_size(size_bytes), 'badge-neutral'))

                launch_btn = Gtk.Button(
                    icon_name='media-playback-start-symbolic',
                    tooltip_text=f'Launch {app.name}',
                    valign=Gtk.Align.CENTER,
                    sensitive=healthy,
                )
                launch_btn.add_css_class('flat')
                launch_btn.connect('clicked', lambda _b, a=app: self._on_launch(a))
                row.add_suffix(launch_btn)
                group.add(row)
            self.installed_box.append(group)
        self.installed_box.set_sensitive(not self.busy)

    def _clear_filters(self):
        self.search_entry.set_text('')
        self.kind_filter.set_selected(0)
        self.sort_filter.set_selected(0)

    # --------------------------------------------------------- launch & remove

    def _on_quick_launch(self):
        if self.last_installed_app is not None:
            self._on_launch(self.last_installed_app)

    def _on_launch(self, app: InstalledApp):
        if self.busy:
            return
        try:
            info = None
            if app.desktop_file and Path(app.desktop_file).is_file():
                try:
                    info = DesktopAppInfo.new_from_filename(app.desktop_file)
                except (TypeError, GLib.Error):
                    pass
            if info:
                info.launch([], None)
            else:
                if getattr(app, 'terminal', False):
                    raise RuntimeError('This terminal application requires its desktop launcher.')
                subprocess.Popen(
                    getattr(app, 'launch_argv', None) or [app.exec_path],
                    cwd=getattr(app, 'working_dir', '') or None,
                    start_new_session=True,
                )
            self._toast(f'Launched {app.name}')
        except Exception as exc:
            self._report_error(f'Could not launch {app.name}', str(exc))

    def _on_show_folder(self, app: InstalledApp):
        try:
            folder = Path(app.exec_path).parent
            if not folder.is_dir():
                raise FileNotFoundError(f'Folder not found: {folder}')
            Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)
        except Exception as exc:
            self._report_error('Could not open folder', str(exc))

    def _on_uninstall(self, app: InstalledApp):
        if self.busy:
            return
        removes_package = app.managed and (app.kind != 'appimage' or getattr(app, 'owns_executable', True))
        dialog = Adw.AlertDialog.new(
            f'Uninstall {app.name}?' if removes_package else f'Remove {app.name} shortcut?',
            'Removes the application binary and its menu entry. Your personal config in ~/.config is untouched.'
            if removes_package else 'Removes only the desktop menu shortcut and keeps the application file.',
        )
        dialog.add_response('cancel', 'Cancel')
        dialog.add_response('remove', 'Uninstall' if removes_package else 'Remove Shortcut')
        dialog.set_response_appearance('remove', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response('cancel')
        dialog.set_close_response('cancel')

        def response(_dialog, choice):
            if choice == 'remove' and not self.busy:
                if self.inspected_app and self.inspected_app.id == app.id:
                    self._close_inspector()
                self._start_operation(
                    lambda: uninstall_app(app),
                    f'Removing {app.name}…',
                    lambda _res: f'Uninstalled {app.name}' if removes_package else f'Removed {app.name} shortcut',
                )
        dialog.connect('response', response)
        dialog.present(self)

    def _on_close_request(self, _window):
        if self.busy:
            self._toast('Wait for the active operation to complete before closing.')
            return True
        return False

    def _on_install_fuse(self, *_args):
        def install():
            if not shutil.which('pkexec') or not shutil.which('dnf'):
                raise RuntimeError('Installing fuse-libs requires pkexec and dnf.')
            result = subprocess.run(
                ['pkexec', 'dnf', 'install', '-y', 'fuse-libs'],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            if result.returncode:
                raise RuntimeError(result.stdout.strip() or 'Installation cancelled or failed.')
            self._append_log(result.stdout.strip())
        self._start_operation(install, 'Installing FUSE 2 runtime…', lambda _: 'Installed fuse-libs')

    # ----------------------------------------------------------- file staging

    def _on_drop(self, _target, value, _x, _y):
        self._on_drag_leave()
        if self.busy:
            self._toast('Wait for the active operation to finish.')
            return False
        paths = [Path(f.get_path()) for f in value.get_files() if f.get_path()]
        if not paths:
            self._toast('Drop local .AppImage, .deb, or .rpm files.')
            return False
        return self._set_selected_files(paths)

    def _on_pick_file(self, _button=None):
        if self.busy:
            return
        dialog = Gtk.FileDialog(title='Choose package(s)')
        file_filter = Gtk.FileFilter()
        file_filter.set_name('Linux packages (.AppImage, .deb, .rpm)')
        for pattern in ('*.[Aa][Pp][Pp][Ii][Mm][Aa][Gg][Ee]', '*.[Dd][Ee][Bb]', '*.[Rr][Pp][Mm]'):
            file_filter.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(file_filter)
        dialog.set_filters(filters)
        dialog.open_multiple(self, None, self._on_files_chosen)

    def _on_files_chosen(self, dialog, result):
        try:
            model = dialog.open_multiple_finish(result)
            paths = []
            for idx in range(model.get_n_items()):
                item = model.get_item(idx)
                if item and item.get_path():
                    paths.append(Path(item.get_path()))
            if paths:
                self._set_selected_files(paths)
        except GLib.Error as exc:
            if not exc.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                self._report_error('Could not select package', str(exc))

    def _set_selected_files(self, paths: list[Path]) -> bool:
        if self.busy:
            self._toast('Wait for the current operation before staging another package.')
            return False
        resolved: list[Path] = []
        try:
            for raw in paths:
                p = Path(raw).expanduser().resolve(strict=True)
                if not p.is_file() or p.suffix.lower() not in SUPPORTED_SUFFIXES:
                    raise ValueError(f'Unsupported format: {p.name}. Choose .AppImage, .deb, or .rpm.')
                if not p.stat().st_size:
                    raise ValueError(f'Empty package file: {p.name}')
                if p not in resolved:
                    resolved.append(p)
        except (OSError, ValueError) as exc:
            self._report_error('Could not stage package', str(exc))
            return False

        self.selected_files = resolved
        self.last_rpm = None
        self.last_installed_app = None
        self.rpm_banner.set_revealed(False)

        total_size = sum(p.stat().st_size for p in resolved)
        has_appimage = any(p.suffix.lower() == '.appimage' for p in resolved)
        has_deb = any(p.suffix.lower() == '.deb' for p in resolved)
        all_rpm = all(p.suffix.lower() == '.rpm' for p in resolved)

        for cls in ('badge-appimage', 'badge-deb', 'badge-rpm'):
            self.file_kind_badge.remove_css_class(cls)

        if len(resolved) == 1:
            p = resolved[0]
            badge_text, badge_cls, icon_name = self._suffix_visuals(p.suffix.lower())
            self.file_icon.set_from_icon_name(icon_name)
            self.file_kind_badge.set_label(badge_text)
            self.file_kind_badge.add_css_class(badge_cls)
            self.file_title_lbl.set_label(p.name)
            self.file_sub_lbl.set_label(f'{self._format_size(total_size)}  ·  {_pretty_path(p.parent)}')
            self._inspect_single_package(p)
        else:
            self.file_icon.set_from_icon_name('package-x-generic-symbolic')
            self.file_kind_badge.set_label(f'{len(resolved)} queued')
            self.file_kind_badge.add_css_class('badge-appimage')
            self.file_title_lbl.set_label(f'{len(resolved)} packages staged')
            names = ', '.join(p.name for p in resolved[:3])
            if len(resolved) > 3:
                names += f' +{len(resolved) - 3} more'
            self.file_sub_lbl.set_label(f'{self._format_size(total_size)} total  ·  {names}')
            self.inspect_lbl.set_visible(False)

        self.move_row.set_visible(has_appimage)
        self.deb_mode_row.set_visible(has_deb)
        self.sandbox_row.set_visible(not all_rpm)
        self.extra_flags_row.set_visible(not all_rpm)
        self.options_group.set_visible(not all_rpm)

        self._switch_workspace('install')
        self.install_stack.set_visible_child_name('selected')
        self._set_pipeline_stage(0)
        self._set_status_style(
            'idle',
            'Verified and ready to install' if len(resolved) == 1 else f'{len(resolved)} packages ready',
        )
        self._on_deb_mode_changed()
        return True

    def _inspect_single_package(self, path: Path):
        self._inspect_serial += 1
        serial = self._inspect_serial
        self.inspect_lbl.set_label('Reading package header…')
        self.inspect_lbl.set_visible(True)

        def worker():
            try:
                info = inspect_package(path)
            except Exception:
                info = None

            def finish():
                if serial != self._inspect_serial or not info:
                    return False
                parts = [info['name']]
                if info.get('version'):
                    parts.append(f"v{info['version']}")
                if info.get('arch'):
                    parts.append(info['arch'])
                line = '  ·  '.join(parts)
                if info.get('summary'):
                    line += f"  —  {info['summary']}"
                self.inspect_lbl.set_label(line)
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker, daemon=True).start()

    def _clear_selection(self):
        if self.busy or not self.selected_files:
            return
        self.selected_files = []
        self.last_rpm = None
        self.last_installed_app = None
        self.rpm_banner.set_revealed(False)
        self.inspect_lbl.set_visible(False)
        self.extra_flags_row.set_text('')
        self.install_stack.set_visible_child_name('empty')
        self._set_status_style('idle', 'Ready to install')
        self.sandbox_row.set_visible(True)
        self.extra_flags_row.set_visible(True)
        self.options_group.set_visible(True)
        self.deb_mode_row.set_selected(0)
        self._refresh_downloads_inbox()
        self._on_deb_mode_changed()

    # ------------------------------------------------------------- feedback

    def _toast(self, message: str):
        self.toast_overlay.add_toast(Adw.Toast(title=message))

    def _report_error(self, heading: str, detail: str):
        self._append_log(f'{heading}: {detail}')
        if self.workspace_stack.get_visible_child_name() == 'install' or self.selected_files:
            self._set_status_style('error', f'{heading} (see Activity Log)')
            self._set_pipeline_stage(1, failed=True)
            self.log_expander.set_expanded(True)
            self._switch_workspace('install')
            self.install_stack.set_visible_child_name('selected')
        self._toast(heading)

    def _append_log(self, message: str):
        if not message:
            return
        msg_str = str(message)
        def append():
            if self.busy:
                low = msg_str.lower()
                if 'extracting' in low or 'converting' in low:
                    self._set_pipeline_stage(1)
                elif 'installed' in low or 'created rpm' in low or 'dependency' in low:
                    self._set_pipeline_stage(2)
            buffer = self.log_view.get_buffer()
            buffer.insert(buffer.get_end_iter(), msg_str + '\n')
            if buffer.get_line_count() > 2000:
                buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_line(buffer.get_line_count() - 2000)[1])
            self.log_view.scroll_to_iter(buffer.get_end_iter(), 0.0, False, 0.0, 1.0)
            return False
        GLib.idle_add(append)

    def _update_log_placeholder(self):
        self.log_placeholder.set_visible(self.log_view.get_buffer().get_char_count() == 0)

    def _copy_log(self, _button):
        buffer = self.log_view.get_buffer()
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True)
        self.get_clipboard().set(text)
        self._toast('Copied activity log')

    # -------------------------------------------------------------- execution

    def _on_deb_mode_changed(self):
        convert = self.deb_mode_row.get_selected() == 1
        self.deb_mode_row.set_subtitle(
            'Builds a Fedora .rpm in ~/Downloads, ready to install with dnf'
            if convert else 'Extracts into ~/.local/share/appforge-apps without administrator rights'
        )
        if len(self.selected_files) == 1 and self.selected_files[0].suffix.lower() == '.deb':
            self.sandbox_row.set_visible(not convert)
            self.extra_flags_row.set_visible(not convert)
        self._update_controls()

    def _update_controls(self):
        selected = bool(self.selected_files) and all(p.is_file() for p in self.selected_files)
        self.run_btn.set_sensitive(selected and not self.busy)
        for control in (
            self.pick_btn, self.move_row, self.sandbox_row, self.extra_flags_row,
            self.deb_mode_row, self.fuse_banner, self.installed_box, self.rpm_banner,
        ):
            control.set_sensitive(not self.busy)
        self.refresh_btn.set_sensitive(not self.busy and not self._refreshing)

        btn_child = self.run_btn.get_child()
        if isinstance(btn_child, Adw.ButtonContent):
            if len(self.selected_files) > 1:
                btn_child.set_label(f'Install {len(self.selected_files)} Packages')
                btn_child.set_icon_name('system-software-install-symbolic')
            elif selected and self.selected_files[0].suffix.lower() == '.deb' and self.deb_mode_row.get_selected() == 1:
                btn_child.set_label('Build Fedora RPM')
                btn_child.set_icon_name('package-x-generic-symbolic')
            elif selected and self.selected_files[0].suffix.lower() == '.rpm':
                btn_child.set_label('Install with dnf')
                btn_child.set_icon_name('system-software-install-symbolic')
            else:
                btn_child.set_label('Install Package')
                btn_child.set_icon_name('system-software-install-symbolic')

    def _set_busy(self, busy: bool, status: str = ''):
        self.busy = busy
        self.spinner.set_visible(busy)
        self.spinner.set_spinning(busy)
        self.progress.set_visible(busy)
        if busy:
            self._set_status_style('busy', status)
            self._set_pipeline_stage(1)
        elif status:
            self.status_label.set_label(status)
        if self._pulse_source:
            GLib.source_remove(self._pulse_source)
            self._pulse_source = None
        if busy:
            self._pulse_source = GLib.timeout_add(100, self._pulse_progress)
        self._update_controls()

    def _pulse_progress(self):
        if not self.busy:
            return False
        self.progress.pulse()
        return True

    def _start_operation(self, operation, status: str, success):
        if self.busy:
            return
        self.last_installed_app = None
        self._set_busy(True, status)
        self._append_log(status)

        def worker():
            try:
                result, error = operation(), None
            except Exception as exc:
                result, error = None, str(exc)

            def finish():
                if error is not None:
                    self._append_log('ERROR: ' + error)
                    self._on_done(False, 'Operation failed — check Activity Log')
                else:
                    try:
                        self._on_done(True, success(result))
                    except Exception as exc:
                        self._append_log('ERROR: ' + str(exc))
                        self._on_done(False, 'Operation failed — check Activity Log')
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker, daemon=True).start()

    def _on_run(self, _button=None):
        if not self.selected_files or self.busy:
            return
        queue = list(self.selected_files)
        for path in queue:
            if not path.is_file():
                self._report_error('Package file no longer exists', str(path))
                self._update_controls()
                return
        move = self.move_row.get_active()
        no_sandbox = self.sandbox_row.get_active()
        deb_mode = self.deb_mode_row.get_selected()
        raw_flags = self.extra_flags_row.get_text().strip()
        try:
            extra_args = shlex.split(raw_flags) if raw_flags else []
        except ValueError as exc:
            self._report_error('Invalid custom launch flags', str(exc))
            return

        self.last_rpm = None
        self.last_installed_app = None
        self.rpm_banner.set_revealed(False)
        self.log_view.get_buffer().set_text('')

        def install_all():
            results = []
            total = len(queue)
            for idx, path in enumerate(queue, start=1):
                if total > 1:
                    GLib.idle_add(self.status_label.set_label, f'Installing {idx} of {total}: {path.name}…')
                    self._append_log(f'--- [{idx}/{total}] {path.name} ---')
                suf = path.suffix.lower()
                if suf == '.rpm':
                    install_rpm_with_pkexec(path, log_cb=self._append_log)
                    results.append(('rpm-installed', path))
                elif suf == '.deb':
                    if deb_mode == 1:
                        results.append(('rpm', convert_deb_to_rpm(path, log_cb=self._append_log)))
                    else:
                        results.append(('app', install_deb_local(
                            path, no_sandbox=no_sandbox, extra_args=extra_args, log_cb=self._append_log,
                        )))
                else:
                    results.append(('app', install_appimage(
                        path, move_to_apps=move, no_sandbox=no_sandbox,
                        extra_args=extra_args, log_cb=self._append_log,
                    )))
            return results

        def success(results):
            if len(results) == 1:
                kind, obj = results[0]
                if kind == 'rpm':
                    self.last_rpm = obj
                    return f'Built {obj.name} in {_pretty_path(obj.parent)}'
                if kind == 'rpm-installed':
                    return f'Installed {obj.name} via dnf'
                self.last_installed_app = obj
                return f'Installed {obj.name}'
            last_app = next((obj for k, obj in reversed(results) if k == 'app'), None)
            if last_app:
                self.last_installed_app = last_app
            return f'Installed {len(results)} packages'

        label = f'Installing {queue[0].name}…' if len(queue) == 1 else f'Installing {len(queue)} packages…'
        self._start_operation(install_all, label, success)

    def _on_install_last_rpm(self, _button=None):
        if not self.last_rpm or self.busy:
            return
        rpm = self.last_rpm
        def installed(_result):
            self.last_rpm = None
            return f'Installed {rpm.name}'
        self._start_operation(
            lambda: install_rpm_with_pkexec(rpm, log_cb=self._append_log),
            f'Installing {rpm.name} via dnf…',
            installed,
        )

    def _on_done(self, ok: bool, message: str):
        self._set_busy(False, message)
        if self.last_rpm and self.last_rpm.is_file():
            self.rpm_banner.set_title(f'{self.last_rpm.name} is ready to install with dnf.')
            self.rpm_banner.set_revealed(True)
        else:
            self.rpm_banner.set_revealed(False)
        self.fuse_banner.set_revealed(not has_fuse2())
        self._set_status_style('success' if ok else 'error', message)
        self._set_pipeline_stage(4 if ok else 2, failed=not ok)
        if not ok:
            self.log_expander.set_expanded(True)
        self._refresh_downloads_inbox()
        self._refresh_installed_list()
        self._refresh_health_page()
        self._toast(message)
        if ok:
            self._append_log('Completed: ' + message)
        return False

    # ---------------------------------------------------------------- dialogs

    def _show_shortcuts(self):
        dialog = Adw.Dialog(title='Keyboard Shortcuts')
        dialog.set_content_width(430)
        dialog.set_content_height(480)
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        header.set_title_widget(Adw.WindowTitle(title='Keyboard Shortcuts'))
        close = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Close')
        close.add_css_class('flat')
        close.connect('clicked', lambda *_: dialog.close())
        header.pack_end(close)
        toolbar.add_top_bar(header)
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title='Navigation and Actions')
        for title, accel in (
            ('Install workspace', 'Ctrl + 1'),
            ('Downloads Inbox', 'Ctrl + 2'),
            ('App Library', 'Ctrl + 3'),
            ('System and Health', 'Ctrl + 4'),
            ('Choose package(s)', 'Ctrl + O'),
            ('Search App Library', 'Ctrl + F'),
            ('Refresh all views', 'Ctrl + R'),
            ('Close inspector / Clear staged file', 'Esc'),
            ('Keyboard shortcuts', 'Ctrl + ?'),
            ('About AppForge', 'F1'),
            ('Quit', 'Ctrl + Q'),
        ):
            row = Adw.ActionRow(title=title)
            row.set_use_markup(False)
            key = Gtk.Label(label=accel, valign=Gtk.Align.CENTER)
            key.add_css_class('keycap')
            row.add_suffix(key)
            group.add(row)
        page.add(group)
        toolbar.set_content(page)
        dialog.set_child(toolbar)
        dialog.present(self)


class AppForgeApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id='io.github.thehamix.AppForge', flags=Gio.ApplicationFlags.HANDLES_OPEN)
        about = Gio.SimpleAction.new('about', None)
        about.connect('activate', self._show_about)
        self.add_action(about)
        for action, accels in (
            ('app.about', ['F1']),
            ('app.quit', ['<Control>q']),
            ('win.choose-file', ['<Control>o']),
            ('win.refresh', ['<Control>r', 'F5']),
            ('win.search', ['<Control>f']),
            ('win.clear-selection', ['Escape']),
            ('win.shortcuts', ['<Control>question']),
            ('win.nav-install', ['<Control>1']),
            ('win.nav-downloads', ['<Control>2']),
            ('win.nav-library', ['<Control>3']),
            ('win.nav-health', ['<Control>4']),
        ):
            self.set_accels_for_action(action, accels)

    def do_startup(self):
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _show_about(self, *_args):
        common = dict(
            application_name='AppForge',
            application_icon='appforge',
            version=VERSION,
            developer_name=AUTHOR,
            copyright=f'© 2026 {AUTHOR}',
            website=REPO_URL,
            issue_url=f'{REPO_URL}/issues',
            comments='Package integration workbench for AppImage, Debian (.deb), and RPM packages on Fedora.',
            license_type=Gtk.License.MIT_X11,
        )
        if hasattr(Adw, 'AboutDialog'):
            dialog = Adw.AboutDialog(**common)
            dialog.present(self.props.active_window)
        else:
            dialog = Adw.AboutWindow(**common, transient_for=self.props.active_window, modal=True)
            dialog.present()

    def do_activate(self):
        window = self.props.active_window or AppForgeWindow(self)
        window.present()

    def do_open(self, files, _n_files, _hint):
        window = self.props.active_window or AppForgeWindow(self)
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        if paths:
            window._set_selected_files(paths)
        else:
            window._toast('Open local .AppImage, .deb, or .rpm packages.')
        window.present()


def _run_cli(args: list[str]) -> int | None:
    if '--version' in args or '-v' in args:
        print(f'AppForge {VERSION} by {AUTHOR}')
        return 0
    if args and args[0] == 'list':
        apps = list_installed_apps()
        if not apps:
            print('No applications installed or discovered.')
            return 0
        for app in apps:
            status = 'ok' if is_app_healthy(app) else 'missing'
            print(f'{app.name}\t[{app.kind}]\t({status})\t{app.exec_path}')
        return 0
    if len(args) >= 2 and args[0] == 'install':
        for raw in args[1:]:
            path = Path(raw).expanduser().resolve()
            suf = path.suffix.lower()
            if suf == '.appimage':
                install_appimage(path)
            elif suf == '.deb':
                install_deb_local(path)
            elif suf == '.rpm':
                install_rpm_with_pkexec(path)
            else:
                print(f'Unsupported package format: {path}', file=sys.stderr)
                return 1
        return 0
    return None


if __name__ == '__main__':
    cli_rc = _run_cli(sys.argv[1:])
    if cli_rc is not None:
        sys.exit(cli_rc)
    sys.exit(AppForgeApplication().run(sys.argv))
