#!/usr/bin/env bash
# User-local installation. Never installs dependencies or invokes privilege tools.
set -euo pipefail

SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)"
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'AppForge requires Python 3 with python3-gobject, GTK 4 and Libadwaita.' >&2
    exit 1
fi

exec python3 - "$SOURCE_DIR" "$@" <<'PYTHON'
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile


def fail(message):
    print(f"AppForge installation failed: {message}", file=sys.stderr)
    raise SystemExit(1)


source = Path(sys.argv[1])
arguments = sys.argv[2:]
if arguments in (["--help"], ["-h"]):
    print("Usage: ./install.sh [--check]\n"
          "Install or update AppForge for the current user.\n"
          "--check validates source files and installed GUI dependencies without writing files.")
    raise SystemExit(0)
if arguments not in ([], ["--check"]):
    fail("unknown argument; use ./install.sh --help")

required = ("appforge.py", "appforge_core.py", "install.sh", "assets/appforge.svg")
for relative in required:
    if not (source / relative).is_file():
        fail(f"source file is missing: {source / relative}")
try:
    for relative in ("appforge.py", "appforge_core.py"):
        compile((source / relative).read_bytes(), str(source / relative), "exec")
except (OSError, SyntaxError) as error:
    fail(f"source validation: {error}")

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk
    if (Gtk.MAJOR_VERSION, Gtk.MINOR_VERSION) < (4, 10):
        raise RuntimeError("GTK 4.10 or newer is required")
    if (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) < (1, 5):
        raise RuntimeError("Libadwaita 1.5 or newer is required")
except (ImportError, ValueError, RuntimeError, AttributeError) as error:
    fail(f"{error}\nUse a Python 3 interpreter with python3-gobject, "
         "GTK 4.10+ and Libadwaita 1.5+ installed. On Fedora the packages are "
         "python3-gobject, gtk4 and libadwaita. This installer does not install packages.")

print(f"Dependencies OK: {sys.executable}, GTK {Gtk.MAJOR_VERSION}.{Gtk.MINOR_VERSION}, "
      f"Libadwaita {Adw.MAJOR_VERSION}.{Adw.MINOR_VERSION}")
if arguments == ["--check"]:
    print("Source files OK. No installation files changed.")
    raise SystemExit(0)

home_text = os.environ.get("HOME", "")
if not home_text or not Path(home_text).is_absolute():
    fail("HOME must name an absolute directory")
home = Path(home_text)
share = home / ".local/share"
app_dir = share / "appforge"
backup_dir = share / "appforge.backup"
launcher = home / ".local/bin/appforge"
icon = share / "icons/hicolor/scalable/apps/appforge.svg"
desktop = share / "applications/appforge.desktop"


def lexists(path):
    return os.path.lexists(path)


def remove(path):
    if path.is_symlink() or not path.is_dir():
        path.unlink(missing_ok=True)
    else:
        shutil.rmtree(path)


def desktop_argument(argument):
    # Exec quoting is separate from desktop-entry string escaping. Percent
    # signs must survive the desktop field-code expansion as literal percent.
    quoted = '"' + "".join(
        chr(92) + char if char in ('"', chr(92), '$', chr(96)) else char
        for char in str(argument)
    ).replace("%", "%%") + '"'
    return quoted.replace(chr(92), chr(92) * 2).replace("\n", r"\n").replace("\r", r"\r")


def copy_resource(original, destination):
    if original.is_symlink():
        destination.symlink_to(os.readlink(original))
    elif original.is_dir():
        shutil.copytree(original, destination, symlinks=True)
    else:
        shutil.copy2(original, destination)


# A directory with this name could belong to the user. Only rotate backups
# created by this installer, and refuse unexpected directory targets.
if lexists(backup_dir):
    try:
        marker = json.loads((backup_dir / "appforge-backup.json").read_text())
        if backup_dir.is_symlink() or marker.get("application") != "appforge" or marker.get("format") != 1:
            raise ValueError("not an AppForge backup")
    except (OSError, ValueError, AttributeError) as error:
        fail(f"refusing to replace an unrecognized backup at {backup_dir}: {error}")
if lexists(app_dir) and (app_dir.is_symlink() or not app_dir.is_dir()):
    fail(f"installation path must be a directory, not a file or symlink: {app_dir}")
for target in (launcher, icon, desktop):
    if target.is_dir() and not target.is_symlink():
        fail(f"expected a file, but found a directory: {target}")

stages = []
journal = []
transaction = None
old_backup = None
backup_publication_started = False
committed = False
preserve_recovery = False


def interrupted(_number, _frame):
    raise KeyboardInterrupt("installation interrupted")


signal.signal(signal.SIGTERM, interrupted)
try:
    share.mkdir(parents=True, exist_ok=True)
    transaction = Path(tempfile.mkdtemp(prefix=".appforge-install-", dir=share))
    new_backup = transaction / "backup"
    new_backup.mkdir()
    resources = []
    targets = (app_dir, launcher, icon, desktop)
    backup_names = ("appforge", "appforge-launcher", "appforge.svg", "appforge.desktop")
    for target, name in zip(targets, backup_names):
        target.parent.mkdir(parents=True, exist_ok=True)
        # Each replacement is staged on its destination filesystem, including
        # installations where ~/.local/bin lives on a separate mount.
        stage = Path(tempfile.mkdtemp(prefix=".appforge-stage-", dir=target.parent))
        stages.append(stage)
        fresh = stage / "new"
        if lexists(target):
            copy_resource(target, new_backup / name)
        resources.append((target, fresh, stage / "previous"))

    staged_app = resources[0][1]
    staged_app.mkdir()
    for relative in required + ("README.md", "CHANGELOG.md", "LICENSE"):
        origin = source / relative
        if origin.is_file():
            destination = staged_app / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, destination)
            destination.chmod(0o755 if relative in ("appforge.py", "install.sh") else 0o644)

    resources[1][1].write_text(
        "#!/bin/sh\nexec " + shlex.quote(sys.executable) + " "
        + shlex.quote(str(app_dir / "appforge.py")) + ' "$@"\n', encoding="utf-8"
    )
    resources[1][1].chmod(0o755)
    shutil.copy2(staged_app / "assets/appforge.svg", resources[2][1])
    resources[2][1].chmod(0o644)
    resources[3][1].write_text(
        "[Desktop Entry]\nName=AppForge\n"
        "Comment=Manage AppImages and local Debian packages\n"
        f"Exec=/bin/sh {desktop_argument(launcher)} %U\n"
        "Terminal=false\nType=Application\nIcon=appforge\n"
        "StartupWMClass=io.github.thehamix.AppForge\nCategories=Utility;\n"
        "MimeType=application/vnd.appimage;application/vnd.debian.binary-package;\n",
        encoding="utf-8",
    )
    resources[3][1].chmod(0o644)
    (new_backup / "appforge-backup.json").write_text(json.dumps({
        "application": "appforge", "format": 1,
        "resources": {name: str(target) for target, name in zip(targets, backup_names)},
    }, indent=2) + "\n", encoding="utf-8")

    # All source reads, copies and validation finish before replacing any live
    # resource. This also permits running ~/.local/share/appforge/install.sh.
    for target, fresh, previous in resources:
        existed = lexists(target)
        journal.append((target, previous if existed else None))
        if existed:
            os.replace(target, previous)
        os.replace(fresh, target)

    if lexists(backup_dir):
        old_backup = transaction / "old-backup"
        os.replace(backup_dir, old_backup)
    backup_publication_started = True
    os.replace(new_backup, backup_dir)
    committed = True
except (OSError, ValueError, KeyboardInterrupt) as error:
    # Ignore another interrupt while restoring the previous installation.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    rollback_errors = []
    for target, previous in reversed(journal):
        try:
            if previous is None:
                remove(target)
            elif lexists(previous):
                remove(target)
                os.replace(previous, target)
        except OSError as rollback_error:
            rollback_errors.append(f"{target}: {rollback_error}")
    try:
        if backup_publication_started and not lexists(new_backup):
            remove(backup_dir)
        if old_backup is not None and lexists(old_backup):
            os.replace(old_backup, backup_dir)
    except OSError as rollback_error:
        rollback_errors.append(f"{backup_dir}: {rollback_error}")
    if rollback_errors:
        preserve_recovery = True
        fail(f"{error}\nRecovery files were retained in {transaction} and "
             f"{', '.join(map(str, stages))}.\n" + "\n".join(rollback_errors))
    fail(f"{error}\nPrevious installation restored; application data was not changed.")
finally:
    if not preserve_recovery:
        for stage in stages:
            shutil.rmtree(stage, ignore_errors=True)
        if transaction is not None:
            shutil.rmtree(transaction, ignore_errors=True)

if committed:
    for command in (
        ["update-desktop-database", str(desktop.parent)],
        ["gtk-update-icon-cache", "-f", "-t", str(share / "icons/hicolor")],
    ):
        if shutil.which(command[0]):
            try:
                subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            except (OSError, subprocess.TimeoutExpired):
                pass
    print(f"AppForge installed in {app_dir}\n"
          f"Launch it from your app menu or run: {launcher}\n"
          f"Previous installation resources: {backup_dir}")
PYTHON
