#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  exec cat <<'EOF'
passbench installer

  ./install.sh [install] [--prefix DIR] [--force] [--no-completions]
  ./install.sh status [--prefix DIR]
  ./install.sh uninstall [--prefix DIR]
  ./install.sh --uninstall [--prefix DIR]

Installs for your user. No sudo, package downloads, or network requests.
If a path already belongs to something else, it stops. --force backs it up.
EOF
fi

if [[ "${1:-}" == "--uninstall" ]]; then
  shift
  set -- uninstall "$@"
fi

python_bin=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    python_bin="$(command -v "$candidate")"
    break
  fi
done

if [[ -z "$python_bin" ]]; then
  system="$(uname -s)"
  distro="unknown"
  if [[ -r /etc/os-release ]]; then
    distro="$(awk -F= '$1 == "ID" { gsub(/"/, "", $2); print $2 }' /etc/os-release)"
  fi
  case "$system:$distro" in
    Darwin:*) hint='brew install python' ;;
    Linux:arch|Linux:endeavouros|Linux:manjaro) hint='sudo pacman -S python' ;;
    Linux:debian|Linux:ubuntu|Linux:linuxmint|Linux:pop) hint='sudo apt install python3' ;;
    Linux:fedora|Linux:rhel|Linux:centos) hint='sudo dnf install python3' ;;
    Linux:opensuse*|Linux:sles) hint='sudo zypper install python3' ;;
    Linux:alpine) hint='sudo apk add python3' ;;
    *) hint='install Python 3.10 or newer' ;;
  esac
  printf 'passbench needs Python 3.10+. Suggested command for %s: %s\n' "$distro" "$hint" >&2
  if [[ ! -t 0 && ! -r /dev/tty ]]; then
    exit 1
  fi
  printf 'run it now? [y/N] ' >&2
  if [[ -t 0 ]]; then read -r answer; else read -r answer </dev/tty; fi
  if [[ ! "$answer" =~ ^[Yy]$ ]]; then
    printf 'install Python 3.10+ and try again.\n' >&2
    exit 1
  fi
  case "$system:$distro" in
    Darwin:*) command -v brew >/dev/null 2>&1 || { printf 'Homebrew is required for this step.\n' >&2; exit 1; }; brew install python ;;
    Linux:arch|Linux:endeavouros|Linux:manjaro) sudo pacman -S --needed python ;;
    Linux:debian|Linux:ubuntu|Linux:linuxmint|Linux:pop) sudo apt-get update && sudo apt-get install -y python3 ;;
    Linux:fedora|Linux:rhel|Linux:centos) sudo dnf install -y python3 ;;
    Linux:opensuse*|Linux:sles) sudo zypper install -y python3 ;;
    Linux:alpine) sudo apk add python3 ;;
    *) printf 'No safe automatic package command for this distro.\n' >&2; exit 1 ;;
  esac
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
      python_bin="$(command -v "$candidate")"
      break
    fi
  done
  if [[ -z "$python_bin" ]]; then
    printf 'Python 3.10+ still was not found. Restart your shell and retry.\n' >&2
    exit 1
  fi
fi

exec "$python_bin" "$root/install.py" "$@"
