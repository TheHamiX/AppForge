# Changelog

## 4.0.0 — 2026-12-16

- **Complete Workbench UI/UX Overhaul**:
  - **Split Navigation Architecture (`Adw.OverlaySplitView`)**: Left navigation rail with live counts and 4 dedicated workspaces (`Install Package`, `Downloads Inbox`, `App Library`, `System & Health`) plus instant keyboard shortcuts (`Ctrl+1..4`). Ergonomically sized (`1060×680`) to fit `1366×768` laptop displays comfortably while scaling cleanly on larger monitors.
  - **Custom PyCairo Vector Graphics**: Blueprint-style interactive `DropReticleCanvas` and hardware-instrument `SegmentedStorageBar` storage breakdown gauges in both the sidebar and System Health view.
  - **4-Stage Visual Install Pipeline**: Live step indicator (`1 · Verify` → `2 · Extract` → `3 · Integrate` → `4 · Ready`) synchronized with package extraction and desktop integration.
  - **Inline Master-Detail App Inspector**: Slide-in right inspector pane in `App Library` (no modal blocking!) with app pinning/favorites (`★`), 1-click path copy, inline launcher/icon editor, and 1-click flag preset chips (`+ --no-sandbox`, `+ --ozone-platform=wayland`).
  - **Dedicated Downloads Inbox & System Health**: Full `~/Downloads` scanner with 1-click staging, Fedora runtime diagnostics (`FUSE 2`, `dpkg-deb`, `dnf`, `alien`, caches), and a 1-click **Broken Shortcut Cleaner**.
  - **Tactile Micro-Interactions**: Explicit `<170ms` `cubic-bezier(0.23, 1, 0.32, 1)` transitions, subtle `:active` press scale (`0.97`), and zero-latency workspace switching.

## 3.1.0 — 2026-12-16

- **Major Graphical UI Redesign**:
  - Vivid gradient **Hero Banner** with a new multi-stop glassmorphic **AppForge vector logo**, luminous CTA button, and 3 color-coded format showcase tiles (`AppImage`, `.deb`, `.rpm`).
  - **Visual App Store Card Grid** (`Gtk.FlowBox`) in the Applications view with colored gradient top accent bars, large 50px squircle app icons, size & type pills, prominent **Launch** buttons, and a persistent **Grid / List View** toggle.
  - **Graphical Dashboard Stats Strip** with colored icon badges showing total apps, package breakdown, and total library disk size.
  - **Visual Recent Downloads Cards** in a 2-column grid for one-click selection.
  - **Branded HeaderBar** with AppForge logo, version pill, and one-click **Light / Dark** theme toggle button.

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
