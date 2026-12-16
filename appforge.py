#!/usr/bin/env python3
"""AppForge — native AppImage, Debian (.deb), and RPM package manager for Fedora.

Created by TheHamiX (https://github.com/TheHamiX/AppForge).
"""

import json
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, Gtk
try:
    gi.require_version('GioUnix', '2.0')
    from gi.repository import GioUnix
    DesktopAppInfo = GioUnix.DesktopAppInfo
except (ValueError, ImportError):
    DesktopAppInfo = Gio.DesktopAppInfo

from appforge_core import (
    APPS_DIR, InstalledApp, convert_deb_to_rpm, has_fuse2, inspect_package,
    install_appimage, install_deb_local, install_rpm_with_pkexec,
    is_app_healthy, list_installed_apps, refresh_desktop_caches,
    uninstall_app, update_app_shortcut,
)

VERSION = '3.0.0'
AUTHOR = 'TheHamiX'
REPO_URL = 'https://github.com/TheHamiX/AppForge'
DOWNLOADS_DIR = Path.home() / 'Downloads'
SETTINGS_PATH = Path.home() / '.config' / 'appforge' / 'settings.json'
SUPPORTED_SUFFIXES = ('.appimage', '.deb', '.rpm')

CSS = """
.hero-dropzone {
  background-color: @card_bg_color;
  border: 2px dashed alpha(@accent_color, 0.42);
  border-radius: 20px;
  padding: 36px 28px;
  transition: border-color 180ms ease, background-color 180ms ease;
}
.hero-dropzone:hover {
  border-color: alpha(@accent_color, 0.85);
  background-color: alpha(@accent_bg_color, 0.05);
}
.hero-icon-badge {
  background-color: alpha(@accent_bg_color, 0.14);
  color: @accent_color;
  border-radius: 20px;
  padding: 16px;
}
.status-card {
  background-color: @card_bg_color;
  border-radius: 14px;
  padding: 14px 16px;
  border: 1px solid alpha(currentColor, 0.08);
  transition: border-color 180ms ease, background-color 180ms ease;
}
.status-card.status-success {
  border-color: alpha(@success_color, 0.45);
  background-color: alpha(@success_color, 0.07);
}
.status-card.status-error {
  border-color: alpha(@error_color, 0.45);
  background-color: alpha(@error_color, 0.07);
}
.status-card.status-busy {
  border-color: alpha(@accent_color, 0.45);
}
.status-icon-success {
  color: @success_color;
}
.status-icon-error {
  color: @error_color;
}
.status-icon-idle {
  color: @accent_color;
}
.log-card {
  background-color: alpha(currentColor, 0.03);
  border-radius: 10px;
  margin: 4px 12px 12px 12px;
  border: 1px solid alpha(currentColor, 0.07);
}
.log-view, .log-view > text {
  background-color: transparent;
  font-size: 0.9em;
}
.drop-tint {
  background-color: alpha(@accent_bg_color, 0.14);
}
.drop-card {
  background-color: @card_bg_color;
  border: 2px solid @accent_color;
  border-radius: 20px;
  padding: 32px 44px;
  box-shadow: 0 12px 32px alpha(black, 0.22);
}
.drop-card image {
  color: @accent_color;
}
.file-icon {
  color: @accent_color;
}
.badge {
  border-radius: 999px;
  padding: 2px 10px;
  font-size: 0.78em;
  font-weight: 700;
}
.badge-appimage {
  background-color: alpha(@accent_bg_color, 0.16);
  color: @accent_color;
}
.badge-deb {
  background-color: alpha(@warning_color, 0.18);
  color: @warning_color;
}
.badge-rpm {
  background-color: alpha(@success_color, 0.16);
  color: @success_color;
}
.badge-discovered {
  background-color: alpha(currentColor, 0.09);
  color: alpha(currentColor, 0.72);
}
.badge-missing {
  background-color: alpha(@error_color, 0.16);
  color: @error_color;
}
.stats-card {
  background-color: @card_bg_color;
  border-radius: 14px;
  padding: 12px 16px;
  border: 1px solid alpha(currentColor, 0.07);
}
.stat-value {
  font-size: 1.35em;
  font-weight: 800;
}
.stat-label {
  font-size: 0.8em;
  opacity: 0.7;
}
.destructive-icon:hover {
  color: @error_color;
  background-color: alpha(@error_color, 0.12);
}
.keycap {
  background-color: alpha(currentColor, 0.08);
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 0.85em;
  font-weight: 600;
}
"""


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


def _button_with_icon(label, icon_name):
    button = Gtk.Button()
    button.set_child(Adw.ButtonContent(icon_name=icon_name, label=label))
    return button


def _make_badge(text, css_class):
    label = Gtk.Label(label=text, valign=Gtk.Align.CENTER)
    label.add_css_class('badge')
    label.add_css_class(css_class)
    return label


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


def _app_binary_size(app: InstalledApp) -> int:
    try:
        p = Path(app.exec_path)
        return p.stat().st_size if p.is_file() else 0
    except OSError:
        return 0


class AppForgeWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, initial_files: list[Path] | None = None):
        super().__init__(application=app, title='AppForge')
        self.set_default_size(920, 820)
        self.set_size_request(520, 460)
        self.set_icon_name('appforge')
        self.settings = _load_settings()
        self.selected_files: list[Path] = []
        self.last_rpm: Path | None = None
        self.last_installed_app: InstalledApp | None = None
        self.busy = False
        self.apps: list[InstalledApp] = []
        self.app_rows = []
        self._refreshing = False
        self._refresh_serial = 0
        self._inspect_serial = 0
        self._pulse_source = None
        self.connect('close-request', self._on_close_request)
        self._install_actions()
        self._build_ui()
        saved_theme = self.settings.get('theme', 'system')
        _apply_theme_scheme(saved_theme)
        self._refresh_recent_downloads()
        self._refresh_installed_list()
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
            ('clear-selection', self._clear_selection),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', lambda _action, _param, cb=callback: cb())
            self.add_action(action)

        saved_theme = self.settings.get('theme', 'system')
        if saved_theme not in ('system', 'light', 'dark'):
            saved_theme = 'system'
        theme_action = Gio.SimpleAction.new_stateful(
            'theme', GLib.VariantType.new('s'), GLib.Variant.new_string(saved_theme)
        )
        theme_action.connect('change-state', self._on_theme_changed)
        self.add_action(theme_action)

    def _on_theme_changed(self, action, value):
        choice = value.get_string()
        action.set_state(value)
        self.settings['theme'] = choice
        _save_settings(self.settings)
        _apply_theme_scheme(choice)

    def _on_refresh_action(self):
        self._refresh_recent_downloads()
        self.stack.set_visible_child_name('installed')
        self._refresh_installed_list()

    def _on_search_action(self):
        self.stack.set_visible_child_name('installed')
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
            'Rebuilding desktop & icon caches…',
            lambda _: 'Desktop and icon caches refreshed',
        )

    # -------------------------------------------------------------------- ui

    def _build_ui(self):
        self.toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.stack = Adw.ViewStack(vexpand=True)
        self.switcher = Adw.ViewSwitcher()
        self.switcher.set_stack(self.stack)
        self.switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        self.title_stack = Gtk.Stack()
        self.title_stack.add_named(self.switcher, 'switcher')
        self.title_stack.add_named(Adw.WindowTitle(title='AppForge'), 'title')
        header.set_title_widget(self.title_stack)
        header.pack_end(self._build_menu())
        self.toolbar.add_top_bar(header)

        self.switcher_bar = Adw.ViewSwitcherBar(stack=self.stack)
        self.switcher_bar.set_reveal(False)
        self.toolbar.add_bottom_bar(self.switcher_bar)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.fuse_banner = Adw.Banner(
            title='FUSE 2 is missing. Some AppImages need fuse-libs to launch.',
            button_label='Install fuse-libs',
        )
        self.fuse_banner.set_revealed(not has_fuse2())
        self.fuse_banner.connect('button-clicked', self._on_install_fuse)
        content.append(self.fuse_banner)
        self.toast_overlay = Adw.ToastOverlay(vexpand=True)
        self.toast_overlay.set_child(self.stack)
        content.append(self.toast_overlay)
        self.toolbar.set_content(content)

        overlay = Gtk.Overlay()
        overlay.set_child(self.toolbar)
        overlay.add_overlay(self._build_drop_overlay())
        self.set_content(overlay)

        self.install_page_meta = self.stack.add_titled_with_icon(
            self._build_install_page(), 'install', 'Install', 'list-add-symbolic'
        )
        self.installed_page_meta = self.stack.add_titled_with_icon(
            self._build_installed_page(), 'installed', 'Applications', 'view-grid-symbolic'
        )

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect('drop', self._on_drop)
        self.add_controller(drop)
        motion = Gtk.DropControllerMotion()
        motion.connect('enter', lambda *_: self.drop_overlay.set_visible(not self.busy))
        motion.connect('leave', lambda *_: self.drop_overlay.set_visible(False))
        self.add_controller(motion)
        self._add_breakpoint()

    def _add_breakpoint(self):
        if not hasattr(Adw, 'Breakpoint'):
            return
        try:
            bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 700sp'))
            bp.add_setter(self.switcher, 'policy', Adw.ViewSwitcherPolicy.NARROW)
            bp.add_setter(self.title_stack, 'visible-child-name', 'title')
            bp.add_setter(self.switcher_bar, 'reveal', True)
            self.add_breakpoint(bp)
        except (AttributeError, TypeError, GLib.Error):
            pass

    def _build_menu(self):
        menu = Gio.Menu()

        session = Gio.Menu()
        session.append('Browse Package…', 'win.choose-file')
        session.append('Refresh Applications', 'win.refresh')
        session.append('Open Applications Folder', 'win.open-applications-folder')
        session.append('Rebuild Menu & Icon Cache', 'win.rebuild-caches')
        menu.append_section(None, session)

        appearance = Gio.Menu()
        appearance.append('Follow System', 'win.theme::system')
        appearance.append('Light', 'win.theme::light')
        appearance.append('Dark', 'win.theme::dark')
        appearance_section = Gio.Menu()
        appearance_section.append_submenu('Appearance', appearance)
        menu.append_section(None, appearance_section)

        help_section = Gio.Menu()
        help_section.append('Keyboard Shortcuts', 'win.shortcuts')
        help_section.append('About AppForge', 'app.about')
        menu.append_section(None, help_section)
        return Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu, tooltip_text='Main menu')

    def _build_drop_overlay(self):
        tint = Gtk.Box(hexpand=True, vexpand=True)
        tint.add_css_class('drop-tint')
        card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10,
            halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
        )
        card.add_css_class('drop-card')
        icon = Gtk.Image(icon_name='document-open-symbolic', pixel_size=56)
        title = Gtk.Label(label='Drop packages to install')
        title.add_css_class('title-2')
        hint = Gtk.Label(label='Drop one or more .AppImage, .deb, or .rpm files.')
        hint.add_css_class('dim-label')
        card.append(icon)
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

    def _build_install_page(self):
        self.install_stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.install_stack.add_named(self._build_install_empty(), 'empty')
        self.install_stack.add_named(self._build_install_selected(), 'selected')
        self.install_stack.set_visible_child_name('empty')
        return self.install_stack

    def _build_install_empty(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22, valign=Gtk.Align.CENTER)
        clamp = Adw.Clamp(
            maximum_size=660, margin_top=28, margin_bottom=28,
            margin_start=24, margin_end=24, tightening_threshold=500,
        )
        clamp.set_child(outer)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, halign=Gtk.Align.FILL)
        hero.add_css_class('hero-dropzone')

        icon_box = Gtk.Box(halign=Gtk.Align.CENTER)
        icon_box.add_css_class('hero-icon-badge')
        icon_box.append(Gtk.Image(icon_name='system-software-install-symbolic', pixel_size=44))
        hero.append(icon_box)

        title = Gtk.Label(label='Install Linux Packages')
        title.add_css_class('title-1')
        title.set_justify(Gtk.Justification.CENTER)
        hero.append(title)

        desc = Gtk.Label(
            label='Drop one or more .AppImage, .deb, or .rpm files anywhere in this window.\n'
                  'AppImage and local .deb installs require zero administrator privileges.',
            wrap=True, justify=Gtk.Justification.CENTER,
        )
        desc.add_css_class('dim-label')
        hero.append(desc)

        badges = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=2, margin_bottom=4)
        badges.append(_make_badge('.AppImage', 'badge-appimage'))
        badges.append(_make_badge('.deb (Local / RPM)', 'badge-deb'))
        badges.append(_make_badge('.rpm (dnf)', 'badge-rpm'))
        hero.append(badges)

        browse = _button_with_icon('Browse Files…', 'document-open-symbolic')
        browse.add_css_class('suggested-action')
        browse.add_css_class('pill')
        browse.set_halign(Gtk.Align.CENTER)
        browse.set_tooltip_text('Choose local package(s) (Ctrl+O)')
        browse.connect('clicked', lambda *_: self._on_pick_file())
        hero.append(browse)

        outer.append(hero)

        self.recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        outer.append(self.recent_box)
        return scroll

    def _refresh_recent_downloads(self):
        while child := self.recent_box.get_first_child():
            self.recent_box.remove(child)
        candidates = []
        if DOWNLOADS_DIR.is_dir():
            try:
                for entry in DOWNLOADS_DIR.iterdir():
                    if entry.is_file() and entry.suffix.lower() in SUPPORTED_SUFFIXES:
                        try:
                            stat = entry.stat()
                            if stat.st_size > 0:
                                candidates.append((stat.st_mtime, stat.st_size, entry))
                        except OSError:
                            continue
            except OSError:
                pass
        candidates.sort(key=lambda item: item[0], reverse=True)
        top = candidates[:5]
        if not top:
            self.recent_box.set_visible(False)
            return

        group = Adw.PreferencesGroup(
            title='Recent in Downloads',
            description='Select a downloaded package in one click.',
        )
        for mtime, size, path in top:
            suf = path.suffix.lower()
            badge_text, badge_cls, icon_name = self._suffix_visuals(suf)
            row = Adw.ActionRow(
                title=path.name,
                subtitle=f'{self._format_size(size)} · {_relative_time(mtime)}',
            )
            row.set_use_markup(False)
            row.set_activatable(True)
            row.connect('activated', lambda _r, p=path: self._set_selected_files([p]))
            icon = Gtk.Image(icon_name=icon_name, pixel_size=24)
            icon.add_css_class('file-icon')
            row.add_prefix(icon)
            row.add_suffix(_make_badge(badge_text, badge_cls))
            chevron = Gtk.Image(icon_name='go-next-symbolic')
            chevron.add_css_class('dim-label')
            row.add_suffix(chevron)
            group.add(row)
        self.recent_box.append(group)
        self.recent_box.set_visible(True)

    @staticmethod
    def _suffix_visuals(suffix: str) -> tuple[str, str, str]:
        if suffix == '.appimage':
            return 'AppImage', 'badge-appimage', 'application-x-executable-symbolic'
        if suffix == '.rpm':
            return 'RPM', 'badge-rpm', 'package-x-generic-symbolic'
        return 'DEB', 'badge-deb', 'package-x-generic-symbolic'

    def _build_install_selected(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        clamp = Adw.Clamp(
            maximum_size=700, margin_top=24, margin_bottom=24,
            margin_start=24, margin_end=24, tightening_threshold=520,
        )
        clamp.set_child(box)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        files = Adw.PreferencesGroup(title='Selected Package')
        self.file_row = Adw.ActionRow(title='No package selected', subtitle='Supports .AppImage, .deb, and .rpm')
        self.file_row.set_use_markup(False)
        self.file_row.set_subtitle_lines(2)
        self.file_icon = Gtk.Image(icon_name='package-x-generic-symbolic', pixel_size=34)
        self.file_icon.add_css_class('file-icon')
        self.file_row.add_prefix(self.file_icon)

        self.file_kind_badge = _make_badge('Package', 'badge-appimage')
        self.file_row.add_suffix(self.file_kind_badge)

        self.pick_btn = _button_with_icon('Change…', 'document-open-symbolic')
        self.pick_btn.set_valign(Gtk.Align.CENTER)
        self.pick_btn.set_tooltip_text('Choose other package(s) (Ctrl+O)')
        self.pick_btn.connect('clicked', lambda *_: self._on_pick_file())
        self.file_row.add_suffix(self.pick_btn)

        clear = Gtk.Button(
            icon_name='window-close-symbolic', valign=Gtk.Align.CENTER,
            tooltip_text='Clear selection (Esc)',
        )
        clear.add_css_class('flat')
        clear.connect('clicked', lambda *_: self._clear_selection())
        self.file_row.add_suffix(clear)
        files.add(self.file_row)

        # Live package inspector metadata row (version, arch, summary)
        self.inspect_row = Adw.ActionRow(title='Inspecting package…', visible=False)
        self.inspect_row.set_use_markup(False)
        self.inspect_row.set_subtitle_lines(2)
        self.inspect_row.add_prefix(Gtk.Image(icon_name='dialog-information-symbolic'))
        files.add(self.inspect_row)
        box.append(files)

        self.rpm_banner = Adw.Banner(title='RPM ready', button_label='Install with dnf')
        self.rpm_banner.set_revealed(False)
        self.rpm_banner.connect('button-clicked', lambda *_: self._on_install_last_rpm())
        box.append(self.rpm_banner)

        self.options_group = Adw.PreferencesGroup(
            title='Installation Options',
            description='To update an existing app, simply install its newer package.',
        )
        self.move_row = Adw.SwitchRow(
            title='Move AppImage to ~/Applications',
            subtitle='Keep the executable organized in ~/Applications after install.',
            active=True,
        )
        self.sandbox_row = Adw.SwitchRow(
            title='Electron compatibility mode',
            subtitle='Add --no-sandbox only for apps that fail to launch without it.',
        )
        self.extra_flags_row = Adw.EntryRow(title='Extra launch flags (optional)')
        self.extra_flags_row.set_tooltip_text('Example: --ozone-platform=wayland --disable-gpu')
        self.deb_mode_row = Adw.ComboRow(
            title='Debian package action',
            subtitle='Install for your current user only — no administrator access needed.',
        )
        self.deb_mode_row.set_model(Gtk.StringList.new(['Install locally', 'Convert to Fedora RPM']))
        self.deb_mode_row.connect('notify::selected', lambda *_: self._on_deb_mode_changed())
        for row in (self.move_row, self.sandbox_row, self.extra_flags_row, self.deb_mode_row):
            self.options_group.add(row)
        box.append(self.options_group)

        actions = Gtk.Box(spacing=12)
        self.run_btn = _button_with_icon('Install Package', 'system-software-install-symbolic')
        self.run_btn.set_sensitive(False)
        self.run_btn.set_halign(Gtk.Align.START)
        self.run_btn.add_css_class('suggested-action')
        self.run_btn.add_css_class('pill')
        self.run_btn.connect('clicked', lambda *_: self._on_run())
        actions.append(self.run_btn)
        box.append(actions)

        self.status_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.status_card.add_css_class('status-card')
        top = Gtk.Box(spacing=10)
        self.spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        top.append(self.spinner)
        self.status_icon = Gtk.Image(icon_name='emblem-default-symbolic', pixel_size=18, valign=Gtk.Align.CENTER)
        self.status_icon.add_css_class('status-icon-idle')
        top.append(self.status_icon)
        self.status_label = Gtk.Label(label='Ready when you are', xalign=0, wrap=True, hexpand=True)
        self.status_label.add_css_class('dim-label')
        top.append(self.status_label)
        self.quick_launch_btn = _button_with_icon('Launch', 'media-playback-start-symbolic')
        self.quick_launch_btn.add_css_class('pill')
        self.quick_launch_btn.set_valign(Gtk.Align.CENTER)
        self.quick_launch_btn.set_visible(False)
        self.quick_launch_btn.connect('clicked', lambda *_: self._on_quick_launch())
        top.append(self.quick_launch_btn)
        self.status_card.append(top)
        self.progress = Gtk.ProgressBar(visible=False)
        self.status_card.append(self.progress)
        box.append(self.status_card)

        log_group = Adw.PreferencesGroup()
        self.log_expander = Adw.ExpanderRow(
            title='Activity Log',
            subtitle='Detailed output from package extraction and setup',
        )
        self.log_expander.add_prefix(Gtk.Image(icon_name='utilities-terminal-symbolic'))
        copy = Gtk.Button(
            icon_name='edit-copy-symbolic', tooltip_text='Copy activity log',
            valign=Gtk.Align.CENTER,
        )
        copy.add_css_class('flat')
        copy.connect('clicked', self._copy_log)
        self.log_expander.add_suffix(copy)
        clear_log = Gtk.Button(
            icon_name='user-trash-symbolic', tooltip_text='Clear activity log',
            valign=Gtk.Align.CENTER,
        )
        clear_log.add_css_class('flat')
        clear_log.connect('clicked', lambda *_: self.log_view.get_buffer().set_text(''))
        self.log_expander.add_suffix(clear_log)

        log_card = Gtk.Box()
        log_card.add_css_class('log-card')
        self.log_scroll = Gtk.ScrolledWindow(min_content_height=140, max_content_height=240, hexpand=True)
        self.log_view = Gtk.TextView(
            editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
            top_margin=8, bottom_margin=8, left_margin=10, right_margin=10,
        )
        self.log_view.add_css_class('log-view')
        self.log_scroll.set_child(self.log_view)
        self.log_placeholder = Gtk.Label(label='Installation output will appear here.')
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

    def _build_installed_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp = Adw.Clamp(
            maximum_size=740, margin_top=24, margin_bottom=24,
            margin_start=24, margin_end=24, tightening_threshold=540,
        )
        clamp.set_child(box)
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(clamp)

        self.stats_strip = Gtk.Box(spacing=12, homogeneous=True, visible=False)
        self.stat_total_lbl = self._add_stat_card(self.stats_strip, 'Installed Apps')
        self.stat_appimage_lbl = self._add_stat_card(self.stats_strip, 'AppImages')
        self.stat_deb_lbl = self._add_stat_card(self.stats_strip, 'Debian Local')
        box.append(self.stats_strip)

        tools = Gtk.Box(spacing=8)
        self.search_entry = Gtk.SearchEntry(placeholder_text='Search applications…', hexpand=True)
        self.search_entry.set_tooltip_text('Search by name or path (Ctrl+F)')
        self.search_entry.connect('search-changed', lambda *_: self._render_installed_list())
        tools.append(self.search_entry)

        self.kind_filter = Gtk.DropDown.new_from_strings(['All types', 'AppImages', 'Debian'])
        self.kind_filter.set_valign(Gtk.Align.CENTER)
        self.kind_filter.set_tooltip_text('Filter by package type')
        self.kind_filter.connect('notify::selected', lambda *_: self._render_installed_list())
        tools.append(self.kind_filter)

        self.sort_filter = Gtk.DropDown.new_from_strings(['Sort: Name', 'Sort: Type', 'Sort: Size'])
        self.sort_filter.set_valign(Gtk.Align.CENTER)
        self.sort_filter.set_tooltip_text('Sort applications')
        self.sort_filter.connect('notify::selected', lambda *_: self._render_installed_list())
        tools.append(self.sort_filter)

        self.refresh_btn = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text='Refresh applications (Ctrl+R)')
        self.refresh_btn.set_valign(Gtk.Align.CENTER)
        self.refresh_btn.connect('clicked', lambda *_: self._refresh_installed_list())
        tools.append(self.refresh_btn)
        box.append(tools)

        self.installed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.installed_box)
        return scroll

    @staticmethod
    def _add_stat_card(container, caption):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=Gtk.Align.FILL)
        card.add_css_class('stats-card')
        val = Gtk.Label(label='0', xalign=0)
        val.add_css_class('stat-value')
        lbl = Gtk.Label(label=caption, xalign=0)
        lbl.add_css_class('stat-label')
        card.append(val)
        card.append(lbl)
        container.append(card)
        return val

    # --------------------------------------------------------------- helpers

    @staticmethod
    def _format_size(size):
        if size >= 1024 ** 3:
            return f'{size / 1024 ** 3:.2f} GB'
        return f'{size / (1024 * 1024):.1f} MB'

    @staticmethod
    def _app_kind_label(app):
        label = 'AppImage' if app.kind == 'appimage' else 'Debian · local install'
        if not app.managed:
            label += ' · discovered'
        return label

    @staticmethod
    def _apply_app_icon(image, app):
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

    # ------------------------------------------------------------- installed

    def _refresh_installed_list(self):
        if self.busy or self._refreshing:
            return
        self._refresh_serial += 1
        serial = self._refresh_serial
        self._refreshing = True
        self.refresh_btn.set_sensitive(False)
        def worker():
            try:
                apps, error = list_installed_apps(), None
            except Exception as exc:
                apps, error = [], str(exc)
            def finish():
                if serial != self._refresh_serial:
                    return False
                self._refreshing = False
                self.refresh_btn.set_sensitive(not self.busy)
                if error:
                    self._report_error('Could not read installed applications', error)
                else:
                    self.apps = apps
                    self._update_stats()
                    self._render_installed_list()
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker, daemon=True).start()

    def _update_stats(self):
        total = len(self.apps)
        appimages = sum(1 for a in self.apps if a.kind == 'appimage')
        debs = total - appimages
        self.stat_total_lbl.set_label(str(total))
        self.stat_appimage_lbl.set_label(str(appimages))
        self.stat_deb_lbl.set_label(str(debs))
        self.stats_strip.set_visible(total > 0)
        if hasattr(self.installed_page_meta, 'set_badge_number'):
            self.installed_page_meta.set_badge_number(total)

    def _render_installed_list(self):
        while child := self.installed_box.get_first_child():
            self.installed_box.remove(child)
        self.app_rows = []
        query = self.search_entry.get_text().strip().casefold()
        kind = {1: 'appimage', 2: 'deb-local'}.get(self.kind_filter.get_selected())
        matches = [
            app for app in self.apps
            if (not kind or app.kind == kind)
            and (not query or query in f'{app.name} {app.kind} {app.exec_path}'.casefold())
        ]
        if not matches:
            if not self.apps:
                page = Adw.StatusPage(
                    icon_name='system-software-install-symbolic',
                    title='Your apps belong here',
                    description='Packages installed with AppForge and discovered AppImages will appear here.',
                )
                button = _button_with_icon('Install a Package', 'list-add-symbolic')
                button.add_css_class('suggested-action')
                button.add_css_class('pill')
                button.set_halign(Gtk.Align.CENTER)
                button.connect('clicked', lambda *_: self.stack.set_visible_child_name('install'))
                page.set_child(button)
            else:
                page = Adw.StatusPage(
                    icon_name='system-search-symbolic',
                    title='No matching applications',
                    description='Try a different search query or package filter.',
                )
                button = Gtk.Button(label='Clear Filters', halign=Gtk.Align.CENTER)
                button.add_css_class('pill')
                button.connect('clicked', lambda *_: self._clear_filters())
                page.set_child(button)
            self.installed_box.append(page)
            self.installed_box.set_sensitive(not self.busy)
            return

        sort_mode = self.sort_filter.get_selected()
        if sort_mode == 1:
            matches.sort(key=lambda item: (item.kind, item.name.casefold()))
        elif sort_mode == 2:
            matches.sort(key=lambda item: (-_app_binary_size(item), item.name.casefold()))
        else:
            matches.sort(key=lambda item: item.name.casefold())

        group = Adw.PreferencesGroup(title=f'Showing {len(matches)} of {len(self.apps)}')
        for app in matches:
            healthy = is_app_healthy(app)
            row = Adw.ActionRow(title=app.name, subtitle=_pretty_path(app.exec_path))
            row.set_use_markup(False)
            row.set_subtitle_lines(1)
            row.set_tooltip_text(app.exec_path)
            if hasattr(row, 'set_activatable'):
                row.set_activatable(True)
                row.connect('activated', lambda _row, a=app: self._on_launch(a))

            icon = Gtk.Image(pixel_size=38)
            self._apply_app_icon(icon, app)
            row.add_prefix(icon)

            badges = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER, margin_end=4)
            if not healthy:
                badges.append(_make_badge('Missing', 'badge-missing'))
            if app.kind == 'appimage':
                badges.append(_make_badge('AppImage', 'badge-appimage'))
            else:
                badges.append(_make_badge('Debian', 'badge-deb'))
            if not app.managed:
                badges.append(_make_badge('Discovered', 'badge-discovered'))
            row.add_suffix(badges)

            launch_btn = Gtk.Button(
                icon_name='media-playback-start-symbolic',
                tooltip_text=f'Launch {app.name}',
                valign=Gtk.Align.CENTER,
                sensitive=healthy,
            )
            launch_btn.add_css_class('flat')
            launch_btn.connect('clicked', lambda _b, a=app: self._on_launch(a))
            row.add_suffix(launch_btn)

            if app.managed:
                edit_btn = Gtk.Button(
                    icon_name='document-edit-symbolic',
                    tooltip_text='Edit shortcut & launch flags',
                    valign=Gtk.Align.CENTER,
                )
                edit_btn.add_css_class('flat')
                edit_btn.connect('clicked', lambda _b, a=app: self._show_edit_dialog(a))
                row.add_suffix(edit_btn)

            info_btn = Gtk.Button(
                icon_name='dialog-information-symbolic',
                tooltip_text='Application details',
                valign=Gtk.Align.CENTER,
            )
            info_btn.add_css_class('flat')
            info_btn.connect('clicked', lambda _b, a=app: self._show_app_details(a))
            row.add_suffix(info_btn)

            folder_btn = Gtk.Button(
                icon_name='folder-open-symbolic',
                tooltip_text='Show application folder',
                valign=Gtk.Align.CENTER,
            )
            folder_btn.add_css_class('flat')
            folder_btn.connect('clicked', lambda _b, a=app: self._on_show_folder(a))
            row.add_suffix(folder_btn)

            trash_btn = Gtk.Button(
                icon_name='user-trash-symbolic',
                tooltip_text='Uninstall application' if app.managed else 'Remove shortcut only',
                valign=Gtk.Align.CENTER,
            )
            trash_btn.add_css_class('flat')
            trash_btn.add_css_class('destructive-icon')
            trash_btn.connect('clicked', lambda _b, a=app: self._on_uninstall(a))
            row.add_suffix(trash_btn)

            group.add(row)
            self.app_rows.append(row)
        self.installed_box.append(group)
        self.installed_box.set_sensitive(not self.busy)

    def _clear_filters(self):
        self.search_entry.set_text('')
        if self.kind_filter.get_selected() != 0:
            self.kind_filter.set_selected(0)
        if self.sort_filter.get_selected() != 0:
            self.sort_filter.set_selected(0)

    # ---------------------------------------------------------------- launch

    def _on_quick_launch(self):
        if self.last_installed_app is not None:
            self._on_launch(self.last_installed_app)

    def _on_launch(self, app):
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
                    raise RuntimeError('This terminal application needs its desktop launcher. Reinstall its package.')
                subprocess.Popen(
                    getattr(app, 'launch_argv', None) or [app.exec_path],
                    cwd=getattr(app, 'working_dir', '') or None,
                    start_new_session=True,
                )
            self._toast(f'Launching {app.name}…')
        except Exception as exc:
            self._report_error(f'Could not launch {app.name}', str(exc))

    def _on_show_folder(self, app):
        try:
            folder = Path(app.exec_path).parent
            if not folder.is_dir():
                raise FileNotFoundError(f'Folder is no longer available: {folder}')
            Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)
        except Exception as exc:
            self._report_error('Could not open folder', str(exc))

    def _show_edit_dialog(self, app: InstalledApp):
        dialog = Adw.Dialog(title=f'Edit {app.name}')
        dialog.set_content_width(480)
        dialog.set_content_height(430)
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        header.set_title_widget(Adw.WindowTitle(title=f'Edit {app.name}', subtitle='Shortcut & launch flags'))
        cancel = Gtk.Button(label='Cancel')
        cancel.connect('clicked', lambda *_: dialog.close())
        header.pack_start(cancel)
        save_btn = Gtk.Button(label='Save')
        save_btn.add_css_class('suggested-action')
        header.pack_end(save_btn)
        toolbar.add_top_bar(header)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title='Launcher Settings')

        name_row = Adw.EntryRow(title='Display Name')
        name_row.set_text(app.name)
        group.add(name_row)

        existing_flags = [tok for tok in (app.launch_argv[1:] if len(app.launch_argv) > 1 else []) if not tok.startswith('%')]
        flags_row = Adw.EntryRow(title='Launch Flags')
        flags_row.set_text(' '.join(shlex.quote(tok) for tok in existing_flags))
        flags_row.set_tooltip_text('Example: --no-sandbox --ozone-platform=wayland')
        group.add(flags_row)

        chosen_icon: list[Path | None] = [None]
        icon_row = Adw.ActionRow(
            title='Custom Icon',
            subtitle=_pretty_path(app.icon_path) if app.icon_path else 'Default icon',
        )
        icon_row.set_use_markup(False)
        pick_icon = _button_with_icon('Choose…', 'image-x-generic-symbolic')
        pick_icon.set_valign(Gtk.Align.CENTER)

        def on_pick_icon(_btn):
            fd = Gtk.FileDialog(title='Choose an icon image')
            flt = Gtk.FileFilter()
            flt.set_name('Icons (.png, .svg)')
            for pat in ('*.png', '*.svg', '*.PNG', '*.SVG'):
                flt.add_pattern(pat)
            store = Gio.ListStore.new(Gtk.FileFilter)
            store.append(flt)
            fd.set_filters(store)

            def done(d, res):
                try:
                    f = d.open_finish(res)
                    if f and f.get_path():
                        chosen_icon[0] = Path(f.get_path())
                        icon_row.set_subtitle(chosen_icon[0].name)
                except GLib.Error:
                    pass
            fd.open(self, None, done)

        pick_icon.connect('clicked', on_pick_icon)
        icon_row.add_suffix(pick_icon)
        group.add(icon_row)
        page.add(group)

        def on_save(_btn):
            new_name = name_row.get_text().strip()
            flags_text = flags_row.get_text().strip()
            try:
                update_app_shortcut(app, new_name, flags_text, chosen_icon[0])
                dialog.close()
                self._refresh_installed_list()
                self._toast(f'Updated {new_name}')
            except Exception as exc:
                self._toast(f'Could not update shortcut: {exc}')

        save_btn.connect('clicked', on_save)
        toolbar.set_content(page)
        dialog.set_child(toolbar)
        dialog.present(self)

    def _show_app_details(self, app):
        dialog = Adw.Dialog(title=app.name)
        dialog.set_content_width(480)
        dialog.set_content_height(480)
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        header.set_title_widget(Adw.WindowTitle(title=app.name, subtitle=self._app_kind_label(app)))
        close = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Close')
        close.add_css_class('flat')
        close.connect('clicked', lambda *_: dialog.close())
        header.pack_end(close)
        toolbar.add_top_bar(header)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title='Package Details')

        size_bytes = _app_binary_size(app)
        exec_size = self._format_size(size_bytes) if size_bytes else 'Unavailable'
        healthy = is_app_healthy(app)

        rows = [
            ('Status', 'Ready' if healthy else 'Binary missing'),
            ('Type', self._app_kind_label(app)),
            ('Managed by AppForge', 'Yes' if app.managed else 'No (discovered shortcut)'),
            ('Executable', _pretty_path(app.exec_path)),
            ('Binary Size', exec_size),
            ('Desktop Entry', _pretty_path(app.desktop_file) if app.desktop_file else 'None'),
        ]
        if app.install_dir:
            rows.append(('Install Directory', _pretty_path(app.install_dir)))

        for label, value in rows:
            row = Adw.ActionRow(title=label, subtitle=value)
            row.set_use_markup(False)
            row.set_subtitle_selectable(True)
            group.add(row)
        page.add(group)

        actions_group = Adw.PreferencesGroup()
        btn_box = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=6)
        launch_btn = _button_with_icon('Launch App', 'media-playback-start-symbolic')
        launch_btn.add_css_class('suggested-action')
        launch_btn.add_css_class('pill')
        launch_btn.set_sensitive(healthy)
        launch_btn.connect('clicked', lambda *_: (dialog.close(), self._on_launch(app)))
        btn_box.append(launch_btn)
        if app.managed:
            edit_btn = _button_with_icon('Edit', 'document-edit-symbolic')
            edit_btn.add_css_class('pill')
            edit_btn.connect('clicked', lambda *_: (dialog.close(), self._show_edit_dialog(app)))
            btn_box.append(edit_btn)
        folder_btn = _button_with_icon('Open Folder', 'folder-open-symbolic')
        folder_btn.add_css_class('pill')
        folder_btn.connect('clicked', lambda *_: self._on_show_folder(app))
        btn_box.append(folder_btn)
        actions_group.add(btn_box)
        page.add(actions_group)

        toolbar.set_content(page)
        dialog.set_child(toolbar)
        dialog.present(self)

    def _on_uninstall(self, app):
        if self.busy:
            return
        removes_package = app.managed and (app.kind != 'appimage' or getattr(app, 'owns_executable', True))
        dialog = Adw.AlertDialog.new(
            f'Uninstall {app.name}?' if removes_package else f'Remove {app.name} shortcut?',
            'The installed application and its menu entry will be removed. Personal app data is kept.'
            if removes_package else (
                'The menu entry and AppForge icon will be removed. The original AppImage is kept.'
                if app.managed else 'Only the menu shortcut will be removed. The application and icon files are kept.'
            ),
        )
        dialog.add_response('cancel', 'Cancel')
        dialog.add_response('remove', 'Uninstall' if removes_package else 'Remove Shortcut')
        dialog.set_response_appearance('remove', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response('cancel')
        dialog.set_close_response('cancel')
        def response(_dialog, choice):
            if choice == 'remove' and not self.busy:
                self._start_operation(
                    lambda: uninstall_app(app),
                    f'Removing {app.name}…',
                    lambda _result: f'Removed {app.name}' if removes_package else f'Removed {app.name} shortcut',
                )
        dialog.connect('response', response)
        dialog.present(self)

    def _on_close_request(self, _window):
        if self.busy:
            self._toast('Please wait for the current operation to finish.')
            return True
        return False

    def _on_install_fuse(self, _banner):
        def install():
            if not shutil.which('pkexec') or not shutil.which('dnf'):
                raise RuntimeError('Installing fuse-libs requires pkexec and dnf.')
            result = subprocess.run(
                ['pkexec', 'dnf', 'install', '-y', 'fuse-libs'],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            if result.returncode:
                raise RuntimeError(result.stdout.strip() or 'Installation was cancelled or failed.')
            self._append_log(result.stdout.strip())
        self._start_operation(install, 'Installing FUSE support…', lambda _: 'FUSE support installed')

    # ----------------------------------------------------------- file choice

    def _on_drop(self, _target, value, _x, _y):
        if self.busy:
            self._toast('An operation is already in progress.')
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
            self._toast('Wait for the current operation before choosing another package.')
            return False
        resolved: list[Path] = []
        try:
            for raw in paths:
                p = Path(raw).expanduser().resolve(strict=True)
                if not p.is_file() or p.suffix.lower() not in SUPPORTED_SUFFIXES:
                    raise ValueError(f'Unsupported file: {p.name}. Choose .AppImage, .deb, or .rpm.')
                if not p.stat().st_size:
                    raise ValueError(f'The selected package is empty: {p.name}')
                if p not in resolved:
                    resolved.append(p)
        except (OSError, ValueError) as exc:
            self._report_error('Could not select package', str(exc))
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
            self.file_row.set_title(p.name)
            self.file_row.set_subtitle(f'{self._format_size(total_size)} · {_pretty_path(p.parent)}')
            self._inspect_single_package(p)
        else:
            self.file_icon.set_from_icon_name('package-x-generic-symbolic')
            self.file_kind_badge.set_label(f'{len(resolved)} packages')
            self.file_kind_badge.add_css_class('badge-appimage')
            self.file_row.set_title(f'{len(resolved)} packages queued for installation')
            names = ', '.join(p.name for p in resolved[:3])
            if len(resolved) > 3:
                names += f' +{len(resolved) - 3} more'
            self.file_row.set_subtitle(f'{self._format_size(total_size)} total · {names}')
            self.inspect_row.set_visible(False)

        self.move_row.set_visible(has_appimage)
        self.deb_mode_row.set_visible(has_deb)
        self.sandbox_row.set_visible(not all_rpm)
        self.extra_flags_row.set_visible(not all_rpm)
        self.options_group.set_visible(not all_rpm)
        self.stack.set_visible_child_name('install')
        self.install_stack.set_visible_child_name('selected')
        self._set_status_style(
            'idle',
            'Package selected — ready to install' if len(resolved) == 1
            else f'{len(resolved)} packages ready to install',
        )
        self._on_deb_mode_changed()
        return True

    def _inspect_single_package(self, path: Path):
        self._inspect_serial += 1
        serial = self._inspect_serial
        self.inspect_row.set_title('Inspecting package metadata…')
        self.inspect_row.set_subtitle('')
        self.inspect_row.set_visible(True)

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
                self.inspect_row.set_title(' · '.join(parts))
                self.inspect_row.set_subtitle(info.get('summary') or 'Ready to install')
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
        self.inspect_row.set_visible(False)
        self.file_row.set_title('No package selected')
        self.file_row.set_subtitle('Supports .AppImage, .deb, and .rpm')
        self.file_icon.set_from_icon_name('package-x-generic-symbolic')
        self.extra_flags_row.set_text('')
        self.install_stack.set_visible_child_name('empty')
        self._set_status_style('idle', 'Ready when you are')
        self.sandbox_row.set_visible(True)
        self.extra_flags_row.set_visible(True)
        self.options_group.set_visible(True)
        self.deb_mode_row.set_selected(0)
        self._refresh_recent_downloads()
        self._on_deb_mode_changed()

    # ------------------------------------------------------------- feedback

    def _toast(self, message):
        self.toast_overlay.add_toast(Adw.Toast(title=message))

    def _report_error(self, heading, detail):
        self._append_log(f'{heading}: {detail}')
        if self.stack.get_visible_child_name() == 'install' or self.selected_files:
            self._set_status_style('error', heading + ' — see activity log')
            self.log_expander.set_expanded(True)
            self.stack.set_visible_child_name('install')
            self.install_stack.set_visible_child_name('selected')
        self._toast(heading)

    def _append_log(self, message):
        if not message:
            return
        def append():
            buffer = self.log_view.get_buffer()
            buffer.insert(buffer.get_end_iter(), str(message) + '\n')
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
        self._toast('Activity log copied')

    # -------------------------------------------------------------- controls

    def _on_deb_mode_changed(self):
        convert = self.deb_mode_row.get_selected() == 1
        self.deb_mode_row.set_subtitle(
            'Convert to an RPM package, then install it with dnf.' if convert
            else 'Install for your current user only — no administrator access needed.'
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
                btn_child.set_label('Convert to RPM')
                btn_child.set_icon_name('package-x-generic-symbolic')
            elif selected and self.selected_files[0].suffix.lower() == '.rpm':
                btn_child.set_label('Install RPM with dnf')
                btn_child.set_icon_name('system-software-install-symbolic')
            else:
                btn_child.set_label('Install Package')
                btn_child.set_icon_name('system-software-install-symbolic')

    def _set_busy(self, busy, status=''):
        self.busy = busy
        self.spinner.set_visible(busy)
        self.spinner.set_spinning(busy)
        self.progress.set_visible(busy)
        if busy:
            self._set_status_style('busy', status)
            self.log_expander.set_expanded(True)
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

    def _start_operation(self, operation, status, success):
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
                    self._on_done(False, 'Operation failed — see activity log')
                else:
                    try:
                        self._on_done(True, success(result))
                    except Exception as exc:
                        self._append_log('ERROR: ' + str(exc))
                        self._on_done(False, 'Operation failed — see activity log')
                return False
            GLib.idle_add(finish)
        threading.Thread(target=worker, daemon=True).start()

    def _on_run(self, _button=None):
        if not self.selected_files or self.busy:
            return
        queue = list(self.selected_files)
        for path in queue:
            if not path.is_file():
                self._report_error('Package is no longer available', str(path))
                self._update_controls()
                return
        move = self.move_row.get_active()
        no_sandbox = self.sandbox_row.get_active()
        deb_mode = self.deb_mode_row.get_selected()
        raw_flags = self.extra_flags_row.get_text().strip()
        try:
            extra_args = shlex.split(raw_flags) if raw_flags else []
        except ValueError as exc:
            self._report_error('Invalid extra launch flags', str(exc))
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
                    GLib.idle_add(self.status_label.set_label, f'Processing {idx} of {total}: {path.name}…')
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
                    return f'Created {obj.name} in {_pretty_path(obj.parent)}'
                if kind == 'rpm-installed':
                    return f'Installed {obj.name} via dnf'
                self.last_installed_app = obj
                return f'{obj.name} is ready in your app menu'
            last_app = next((obj for k, obj in reversed(results) if k == 'app'), None)
            if last_app:
                self.last_installed_app = last_app
            return f'Successfully processed {len(results)} packages'

        label = 'Processing package…' if len(queue) == 1 else f'Processing {len(queue)} packages…'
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
            'Installing converted RPM…',
            installed,
        )

    def _on_done(self, ok, message):
        self._set_busy(False, message)
        if self.last_rpm and self.last_rpm.is_file():
            self.rpm_banner.set_title(f'{self.last_rpm.name} is ready — install it with dnf.')
            self.rpm_banner.set_revealed(True)
        else:
            self.rpm_banner.set_revealed(False)
        self.fuse_banner.set_revealed(not has_fuse2())
        self._set_status_style('success' if ok else 'error', message)
        if not ok:
            self.log_expander.set_expanded(True)
        self._refresh_recent_downloads()
        self._refresh_installed_list()
        self._toast(message)
        if ok:
            self._append_log('Done. ' + message)
        return False

    # ------------------------------------------------------------- dialogs

    def _show_shortcuts(self):
        dialog = Adw.Dialog(title='Keyboard Shortcuts')
        dialog.set_content_width(420)
        dialog.set_content_height(460)
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        header.set_title_widget(Adw.WindowTitle(title='Keyboard Shortcuts'))
        close = Gtk.Button(icon_name='window-close-symbolic', tooltip_text='Close')
        close.add_css_class('flat')
        close.connect('clicked', lambda *_: dialog.close())
        header.pack_end(close)
        toolbar.add_top_bar(header)
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        for title, accel in (
            ('Browse for package(s)', 'Ctrl + O'),
            ('Refresh applications', 'Ctrl + R'),
            ('Search applications', 'Ctrl + F'),
            ('Clear selection', 'Esc'),
            ('Keyboard shortcuts', 'Ctrl + ?'),
            ('About AppForge', 'F1'),
            ('Quit', 'Ctrl + Q'),
        ):
            row = Adw.ActionRow(title=title)
            key = Gtk.Label(label=accel)
            key.add_css_class('keycap')
            key.set_valign(Gtk.Align.CENTER)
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
            comments='Native AppImage, Debian (.deb), and RPM package integration for Fedora.',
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
