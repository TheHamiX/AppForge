# Changelog

## 3.0.0 — 2026-12-16

- **Direct `.rpm` package support** alongside `.AppImage` and `.deb`.
- **Multi-file batch installation queue** via drag-and-drop or multi-file picker.
- **Live Package Inspector** showing package name, version, architecture, and summary before installing.
- **Custom launch flags** input during installation and a full **Edit Shortcut Dialog** (rename app, edit launch flags, choose custom `.png`/`.svg` icon) for managed apps.
- **Applications View upgrades**: sorting (`Name`, `Type`, `Size`), broken-binary health check badge (`Missing`), and one-click **Rebuild Menu & Icon Cache** in the main menu.
- **Persistent Appearance setting** (`Follow System` / `Light` / `Dark` saved in `~/.config/appforge/settings.json`).
- **CLI subcommands**: `appforge list`, `appforge install <files...>`, and `appforge --version`.
- Credited **TheHamiX** as creator with GitHub repository links in About dialog and documentation.

## 2.2.0 — 2026-12-16

- Redesign the Install empty state with an interactive dashed dropzone, format badges, and a one-click **Recent in Downloads** picker.
- Upgrade the Install view with semantic status cards, a quick **Launch** button right after installation, and a collapsible Activity Log (`Adw.ExpanderRow`) that auto-expands on activity or errors.
- Upgrade the Applications view with a live summary stats strip, tab badge counter, crisp package-type pills, shortened `~` paths, subtle destructive hover states, and an **Application Details** dialog.
- Add an **Appearance** submenu (Follow System / Light / Dark) in the main menu.

## 2.1.0 — 2026-12-16

- Keep the current tab when an error happens outside the Install view, such as a failed refresh or launch in Applications.
- Align the README version with the application version.

## 2.0.0 — 2026-12-16

- Add installed-app search, package filters, refresh and folder actions, with clear removal confirmation and shortcut-only removal for discovered apps.
- Improve package selection, contextual actions, background operation status, activity-log copying and native responsive layouts.
- Preserve local package launch arguments, environment assignments and working directories; stage package updates and protect unrelated files during removal.
- Validate installer dependencies, support repair from the installed copy, quote special paths correctly and restore previous resources on installation failures. Keep one controlled backup while preserving managed applications and their manifest.
- Replace placeholder setup instructions with local installation, update guidance and package compatibility limits.
