# AppForge 4.0

**Created by [TheHamiX](https://github.com/TheHamiX)**

AppForge 4.0 is a native **GTK 4 / Libadwaita** package workbench for Fedora Linux that makes installing, inspecting, and managing **`.AppImage`**, **`.deb`**, and **`.rpm`** packages effortless — featuring a responsive 4-workspace sidebar architecture, custom Cairo vector gauges, an inline master-detail app inspector, zero-sudo local installs, and full CLI support.

---

## Features

- **Multi-Format Package Support**:
  - **`.AppImage`** — Extracts icon & metadata, organizes into `~/Applications/`, sets executable permissions, and creates native desktop menu entries.
  - **`.deb` (Local or RPM)** — Extracts user-local desktop apps into `~/.local/share/appforge-apps/` with zero `sudo`, or converts to Fedora `.rpm` via `alien` + `rpmbuild`.
  - **`.rpm` Direct Install** — Inspects RPM metadata and installs via `dnf` with `pkexec`.
- **Batch Drag & Drop Queue** — Drop or select multiple `.AppImage`, `.deb`, or `.rpm` files at once and install them sequentially with live progress.
- **Live Package Inspector** — Preview real package name, version, architecture, and summary before installing.
- **One-Click Recent Downloads** — Automatically lists the latest `.AppImage`, `.deb`, and `.rpm` files from `~/Downloads`.
- **Powerful Applications Manager**:
  - Live stats strip & tab badge counter (`Installed Apps`, `AppImages`, `Debian Local`).
  - Instant search, package-type filtering, and sorting (`Name`, `Type`, `Size`).
  - **Edit Shortcut Dialog** — Rename managed apps, customize launch flags (e.g., `--no-sandbox`, `--ozone-platform=wayland`), or set a custom `.png`/`.svg` icon.
  - **Health Check** — Automatically flags broken shortcuts whose binary was moved or deleted.
  - **Application Details Dialog** — Inspect executable path, size, `.desktop` file, and launch or open folder in one click.
  - **Rebuild Menu & Icon Cache** directly from the main menu.
- **Persistent Appearance Switcher** — Switch between `Follow System`, `Light`, and `Dark` themes (saved in `~/.config/appforge/settings.json`).
- **Built-in CLI**:
  ```bash
  appforge --version
  appforge list
  appforge install ~/Downloads/MyApp.AppImage
  ```

---

## Installation (Fedora)

Clone the repository and run the user-local installer:

```bash
git clone https://github.com/TheHamiX/AppForge.git
cd AppForge
./install.sh --check
./install.sh
```

**Requirements**: Python 3 with `python3-gobject`, `gtk4` (4.10+), and `libadwaita` (1.5+) — all included or available in Fedora Workstation. Optional tools: `fuse-libs` (for FUSE 2 AppImages), `dpkg` (for `.deb` extraction), and `alien` + `rpm-build` (for `.deb` → `.rpm` conversion).

AppForge installs into `~/.local/share/appforge/` with a launcher at `~/.local/bin/appforge` and an application menu entry.

---

## Author & License

Created and maintained by **[TheHamiX](https://github.com/TheHamiX)**.
Released under the [MIT License](LICENSE).

---

<h3 align="center">☕ Support my work</h3>

<p align="center">
  If you find this project useful, you can support me with crypto. Thank you!
</p>

<p align="center">
  <b>USDT (TRC20) — Tron</b><br/>
  <code>TLtZ3MzfBxE9eE9C9XafMjArRSZ7jjrbCK</code>
</p>

<p align="center">
  <b>USDT (BEP20) — BNB Smart Chain</b><br/>
  <code>0xAA1Ecc4985f8b5060116E1438014B3fe4640d3Be</code>
</p>

<p align="center">
  <b>USDT (ERC20) — Ethereum</b><br/>
  <code>0xAA1Ecc4985f8b5060116E1438014B3fe4640d3Be</code>
</p>
