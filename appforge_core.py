#!/usr/bin/env python3
"""User-local package integration with staged, reversible filesystem changes."""

import configparser
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Callable, Optional

HOME = Path.home()
APPS_DIR = HOME / "Applications"
LOCAL_APPS_DIR = HOME / ".local" / "share" / "appforge-apps"
DESKTOP_DIR = HOME / ".local" / "share" / "applications"
ICON_BASE_DIR = HOME / ".local" / "share" / "icons" / "hicolor"
MANIFEST_PATH = HOME / ".local" / "share" / "appforge-manifest.json"


@dataclass
class InstalledApp:
    id: str
    name: str
    kind: str
    exec_path: str
    desktop_file: str
    icon_path: str
    install_dir: str
    managed: bool = True
    launch_argv: list[str] = field(default_factory=list)
    owns_executable: bool = True
    working_dir: str = ""
    terminal: bool = False


def _run(cmd: list[str], cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, check=False, timeout=600)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Command timed out after 10 minutes: {cmd[0]}") from exc


def has_fuse2() -> bool:
    return any(Path(p).exists() for p in ("/usr/lib64/libfuse.so.2", "/usr/lib/libfuse.so.2"))


def _refresh_desktop_caches() -> None:
    # Cache programs are optional; their failure must not invalidate a completed install.
    for command in (["update-desktop-database", str(DESKTOP_DIR)],
                    ["gtk-update-icon-cache", "-f", "-t", str(ICON_BASE_DIR)]):
        if shutil.which(command[0]):
            try:
                _run(command)
            except (OSError, RuntimeError):
                pass


def _validate_manifest(data: object) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("apps"), dict):
        raise RuntimeError(f"Invalid AppForge manifest: {MANIFEST_PATH}. Expected an apps object; the file was preserved.")
    return data


def _load_manifest() -> dict:
    try:
        return _validate_manifest(json.loads(MANIFEST_PATH.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {"apps": {}}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read AppForge manifest {MANIFEST_PATH}: {exc}. The file was preserved.") from exc


def _save_manifest(data: dict) -> None:
    _validate_manifest(data)
    content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".appforge-manifest-",
                                         dir=MANIFEST_PATH.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, MANIFEST_PATH)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return slug or "custom-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]


def _find_best_icon(root: Path, icon_hint: str = "") -> Optional[Path]:
    candidates = []
    for pattern in ("*.png", "*.svg", ".DirIcon"):
        for path in root.rglob(pattern):
            try:
                if path.is_file() and path.resolve().is_relative_to(root.resolve()):
                    candidates.append(path.resolve())
            except OSError:
                continue
    def score(path):
        size = re.search(r"(\d+)x\1", str(path))
        return (bool(icon_hint and Path(icon_hint).stem.lower() == path.stem.lower()),
                int(size.group(1)) if size else (512 if path.suffix.lower() == ".svg" else 64),
                path.stat().st_size, str(path))
    return max(candidates, key=score) if candidates else None


def _install_icon(src_icon: Optional[Path], slug: str, base_dir: Optional[Path] = None) -> str:
    if not src_icon or not src_icon.is_file():
        return "application-x-executable"
    ext = src_icon.suffix.lower()
    if ext not in (".png", ".svg"):
        ext = ".png"
    target_dir = (base_dir or ICON_BASE_DIR) / ("scalable/apps" if ext == ".svg" else "512x512/apps")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"appforge-{slug}{ext}"
    shutil.copy2(src_icon, target)
    return str(target)


def _parse_desktop_metadata(root: Path, fallback_name: str) -> dict:
    meta = {"Name": fallback_name, "Comment": f"{fallback_name} Application", "Categories": "Utility;",
            "StartupWMClass": fallback_name, "Icon": "", "Exec": "", "MimeType": "",
            "Terminal": "false", "Path": ""}
    desktops = sorted(root.rglob("*.desktop"), key=lambda p: (len(p.parts), str(p)))
    for desktop in desktops:
        if not desktop.resolve().is_relative_to(root.resolve()):
            continue
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(desktop, encoding="utf-8")
            if cp.has_section("Desktop Entry"):
                section = cp["Desktop Entry"]
                if section.get("Type", "Application") != "Application":
                    continue
                for key in meta:
                    if section.get(key, "").strip():
                        meta[key] = section[key].strip()
                break
        except (OSError, UnicodeError, configparser.Error):
            continue
    return meta


def _extract_appimage_metadata(src_path: Path, tmp_path: Path, log_cb: Callable[[str], None]) -> Path:
    for pattern in ("*.desktop", ".DirIcon", "*.png", "*.svg", "usr/share/icons/*"):
        _run([str(src_path), "--appimage-extract", pattern], cwd=tmp_path)
    squash = tmp_path / "squashfs-root"
    if squash.is_dir() and any(squash.rglob("*.desktop")) and _find_best_icon(squash):
        return squash
    log_cb("Running full AppImage metadata extraction...")
    result = _run([str(src_path), "--appimage-extract"], cwd=tmp_path)
    if result.returncode != 0 or not squash.is_dir():
        raise RuntimeError(f"Failed to extract AppImage:\n{result.stdout}")
    return squash


def _record(info: object, app_id: str) -> Optional[InstalledApp]:
    if not isinstance(info, dict):
        return None
    required = ("id", "name", "kind", "exec_path", "desktop_file", "icon_path", "install_dir")
    if any(not isinstance(info.get(key), str) or not info[key] for key in required):
        return None
    if info["id"] != app_id or info["kind"] not in ("appimage", "deb-local"):
        return None
    if any(key in info and not isinstance(info[key], bool) for key in ("managed", "owns_executable", "terminal")):
        return None
    argv = info.get("launch_argv", [])
    if not isinstance(argv, list) or any(not isinstance(arg, str) for arg in argv):
        return None
    if not isinstance(info.get("working_dir", ""), str):
        return None
    names = {item.name for item in fields(InstalledApp)}
    return InstalledApp(**{key: value for key, value in info.items() if key in names})


def _command_index(argv: list[str]) -> int:
    if not argv:
        raise RuntimeError("The package desktop entry has no executable command.")
    if Path(argv[0]).name != "env":
        return 0
    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg == "--":
            return index + 1
        if arg in ("-u", "--unset", "-C", "--chdir"):
            index += 2
        elif arg.startswith("-") or re.match(r"^[A-Za-z_][A-Za-z_0-9]*=", arg):
            index += 1
        else:
            return index
    raise RuntimeError("The package env command has no executable.")


def _split_exec(value: str) -> list[str]:
    try:
        argv = shlex.split(value)
    except ValueError as exc:
        raise RuntimeError(f"Invalid desktop executable command: {exc}") from exc
    if argv:
        _command_index(argv)
    return argv


def _launch_argv(argv: list[str], name: str = "", icon: str = "", desktop: str = "") -> list[str]:
    result = []
    for arg in argv:
        if arg in ("%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%v", "%m"):
            continue
        if arg == "%i":
            if icon:
                result.extend(["--icon", icon])
            continue
        result.append(arg.replace("%c", name).replace("%k", desktop).replace("%%", "%"))
    return result


def _exec_text(argv: list[str]) -> str:
    def quote(arg):
        if arg in ("%f", "%F", "%u", "%U", "%i", "%c", "%k"):
            return arg
        # Desktop Exec is tokenized directly, without invoking a shell.
        escaped = arg.replace("%", "%%").replace(chr(92), chr(92) * 4)
        for char in ("\"", "`", "$"):
            escaped = escaped.replace(char, "\\" + char)
        return '"' + escaped + '"'
    return " ".join(quote(arg) for arg in argv)


def _desktop_text(meta: dict, argv: list[str], icon: str, working_dir: str = "") -> str:
    def clean(value):
        return str(value).replace(chr(92), chr(92) * 2).replace("\n", "\\n").replace("\r", "")
    values = {"Name": meta["Name"], "Comment": meta["Comment"], "Exec": _exec_text(argv),
              "Terminal": str(meta.get("Terminal", "false")).lower(), "Type": "Application",
              "Icon": icon, "StartupWMClass": meta["StartupWMClass"], "Categories": meta["Categories"]}
    if meta.get("MimeType"):
        values["MimeType"] = meta["MimeType"]
    if working_dir:
        values["Path"] = working_dir
    return "[Desktop Entry]\n" + "".join(f"{key}={value if key == 'Exec' else clean(value)}\n" for key, value in values.items())


def _replace_paths(changes: list[tuple[Optional[Path], Path]], manifest: Optional[dict] = None) -> None:
    """Publish prepared paths, restoring every previous path if publication fails."""
    backups = []
    try:
        for staged, target in changes:
            target.parent.mkdir(parents=True, exist_ok=True)
            backup_dir = Path(tempfile.mkdtemp(prefix=".appforge-backup-", dir=target.parent))
            backup = backup_dir / "previous"
            existed = target.exists() or target.is_symlink()
            if existed:
                os.replace(target, backup)
            backups.append((target, backup, backup_dir, existed))
            if staged is not None:
                os.replace(staged, target)
        if manifest is not None:
            _save_manifest(manifest)
    except Exception:
        for target, backup, _, existed in reversed(backups):
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)
            if existed:
                os.replace(backup, target)
        raise
    finally:
        for _, _, backup_dir, _ in backups:
            shutil.rmtree(backup_dir, ignore_errors=True)


def _existing_app(manifest: dict, app_id: str, name: str) -> Optional[InstalledApp]:
    if app_id not in manifest["apps"]:
        return None
    app = _record(manifest["apps"][app_id], app_id)
    if app is None or app.name.casefold() != name.casefold():
        raise RuntimeError(f"Another application uses the install identifier {app_id}. The existing files were preserved.")
    return app


def _check_target(target: Path, previous: Optional[InstalledApp], key: str) -> None:
    if target.is_symlink():
        raise RuntimeError(f"Refusing to replace a symbolic link: {target}")
    if target.exists() and (previous is None or Path(getattr(previous, key)).absolute() != target.absolute()):
        raise RuntimeError(f"Destination already exists and is not owned by this application: {target}")
    if target.exists() and (target.is_dir() != (key == "install_dir")):
        raise RuntimeError(f"Destination has an unexpected file type: {target}")


def _obsolete_assets(previous: Optional[InstalledApp], manifest: dict, desktop: Path, icon: str) -> list:
    if previous is None:
        return []
    other = [value for key, value in manifest["apps"].items() if key != previous.id and isinstance(value, dict)]
    removals = []
    old_desktop = Path(previous.desktop_file)
    if (old_desktop != desktop and _owned_direct_child(old_desktop, DESKTOP_DIR)
            and old_desktop.name.startswith("appforge-") and old_desktop.is_file()
            and not any(value.get("desktop_file") == str(old_desktop) for value in other)):
        removals.append((None, old_desktop))
    old_icon = Path(previous.icon_path)
    if (str(old_icon) != icon and _owned_icon(old_icon) and old_icon.is_file()
            and not any(value.get("icon_path") == str(old_icon) for value in other)):
        removals.append((None, old_icon))
    return removals


def _prepare_assets(stage: Path, root: Path, meta: dict, app_id: str, argv: list[str],
                    working_dir: str = "") -> tuple[str, Path, list]:
    staged_icon = _install_icon(_find_best_icon(root, meta.get("Icon", "")), app_id, stage / "icons")
    changes = []
    icon_path = staged_icon
    if staged_icon != "application-x-executable":
        staged = Path(staged_icon)
        icon_path = str(ICON_BASE_DIR / staged.relative_to(stage / "icons"))
        changes.append((staged, Path(icon_path)))
    desktop_path = DESKTOP_DIR / f"appforge-{app_id}.desktop"
    staged_desktop = stage / "launcher.desktop"
    staged_desktop.write_text(_desktop_text(meta, argv, icon_path, working_dir), encoding="utf-8")
    staged_desktop.chmod(0o644)
    changes.append((staged_desktop, desktop_path))
    return icon_path, desktop_path, changes


def install_appimage(src_path: Path, move_to_apps: bool = True, no_sandbox: bool = False,
                     extra_args: Optional[list[str]] = None,
                     log_cb: Callable[[str], None] = print) -> InstalledApp:
    src_path = Path(src_path).resolve()
    if not src_path.is_file():
        raise FileNotFoundError(f"File not found: {src_path}")
    manifest = _load_manifest()
    raw_stem = re.sub(r"[-_]?(x86_64|amd64|arm64|aarch64|linux|umhtph|[0-9]+\.[0-9]+.*)$", "", src_path.stem, flags=re.I)
    fallback_name = raw_stem.strip("-_") or src_path.stem
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    DESKTOP_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".appforge-stage-", dir=APPS_DIR) as tmp:
        stage = Path(tmp)
        staged_image = stage / "package.AppImage"
        shutil.copy2(src_path, staged_image)
        staged_image.chmod(staged_image.stat().st_mode | 0o755)
        log_cb("Extracting icon and metadata from AppImage...")
        root = _extract_appimage_metadata(staged_image, stage, log_cb)
        meta = _parse_desktop_metadata(root, fallback_name)
        slug = _slugify(meta["Name"])
        app_id = f"appimage-{slug}"
        previous = _existing_app(manifest, app_id, meta["Name"])
        target = APPS_DIR / f"{slug}.AppImage" if move_to_apps else src_path
        if move_to_apps and target != src_path:
            _check_target(target, previous, "exec_path")
        flags = list(extra_args or [])
        if no_sandbox and "--no-sandbox" not in flags:
            flags.insert(0, "--no-sandbox")
        argv = [str(target)] + flags + ["%U"]
        icon_path, desktop_path, changes = _prepare_assets(stage, root, meta, app_id, argv)
        _check_target(desktop_path, previous, "desktop_file")
        if icon_path != "application-x-executable":
            _check_target(Path(icon_path), previous, "icon_path")
        changes += _obsolete_assets(previous, manifest, desktop_path, icon_path)
        app = InstalledApp(app_id, meta["Name"], "appimage", str(target), str(desktop_path), icon_path,
                           str(target.parent), launch_argv=_launch_argv(argv), owns_executable=move_to_apps,
                           terminal=meta.get("Terminal", "false").lower() == "true")
        manifest["apps"][app_id] = app.__dict__
        if move_to_apps:
            changes.insert(0, (staged_image, target))
        original_mode = src_path.stat().st_mode
        try:
            if not move_to_apps:
                src_path.chmod(original_mode | 0o755)
            _replace_paths(changes, manifest)
        except Exception:
            if not move_to_apps:
                src_path.chmod(original_mode)
            raise
    if move_to_apps and src_path != target:
        try:
            src_path.unlink()
        except OSError as exc:
            log_cb(f"Installed successfully; the original file was kept: {exc}")
    _refresh_desktop_caches()
    log_cb(f"Installed '{app.name}' to app menu.")
    return app


def _package_path(root: Path, value: str) -> Optional[Path]:
    """Resolve package absolute symlinks against the extracted root, never the host /."""
    pending = list(Path(value.lstrip("/")).parts)
    parts = []
    links = 0
    while pending:
        piece = pending.pop(0)
        if piece in ("", "."):
            continue
        if piece == "..":
            if not parts:
                return None
            parts.pop()
            continue
        candidate = root.joinpath(*parts, piece)
        if candidate.is_symlink():
            links += 1
            if links > 40:
                return None
            target = os.readlink(candidate)
            if target.startswith("/"):
                parts = []
            pending = list(Path(target).parts[1:] if target.startswith("/") else Path(target).parts) + pending
        else:
            parts.append(piece)
    result = root.joinpath(*parts)
    return result if result.exists() else None


def _deb_command(root: Path, target: Path, meta: dict, no_sandbox: bool) -> tuple[list[str], str, str]:
    argv = _split_exec(meta["Exec"])
    index = _command_index(argv) if argv else 0
    executable = None
    if argv:
        command = argv[index]
        locations = [command] if "/" in command else [f"usr/bin/{command}", f"usr/local/bin/{command}", f"bin/{command}"]
        executable = next((candidate for value in locations if (candidate := _package_path(root, value))
                           and candidate.is_file() and os.access(candidate, os.X_OK)), None)
    if executable is None:
        candidates = sorted({p.resolve() for pattern in ("opt/*/*", "usr/bin/*", "usr/local/bin/*")
                             for p in root.glob(pattern) if p.is_file() and os.access(p, os.X_OK)
                             and not p.suffix and p.resolve().is_relative_to(root.resolve())})
        if argv or len(candidates) != 1:
            raise RuntimeError("Could not locate the desktop entry executable inside .deb package. This package may require a system installation.")
        executable = candidates[0]
        argv = [str(executable)]
    final_exec = str(target / executable.relative_to(root))
    argv[index] = final_exec
    for offset, arg in enumerate(argv):
        if offset == index:
            continue
        prefix, separator, value = arg.partition("=")
        path_value = value if separator else arg
        if path_value.startswith("/"):
            mapped = _package_path(root, path_value)
            if mapped is not None:
                argv[offset] = (prefix + "=" if separator else "") + str(target / mapped.relative_to(root))
    if no_sandbox and "--no-sandbox" not in argv:
        argv.insert(index + 1, "--no-sandbox")
    working_dir = ""
    if meta.get("Path"):
        path = _package_path(root, meta["Path"])
        if path and path.is_dir():
            working_dir = str(target / path.relative_to(root))
    return argv, final_exec, working_dir


def install_deb_local(deb_path: Path, no_sandbox: bool = False,
                      extra_args: Optional[list[str]] = None,
                      log_cb: Callable[[str], None] = print) -> InstalledApp:
    deb_path = Path(deb_path).resolve()
    if not deb_path.is_file():
        raise FileNotFoundError(f"File not found: {deb_path}")
    if not shutil.which("dpkg-deb"):
        raise RuntimeError("dpkg-deb is required to extract .deb packages.")
    manifest = _load_manifest()
    LOCAL_APPS_DIR.mkdir(parents=True, exist_ok=True)
    DESKTOP_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".appforge-stage-", dir=LOCAL_APPS_DIR) as tmp:
        stage = Path(tmp)
        extracted = stage / "package"
        log_cb("Extracting .deb package...")
        result = _run(["dpkg-deb", "-x", str(deb_path), str(extracted)])
        if result.returncode != 0:
            raise RuntimeError(f"dpkg-deb failed:\n{result.stdout}")
        meta = _parse_desktop_metadata(extracted, deb_path.stem.split("-")[0])
        slug = _slugify(meta["Name"])
        app_id = f"deb-{slug}"
        previous = _existing_app(manifest, app_id, meta["Name"])
        target = LOCAL_APPS_DIR / slug
        _check_target(target, previous, "install_dir")
        argv, executable, working_dir = _deb_command(extracted, target, meta, no_sandbox)
        if extra_args:
            insert_at = next((i for i, tok in enumerate(argv) if tok.startswith("%")), len(argv))
            for tok in reversed(extra_args):
                if tok not in argv:
                    argv.insert(insert_at, tok)
        icon_path, desktop_path, changes = _prepare_assets(stage, extracted, meta, app_id, argv, working_dir)
        _check_target(desktop_path, previous, "desktop_file")
        if icon_path != "application-x-executable":
            _check_target(Path(icon_path), previous, "icon_path")
        changes += _obsolete_assets(previous, manifest, desktop_path, icon_path)
        app = InstalledApp(app_id, meta["Name"], "deb-local", executable, str(desktop_path), icon_path,
                           str(target), launch_argv=_launch_argv(argv, meta["Name"], icon_path, str(desktop_path)),
                           working_dir=working_dir, terminal=meta.get("Terminal", "false").lower() == "true")
        manifest["apps"][app_id] = app.__dict__
        _replace_paths([(extracted, target)] + changes, manifest)
    _refresh_desktop_caches()
    log_cb(f"Installed '{app.name}' locally to {target}.")
    return app


def convert_deb_to_rpm(
    deb_path: Path,
    output_dir: Optional[Path] = None,
    log_cb: Callable[[str], None] = print,
) -> Path:
    deb_path = Path(deb_path).resolve()
    if not deb_path.is_file():
        raise FileNotFoundError(f"File not found: {deb_path}")
    if not shutil.which("alien") or not shutil.which("rpmbuild"):
        raise RuntimeError("Both 'alien' and 'rpmbuild' are required for .deb -> .rpm conversion.")

    out_dir = (Path(output_dir) if output_dir is not None else HOME / "Downloads").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    system_dirs = {
        '%dir "/"',
        '%dir "/usr/"',
        '%dir "/usr/bin/"',
        '%dir "/usr/lib/"',
        '%dir "/usr/lib64/"',
        '%dir "/usr/share/"',
        '%dir "/usr/share/icons/"',
        '%dir "/usr/share/icons/hicolor/"',
        '%dir "/usr/share/icons/hicolor/512x512/"',
        '%dir "/usr/share/icons/hicolor/512x512/apps/"',
        '%dir "/usr/share/applications/"',
        '%dir "/usr/share/doc/"',
        '%dir "/opt/"',
    }

    with tempfile.TemporaryDirectory(prefix="appforge-rpm-") as tmp:
        tmp_path = Path(tmp)
        rpm_top = tmp_path / "rpmbuild"
        rpm_output = tmp_path / "rpms"
        for name in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS"):
            (rpm_top / name).mkdir(parents=True, exist_ok=True)
        rpm_output.mkdir()
        log_cb("Generating RPM build tree with alien...")
        res = _run(["alien", "-r", "-g", "-c", str(deb_path)], cwd=tmp_path)
        if res.returncode != 0:
            raise RuntimeError(f"alien failed:\n{res.stdout}")

        specs = list(tmp_path.glob("*/*.spec"))
        if not specs:
            raise RuntimeError("No .spec file generated by alien.")
        spec_path = specs[0]
        build_root = spec_path.parent

        log_cb("Patching .spec to avoid Fedora filesystem conflicts...")
        lines = spec_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        patched: list[str] = [f"%define _topdir {rpm_top}\n", f"%define _rpmdir {rpm_output}\n",
                              f"%define _srcrpmdir {rpm_top / 'SRPMS'}\n"]
        for line in lines:
            st = line.strip()
            if re.match(r"^%(?:define|global)\s+_(?:topdir|rpmdir|srcrpmdir)\s", st):
                continue
            if st == "Summary:":
                patched.append(f"Summary: {deb_path.stem}\n")
                continue
            if st in system_dirs:
                continue
            patched.append(line)
            if st == "%files":
                patched.append("%defattr(-,root,root,-)\n")
        spec_path.write_text("".join(patched), encoding="utf-8")

        log_cb("Building .rpm with rpmbuild (this may take a minute)...")
        res = _run(["rpmbuild", "-bb", "--define", f"_topdir {rpm_top}",
                    "--define", f"_rpmdir {rpm_output}", f"--buildroot={build_root}", str(spec_path)], cwd=build_root)
        if res.returncode != 0:
            raise RuntimeError(f"rpmbuild failed:\n{res.stdout}")

        rpms = sorted(rpm_output.rglob("*.rpm"))
        if not rpms:
            raise RuntimeError("rpmbuild succeeded but no .rpm file was found.")
        if len(rpms) > 1:
            raise RuntimeError("Conversion produced multiple RPM packages; no arbitrary package was selected.")

        dest_rpm = out_dir / rpms[0].name
        shutil.move(str(rpms[0]), str(dest_rpm))
        log_cb(f"Created RPM: {dest_rpm}")
        return dest_rpm


def install_rpm_with_pkexec(rpm_path: Path, log_cb: Callable[[str], None] = print) -> None:
    if not shutil.which("dnf") or not shutil.which("pkexec"):
        raise RuntimeError("dnf and pkexec are required for RPM installation.")
    log_cb(f"Installing {rpm_path.name} with dependency resolution via pkexec...")
    result = _run(["pkexec", "dnf", "install", "-y", str(rpm_path)])
    if result.returncode != 0:
        raise RuntimeError(result.stdout or "RPM installation cancelled or failed.")
    log_cb(result.stdout.strip() or "RPM installed successfully.")


def list_installed_apps() -> list[InstalledApp]:
    manifest = _load_manifest()
    apps = []
    seen = set()
    for app_id, info in manifest["apps"].items():
        app = _record(info, app_id)
        if app is None or not Path(app.desktop_file).is_file():
            continue
        apps.append(app)
        seen.add(str(Path(app.desktop_file).resolve()))
    if DESKTOP_DIR.is_dir():
        for desktop in sorted(DESKTOP_DIR.glob("*.desktop")):
            if str(desktop.resolve()) in seen:
                continue
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(desktop, encoding="utf-8")
                if not cp.has_section("Desktop Entry"):
                    continue
                section = cp["Desktop Entry"]
                argv = _split_exec(section.get("Exec", ""))
                if not argv:
                    continue
                executable = argv[_command_index(argv)]
                if not executable.lower().endswith(".appimage"):
                    continue
                name = section.get("Name", desktop.stem)
                icon = section.get("Icon", "application-x-executable")
                apps.append(InstalledApp(f"discovered-{desktop.stem}", name, "appimage", executable,
                                         str(desktop), icon, str(Path(executable).parent), managed=False,
                                         launch_argv=_launch_argv(argv, name, icon, str(desktop)), owns_executable=False,
                                         working_dir=section.get("Path", ""), terminal=section.getboolean("Terminal", False)))
            except (OSError, UnicodeError, ValueError, IndexError, RuntimeError, configparser.Error):
                continue
    return sorted(apps, key=lambda app: (app.name.casefold(), app.id))


def _owned_direct_child(path: Path, root: Path) -> bool:
    return path.is_absolute() and path.parent == root and path.parent.resolve() == root.resolve()


def _owned_icon(path: Path) -> bool:
    return (path.is_absolute() and path.name.startswith("appforge-") and not path.is_symlink()
            and path.resolve().is_relative_to(ICON_BASE_DIR.resolve())
            and path.parent in (ICON_BASE_DIR / "scalable/apps", ICON_BASE_DIR / "512x512/apps"))


def uninstall_app(app: InstalledApp) -> None:
    manifest = _load_manifest()
    removals = []
    if not app.managed:
        desktop = Path(app.desktop_file)
        if not _owned_direct_child(desktop, DESKTOP_DIR):
            raise RuntimeError("Refusing to remove a launcher outside the user applications directory.")
        if desktop.is_file() or desktop.is_symlink():
            removals.append((None, desktop))
        _replace_paths(removals)
        _refresh_desktop_caches()
        return
    saved = _record(manifest["apps"].get(app.id), app.id)
    if saved is None:
        raise RuntimeError("This application is not recorded as managed by AppForge.")
    desktop = Path(saved.desktop_file)
    if _owned_direct_child(desktop, DESKTOP_DIR) and desktop.name.startswith("appforge-"):
        if desktop.is_file() or desktop.is_symlink():
            removals.append((None, desktop))
    icon = Path(saved.icon_path)
    shared_icons = {info.get("icon_path") for key, info in manifest["apps"].items()
                    if key != app.id and isinstance(info, dict)}
    if _owned_icon(icon) and saved.icon_path not in shared_icons and icon.is_file():
        removals.append((None, icon))
    if saved.kind == "appimage" and saved.owns_executable:
        executable = Path(saved.exec_path)
        shared_execs = {info.get("exec_path") for key, info in manifest["apps"].items()
                        if key != app.id and isinstance(info, dict)}
        if (_owned_direct_child(executable, APPS_DIR) and executable.suffix.lower() == ".appimage"
                and saved.exec_path not in shared_execs and (executable.is_file() or executable.is_symlink())):
            removals.append((None, executable))
    elif saved.kind == "deb-local":
        directory = Path(saved.install_dir)
        if _owned_direct_child(directory, LOCAL_APPS_DIR) and directory.is_dir() and not directory.is_symlink():
            removals.append((None, directory))
    del manifest["apps"][saved.id]
    _replace_paths(removals, manifest)
    _refresh_desktop_caches()


def refresh_desktop_caches() -> None:
    """Public helper to rebuild desktop-entry and icon caches."""
    _refresh_desktop_caches()


def is_app_healthy(app: InstalledApp) -> bool:
    """Return True if the app's executable and desktop entry both exist."""
    exec_ok = bool(app.exec_path) and Path(app.exec_path).exists()
    desktop_ok = not app.desktop_file or Path(app.desktop_file).is_file()
    return exec_ok and desktop_ok


def inspect_package(path: Path) -> dict:
    """Fast read-only inspection for .AppImage, .deb, and .rpm packages."""
    path = Path(path).expanduser().resolve()
    suffix = path.suffix.lower()
    size = path.stat().st_size if path.is_file() else 0
    info = {
        "kind": suffix.lstrip("."),
        "name": path.stem,
        "version": "",
        "arch": "",
        "summary": "",
        "size": size,
    }
    if suffix == ".deb" and shutil.which("dpkg-deb"):
        fmt = "${Package}\t${Version}\t${Architecture}\t${Description}"
        res = _run(["dpkg-deb", "--show", f"--showformat={fmt}", str(path)])
        if res.returncode == 0 and res.stdout.strip():
            parts = res.stdout.strip().split("\t", 3)
            if len(parts) >= 1 and parts[0]:
                info["name"] = parts[0].strip()
            if len(parts) >= 2 and parts[1]:
                info["version"] = parts[1].strip()
            if len(parts) >= 3 and parts[2]:
                info["arch"] = parts[2].strip()
            if len(parts) >= 4 and parts[3]:
                info["summary"] = parts[3].splitlines()[0].strip()
    elif suffix == ".rpm" and shutil.which("rpm"):
        res = _run(["rpm", "-qp", "--queryformat", "%{NAME}\t%{VERSION}-%{RELEASE}\t%{ARCH}\t%{SUMMARY}", str(path)])
        if res.returncode == 0 and res.stdout.strip():
            parts = res.stdout.strip().split("\t", 3)
            if len(parts) >= 1 and parts[0]:
                info["name"] = parts[0].strip()
            if len(parts) >= 2 and parts[1]:
                info["version"] = parts[1].strip()
            if len(parts) >= 3 and parts[2]:
                info["arch"] = parts[2].strip()
            if len(parts) >= 4 and parts[3]:
                info["summary"] = parts[3].splitlines()[0].strip()
    elif suffix == ".appimage":
        raw_stem = re.sub(r"[-_]?(x86_64|amd64|arm64|aarch64|linux|umhtph|[0-9]+\.[0-9]+.*)$", "", path.stem, flags=re.I)
        info["name"] = raw_stem.strip("-_") or path.stem
        ver_match = re.search(r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)", path.stem)
        if ver_match:
            info["version"] = ver_match.group(1)
        info["arch"] = "x86_64" if re.search(r"(x86_64|amd64)", path.stem, re.I) else ""
        info["summary"] = "Portable Linux AppImage bundle"
    return info


def update_app_shortcut(
    app: InstalledApp,
    new_name: str,
    extra_flags: str = "",
    custom_icon: Optional[Path] = None,
) -> InstalledApp:
    """Update display name, launch flags, or icon for a managed AppForge application."""
    if not app.managed:
        raise RuntimeError("Only applications managed by AppForge can be edited.")
    new_name = new_name.strip()
    if not new_name:
        raise ValueError("Application name cannot be empty.")
    manifest = _load_manifest()
    saved = _record(manifest["apps"].get(app.id), app.id)
    if saved is None:
        raise RuntimeError("Application record not found in AppForge manifest.")
    desktop = Path(saved.desktop_file)
    if not desktop.is_file():
        raise FileNotFoundError(f"Desktop entry is missing: {desktop}")

    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str  # preserve case of desktop keys
    cp.read(desktop, encoding="utf-8")
    if not cp.has_section("Desktop Entry"):
        raise RuntimeError("Invalid desktop entry file.")

    section = cp["Desktop Entry"]
    section["Name"] = new_name

    parsed_flags = shlex.split(extra_flags) if extra_flags.strip() else []
    argv = [saved.exec_path] + parsed_flags + ["%U"]
    section["Exec"] = _exec_text(argv)

    icon_path = saved.icon_path
    if custom_icon is not None:
        custom_icon = Path(custom_icon).expanduser().resolve()
        if not custom_icon.is_file():
            raise FileNotFoundError(f"Icon file not found: {custom_icon}")
        icon_path = _install_icon(custom_icon, _slugify(saved.id))
        section["Icon"] = icon_path

    lines = ["[Desktop Entry]"]
    for key, val in section.items():
        lines.append(f"{key}={val}")
    desktop.write_text("\n".join(lines) + "\n", encoding="utf-8")

    updated = InstalledApp(
        id=saved.id,
        name=new_name,
        kind=saved.kind,
        exec_path=saved.exec_path,
        desktop_file=saved.desktop_file,
        icon_path=icon_path,
        install_dir=saved.install_dir,
        managed=True,
        launch_argv=_launch_argv(argv, new_name, icon_path, saved.desktop_file),
        owns_executable=saved.owns_executable,
        working_dir=saved.working_dir,
        terminal=saved.terminal,
    )
    manifest["apps"][saved.id] = updated.__dict__
    _save_manifest(manifest)
    _refresh_desktop_caches()
    return updated


def get_system_diagnostics() -> list[dict]:
    """Return status checks for Fedora package integration capabilities."""
    fuse_ok = has_fuse2()
    dpkg_ok = bool(shutil.which("dpkg-deb"))
    alien_ok = bool(shutil.which("alien")) and bool(shutil.which("rpmbuild"))
    dnf_ok = bool(shutil.which("dnf")) and bool(shutil.which("pkexec"))
    cache_ok = bool(shutil.which("update-desktop-database")) and bool(shutil.which("gtk-update-icon-cache"))
    return [
        {
            "id": "fuse2",
            "title": "AppImage Runtime (FUSE 2)",
            "ok": fuse_ok,
            "status": "Installed (libfuse.so.2)" if fuse_ok else "Missing — older AppImages may not start",
            "action": "install-fuse" if not fuse_ok else "",
        },
        {
            "id": "dpkg",
            "title": "Local Debian Extraction (dpkg-deb)",
            "ok": dpkg_ok,
            "status": "Available — zero-sudo .deb extraction ready" if dpkg_ok else "Missing dpkg package",
            "action": "",
        },
        {
            "id": "dnf",
            "title": "Native Fedora RPM Installer (dnf + pkexec)",
            "ok": dnf_ok,
            "status": "Available — system .rpm installation ready" if dnf_ok else "pkexec or dnf unavailable",
            "action": "",
        },
        {
            "id": "alien",
            "title": "Debian to RPM Converter (alien + rpmbuild)",
            "ok": alien_ok,
            "status": "Available — .deb to .rpm conversion ready" if alien_ok else "Optional (install alien & rpm-build to enable)",
            "action": "",
        },
        {
            "id": "caches",
            "title": "GNOME Desktop and Icon Cache Tools",
            "ok": cache_ok,
            "status": "Available" if cache_ok else "Optional cache tools not found",
            "action": "rebuild-caches",
        },
    ]
