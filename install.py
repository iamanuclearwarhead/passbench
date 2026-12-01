#!/usr/bin/env python3
"""A no-network, user-local installer for Passbench."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shlex
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "src" / "passbench"
sys.path.insert(0, str(ROOT / "src"))
from passbench import __version__

MARKER = "PASSBENCH_INSTALLER_MANAGED"


def say(message: str, kind: str = "ok") -> None:
    colors = {"ok": "\033[32m", "step": "\033[36m", "warn": "\033[33m", "bad": "\033[31m"}
    tty_color = sys.stdout.isatty() and os.environ.get("TERM") != "dumb" and "NO_COLOR" not in os.environ
    color = colors.get(kind, "") if tty_color else ""
    reset = "\033[0m" if color else ""
    unicode = "UTF" in (sys.stdout.encoding or "ASCII").upper()
    marks = {"ok": "✓", "step": "•", "warn": "!", "bad": "×"} if unicode else {"ok": "+", "step": "*", "warn": "!", "bad": "x"}
    mark = marks.get(kind, "-")
    print(f" {color}{mark}{reset} {message}")


def distro() -> tuple[str, str]:
    system = platform.system()
    if system == "Darwin":
        return "macOS", "Homebrew" if shutil.which("brew") else "Homebrew (optional)"
    if system != "Linux":
        return system or "unknown OS", "unknown package manager"
    fields: dict[str, str] = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator:
                fields[key] = value.strip().strip('"').lower()
    except OSError:
        pass
    ids = [fields.get("ID", ""), *fields.get("ID_LIKE", "").split()]
    labels = {
        "arch": ("Arch Linux", "pacman"), "endeavouros": ("EndeavourOS", "pacman"),
        "manjaro": ("Manjaro", "pacman"), "debian": ("Debian", "apt"),
        "ubuntu": ("Ubuntu", "apt"), "linuxmint": ("Linux Mint", "apt"),
        "pop": ("Pop!_OS", "apt"), "fedora": ("Fedora", "dnf"),
        "rhel": ("RHEL", "dnf"), "centos": ("CentOS", "dnf"),
        "opensuse-tumbleweed": ("openSUSE Tumbleweed", "zypper"),
        "opensuse-leap": ("openSUSE Leap", "zypper"), "sles": ("SUSE Linux", "zypper"),
        "alpine": ("Alpine Linux", "apk"),
    }
    for item in ids:
        if item in labels:
            return labels[item]
    managers = [("pacman", "pacman"), ("apt-get", "apt"), ("dnf", "dnf"),
                ("zypper", "zypper"), ("apk", "apk")]
    manager = next((label for command, label in managers if shutil.which(command)), "unknown package manager")
    return fields.get("NAME", "Linux"), manager


def paths(prefix: Path | None) -> tuple[Path, Path, Path]:
    home = Path.home()
    if prefix is not None:
        base = prefix.expanduser().resolve()
        return base / "bin", base / "share" / "passbench", base
    data_home = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")).expanduser().resolve()
    return home / ".local/bin", data_home / "passbench", home / ".local"


def source_digest() -> str:
    digest = hashlib.sha256()
    for file in sorted(SOURCE.glob("*.py")):
        digest.update(file.name.encode())
        digest.update(file.read_bytes())
    return digest.hexdigest()[:12]


def read_manifest(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"files": {}, "releases": []}
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Can't read installer record {path}: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("files"), dict) or not isinstance(value.get("releases"), list):
        raise ValueError(f"Installer record is malformed: {path}")  # noqa: TRY004
    if (any(not isinstance(key, str) or not isinstance(digest, str) or len(digest) != 64
            for key, digest in value["files"].items()) or
            any(not isinstance(release, str) for release in value["releases"])):
        raise ValueError(f"Installer record is malformed: {path}")
    return value


def sha256(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def atomic_write(path: Path, content: bytes, mode: int) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name, dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = path.with_name(path.name + ".backup-" + stamp)
    suffix = 1
    while target.exists() or target.is_symlink():
        target = path.with_name(path.name + f".backup-{stamp}-{suffix}")
        suffix += 1
    os.replace(path, target)
    return target


def desired_files(bin_dir: Path, data_dir: Path, app_dir: Path, no_completions: bool) -> dict[Path, tuple[bytes, int]]:
    code = (
        f"import sys; sys.path.insert(0, {str(app_dir)!r}); "
        "from passbench.cli import main; raise SystemExit(main())"
    )
    launcher = ("#!/bin/sh\n# " + MARKER + "\nexec " + shlex.quote(sys.executable) +
                " -c " + shlex.quote(code) + " \"$@\"\n").encode()
    files: dict[Path, tuple[bytes, int]] = {bin_dir / "passbench": (launcher, 0o755)}
    if no_completions:
        return files
    xdg_data = data_dir.parent
    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")).expanduser().resolve()
    assets = {
        xdg_data / "bash-completion/completions/passbench": ROOT / "completions/passbench.bash",
        xdg_config / "fish/completions/passbench.fish": ROOT / "completions/passbench.fish",
        xdg_data / "zsh/site-functions/_passbench": ROOT / "completions/passbench.zsh",
        xdg_data / "man/man1/passbench.1": ROOT / "man/passbench.1",
    }
    files.update({target: (source.read_bytes(), 0o644) for target, source in assets.items()})
    return files


def install(args: argparse.Namespace) -> int:
    bin_dir, data_dir, prefix = paths(args.prefix)
    releases_dir = data_dir / "versions"
    record = data_dir / "install.json"
    manifest = read_manifest(record)
    distro_name, manager = distro()
    say(f"detected {distro_name} · {manager}")
    say("checking Python and install paths", "step")
    print("  no extra packages, sudo, or network needed")

    release_id = f"{__version__}-{source_digest()}"
    app_dir = releases_dir / release_id
    marker = app_dir / ".passbench-managed"
    release_managed = (not app_dir.is_symlink() and marker.is_file() and
                       marker.read_text(encoding="utf-8") == release_id)
    if app_dir.exists() and not release_managed and not args.force:
        raise RuntimeError(f"Install path already exists and isn't managed by Passbench: {app_dir}")
    files = desired_files(bin_dir, data_dir, app_dir, args.no_completions)
    recorded_files = manifest["files"]
    conflicts = []
    for target, (content, _mode) in files.items():
        current_hash = sha256(target)
        if ((current_hash is None and (target.exists() or target.is_symlink())) or
                (current_hash is not None and current_hash != hashlib.sha256(content).hexdigest()
                 and recorded_files.get(str(target)) != current_hash)):
            conflicts.append(target)
    if conflicts and not args.force:
        listing = "\n  ".join(str(path) for path in conflicts)
        raise RuntimeError("These paths already contain files Passbench doesn't own:\n  " + listing +
                           "\nNothing was changed. Re-run with --force to back them up first.")

    releases_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if app_dir.exists() and not release_managed:
        say(f"backed up existing app directory to {backup(app_dir)}", "warn")
    if not release_managed:
        staging = Path(tempfile.mkdtemp(prefix=".install-", dir=releases_dir))
        try:
            shutil.copytree(SOURCE, staging / "passbench", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            (staging / ".passbench-managed").write_text(release_id, encoding="utf-8")
            try:
                staging.replace(app_dir)
            except FileExistsError:
                raise RuntimeError(f"Install path appeared during installation: {app_dir}")
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
    releases = list(dict.fromkeys([*manifest["releases"], str(app_dir)]))
    installed_hashes = dict(recorded_files)
    for target, (content, mode) in files.items():
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        old_hash = sha256(target)
        new_hash = hashlib.sha256(content).hexdigest()
        if old_hash is not None and old_hash != new_hash and recorded_files.get(str(target)) != old_hash:
            saved = backup(target)
            say(f"backed up existing file to {saved}", "warn")
        if old_hash != new_hash:
            atomic_write(target, content, mode)
        else:
            target.chmod(mode)
        installed_hashes[str(target)] = new_hash
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = {"version": __version__, "prefix": str(prefix), "data_dir": str(data_dir),
               "files": installed_hashes, "releases": releases}
    atomic_write(record, json.dumps(payload, indent=2).encode() + b"\n", 0o600)
    say(f"installed passbench {__version__} to {bin_dir / 'passbench'}")
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    if str(bin_dir) not in path_entries:
        say(f"add {bin_dir} to PATH to run `passbench` from anywhere", "warn")
    say(f"try: {bin_dir / 'passbench'} setup", "step")
    if not args.no_completions:
        say("bash, fish, zsh completions and the man page are installed")
        print(f"  zsh may need: fpath+=({data_dir.parent / 'zsh/site-functions'}) before compinit")
        print(f"  man may need: export MANPATH={data_dir.parent / 'man'}:$MANPATH")
    return 0


def status(args: argparse.Namespace) -> int:
    bin_dir, data_dir, _prefix = paths(args.prefix)
    name, manager = distro()
    record = read_manifest(data_dir / "install.json")
    say(f"system: {name} · {manager}", "step")
    launcher = bin_dir / "passbench"
    if not record["files"] or not launcher.exists():
        print("Passbench is not installed here.")
        return 1
    print(f"  launcher: {launcher}\n  app files: {data_dir}\n  version: {record.get('version', 'unknown')}")
    changed = [path for path, digest in record["files"].items() if sha256(Path(path)) != digest]
    if changed:
        print("Changed or missing managed files:")
        for path in changed:
            print(f"  {path}")
        return 2
    say("managed files look good")
    return 0


def uninstall(args: argparse.Namespace) -> int:
    bin_dir, data_dir, prefix = paths(args.prefix)
    record_path = data_dir / "install.json"
    manifest = read_manifest(record_path)
    if not manifest["files"] and not manifest["releases"]:
        print("Passbench isn't installed here.")
        return 0
    if manifest.get("prefix") != str(prefix) or manifest.get("data_dir") != str(data_dir):
        raise RuntimeError("This install uses different XDG paths or --prefix. Use the same values you installed with.")
    xdg_data = data_dir.parent
    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")).expanduser().resolve()
    allowed = {bin_dir / "passbench", xdg_data / "bash-completion/completions/passbench",
               xdg_config / "fish/completions/passbench.fish", xdg_data / "zsh/site-functions/_passbench",
               xdg_data / "man/man1/passbench.1"}
    paths_recorded = {Path(path) for path in manifest["files"]}
    if not paths_recorded.issubset(allowed):
        raise RuntimeError("Installer record contains an unexpected path; nothing was removed.")
    for raw_path, expected_hash in manifest["files"].items():
        path = Path(raw_path)
        if sha256(path) == expected_hash:
            path.unlink()
            say(f"removed {path}")
        elif path.exists() or path.is_symlink():
            say(f"kept changed file: {path}", "warn")
    releases_root = (data_dir / "versions").resolve()
    for raw_path in manifest["releases"]:
        path = Path(raw_path)
        try:
            path.resolve().relative_to(releases_root)
        except ValueError:
            print(f"Kept path outside Passbench releases: {path}")
            continue
        marker = path / ".passbench-managed"
        if (path.is_dir() and not path.is_symlink() and marker.is_file()
                and marker.read_text(encoding="utf-8") == path.name):
            shutil.rmtree(path)
            say(f"removed {path}")
    record_path.unlink(missing_ok=True)
    say("passbench files removed; profiles and stats are untouched")
    return 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Install or remove Passbench for your user.")
    result.add_argument("action", choices=("install", "status", "uninstall"), nargs="?", default="install")
    result.add_argument("--prefix", type=Path, help="use DIR instead of ~/.local and XDG data paths")
    result.add_argument("--force", action="store_true", help="back up conflicting files before replacing them")
    result.add_argument("--no-completions", action="store_true", help="install only the app and launcher")
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        if args.action == "status":
            return status(args)
        if args.action == "uninstall":
            return uninstall(args)
        return install(args)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"passbench installer: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
