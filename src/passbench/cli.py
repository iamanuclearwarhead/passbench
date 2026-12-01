from __future__ import annotations

import argparse
import csv
import getpass
import json
import math
import os
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from . import __version__
from .core import new_verifier, result, summarize, verify
from .store import config_path, load, save, save_text, stats_path
from .ui import Palette, SessionTimeout, read_attempt, sparkline, width

DEFAULT_CONFIG = {"schema": 1, "theme": "auto", "active_profile": "default", "profiles": {}}
DEFAULT_STATS = {"schema": 1, "attempts": 0, "verified": 0, "accepted": []}


def config() -> dict:
    value = load(config_path(), DEFAULT_CONFIG)
    if (value.get("schema") != 1 or not isinstance(value.get("profiles"), dict) or
            value.get("theme", "auto") not in {"auto", "amber", "mono", "ascii"} or
            not isinstance(value.get("active_profile", "default"), str)):
        raise ValueError("Unsupported or malformed configuration. Back it up, then use `passbench setup` to create a new profile.")
    for name, item in value["profiles"].items():
        if (not isinstance(name, str) or not 1 <= len(name) <= 40 or
                any(not ch.isprintable() or unicodedata.category(ch).startswith("C") for ch in name) or
                not isinstance(item, dict)):
            raise ValueError("Malformed profile entry in configuration.")
        try:
            salt = bytes.fromhex(item["salt"])
            digest = bytes.fromhex(item["verifier"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Malformed verifier for profile {name!r}.") from exc
        if len(salt) != 32 or len(digest) != 64:
            raise ValueError(f"Malformed verifier for profile {name!r}.")
    return value


def stats() -> dict:
    value = load(stats_path(), DEFAULT_STATS)
    if value.get("schema") != 1 or not isinstance(value.get("accepted"), list):
        raise ValueError("Statistics file has an unsupported format. Keep a copy, then use `passbench reset`.")
    value.setdefault("verified", len(value["accepted"]))
    attempts, verified = value.get("attempts"), value["verified"]
    if (not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 0 or
            not isinstance(verified, int) or isinstance(verified, bool) or
            not 0 <= len(value["accepted"]) <= verified <= attempts):
        raise ValueError("Statistics totals are inconsistent.")
    required = {"timestamp", "elapsed", "characters", "wpm", "cps", "corrections", "profile"}
    for row in value["accepted"]:
        if not isinstance(row, dict) or not required.issubset(row):
            raise ValueError("Statistics contain a malformed history entry.")
        if (not isinstance(row["profile"], str) or not row["profile"] or
                any(not ch.isprintable() or unicodedata.category(ch).startswith("C") for ch in row["profile"])):
            raise ValueError("Statistics contain a malformed profile label.")
        for field in ("timestamp", "elapsed", "wpm", "cps"):
            if not isinstance(row[field], (int, float)) or not math.isfinite(row[field]):
                raise ValueError("Statistics contain an invalid measurement.")
        if row["elapsed"] <= 0 or row["wpm"] < 0 or row["cps"] < 0:
            raise ValueError("Statistics contain an invalid measurement.")
        if (not isinstance(row["characters"], int) or row["characters"] < 1 or
                not isinstance(row["corrections"], int) or row["corrections"] < 0):
            raise ValueError("Statistics contain invalid counters.")
    return value


def setup(args: argparse.Namespace) -> None:
    cfg = config()
    name = args.name or input("Profile name [default]: ").strip() or "default"
    if (not name or len(name) > 40 or
            any(not c.isprintable() or unicodedata.category(c).startswith("C") for c in name)):
        raise ValueError("Profile name must be 1–40 printable characters.")
    print("Use a dedicated practice phrase, never a real account password.")
    first = getpass.getpass("Practice phrase: ")
    if len(first) < 2:
        raise ValueError("Phrase must contain at least two characters.")
    if first != getpass.getpass("Confirm phrase: "):
        raise ValueError("Phrases do not match.")
    salt, digest = new_verifier(first)
    del first
    cfg["profiles"][name] = {"salt": salt, "verifier": digest}
    cfg["active_profile"] = name
    save(config_path(), cfg)
    print(f"Profile {name!r} saved. Phrase text was not stored.")


def live_status(count: int, elapsed: float, corrections: int, columns: int,
                separator: str = " · ") -> str:
    cps = max(count - 1, 0) / elapsed if elapsed > 0 else 0.0
    if columns < 56:
        return f"{count}c {elapsed:.0f}s {cps * 12:.0f}w +{corrections}"
    return f"Typing {count} chars{separator}{elapsed:.1f}s{separator}{cps * 12:.1f} WPM{separator}{corrections} corrections"


def play(args: argparse.Namespace) -> None:
    cfg = config()
    profile = args.profile or cfg.get("active_profile", "default")
    item = cfg["profiles"].get(profile)
    if not item:
        raise ValueError(f"No profile {profile!r}. Run `passbench setup --name {profile}`.")
    state = stats()
    pal = Palette(args.theme or cfg.get("theme", "auto"))
    sep = " · " if pal.unicode else " | "
    before = len(state["accepted"])
    incorrect = 0
    start_session = time.monotonic()
    attempts_limit = args.attempts or 0
    initial_attempts = state["attempts"]
    deadline = start_session + args.minutes * 60 if args.minutes else None
    print(f"{pal.cyan}{pal.bold}PASSBENCH{pal.reset}  profile: {profile}")
    print("Dedicated practice phrase only" + sep + "input stays hidden" + sep + "Ctrl+C ends session")
    while (not attempts_limit or state["attempts"] - initial_attempts < attempts_limit):
        if deadline and time.monotonic() >= deadline:
            break
        def live(count: int, _expected: int, began: float | None, corrections: int) -> None:
            elapsed = max(0.0, time.perf_counter() - began) if began is not None else 0.0
            columns = width()
            text = live_status(count, elapsed, corrections, columns, sep)
            if sys.stdout.isatty():
                sys.stdout.write("\r" + text[:columns-1].ljust(columns-1))
                sys.stdout.flush()
        try:
            typed, began, ended, corrections, pasted = read_attempt(0, pal, tick=live, deadline=deadline)
        except SessionTimeout:
            print("Timed session ended; unfinished input discarded.")
            break
        except (KeyboardInterrupt, EOFError):
            print("Session stopped.")
            break
        if not typed:
            continue
        state["attempts"] += 1
        matched = (not pasted) and verify(typed, item["salt"], item["verifier"])
        char_count = len(typed)
        del typed
        if not matched:
            incorrect += 1
            print(f"{pal.red}Incorrect; attempt excluded from speed records.{pal.reset}")
            save(stats_path(), state)
            continue
        state["verified"] += 1
        if began is None or ended is None or ended - began < 0.02:
            print("No measurable interval; verified attempt was not recorded.")
            save(stats_path(), state)
            continue
        row = result(began, ended, char_count, corrections)
        record = {"timestamp": row.timestamp, "elapsed": row.elapsed,
                  "characters": row.characters, "wpm": row.wpm,
                  "cps": row.cps, "corrections": row.corrections,
                  "profile": profile}
        state["accepted"].append(record)
        save(stats_path(), state)
        print(f"{pal.green}Verified{pal.reset}  {row.elapsed:.2f}s  {row.cps:.2f} chars/s  {row.wpm:.1f} WPM  corrections {corrections}")
        rows = [r for r in state["accepted"] if r.get("profile") == profile]
        print(f"Personal peak {max(r['wpm'] for r in rows):.1f} WPM{sep}history {sparkline([r['wpm'] for r in rows[-24:]], not pal.unicode)}")
    rows = [r for r in state["accepted"][before:] if r.get("profile") == profile]
    summary = summarize(rows)
    print(f"\nSession summary  accepted {len(rows)}  incorrect {incorrect}  corrections {summary['corrections']}")
    if rows:
        print(f"Average {summary['average_wpm']:.1f} WPM{sep}peak {summary['peak_wpm']:.1f} WPM{sep}mean time {summary['mean']:.2f}s")


def stats_cmd(_args: argparse.Namespace) -> None:
    st = stats()
    accepted = st["accepted"]
    s = summarize(accepted)
    try:
        theme = config().get("theme", "auto")
    except ValueError:
        theme = "auto"
    palette = Palette(theme)
    sep = " · " if palette.unicode else " | "
    sd = "σ" if palette.unicode else "SD"
    accuracy = (100.0 * st["verified"] / st["attempts"] if st["attempts"] else 0.0)
    print(f"Attempts {st['attempts']}{sep}verified {st['verified']}{sep}accuracy {accuracy:.1f}%")
    avg_corrections = s["corrections"] / s["count"] if s["count"] else 0.0
    print(f"Fastest {s['fastest']:.2f}s{sep}slowest {s['slowest']:.2f}s{sep}mean {s['mean']:.2f}s{sep}median {s['median']:.2f}s")
    print(f"Average {s['average_wpm']:.1f} WPM{sep}peak {s['peak_wpm']:.1f} WPM{sep}WPM {sd} {s['wpm_stddev']:.2f}{sep}corrections {s['corrections']} ({avg_corrections:.2f}/recorded)")
    print("Progress " + sparkline([r["wpm"] for r in accepted[-48:]], not palette.unicode))


def history(args: argparse.Namespace) -> None:
    rows = stats()["accepted"]
    for r in rows[-args.limit:]:
        try:
            when = datetime.fromtimestamp(r["timestamp"]).astimezone().strftime("%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError("Statistics contain an invalid timestamp.") from exc
        print(f"{when}  {r['profile']:<16.16} {r['elapsed']:7.2f}s  {r['wpm']:6.1f} WPM  {r['cps']:5.2f} cps  {r['corrections']} corrections")
    if not rows:
        print("No verified attempts yet.")


def profiles(_args: argparse.Namespace) -> None:
    cfg = config()
    for name in cfg["profiles"]:
        active = " *" if name == cfg.get("active_profile") else ""
        print(name + active)


def config_cmd(args: argparse.Namespace) -> None:
    cfg = config()
    if args.theme is None and args.profile is None:
        print(f"Theme: {cfg.get('theme', 'auto')}\nActive profile: {cfg.get('active_profile', 'default')}\nData: {config_path()}\nStatistics: {stats_path()}")
        return
    if args.theme is not None:
        if args.theme not in {"auto", "mono", "ascii"}:
            raise ValueError("Theme must be auto, amber, mono, or ascii.")
        cfg["theme"] = args.theme
    if args.profile is not None:
        if args.profile not in cfg["profiles"]:
            raise ValueError(f"No profile {args.profile!r}.")
        cfg["active_profile"] = args.profile
    save(config_path(), cfg)


def export(args: argparse.Namespace) -> None:
    rows = stats()["accepted"]
    current = stats()
    summary = summarize(rows)
    summary["attempts"] = current["attempts"]
    summary["verified"] = current["verified"]
    summary["accuracy"] = (100.0 * current["verified"] / current["attempts"] if current["attempts"] else 0.0)
    output = Path(args.file) if args.file else None
    if args.format == "json":
        content = json.dumps({"summary": summary, "history": rows}, indent=2) + "\n"
    else:
        import io
        stream = io.StringIO()
        fields = ["record_type", "timestamp", "profile", "elapsed", "characters", "wpm", "cps", "corrections",
                  "count", "attempts", "verified", "accuracy", "fastest", "slowest", "mean", "median",
                  "average_wpm", "peak_wpm", "wpm_stddev"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow({"record_type": "summary", **summary})
        for row in rows:
            writer.writerow({"record_type": "attempt", **row})
        content = stream.getvalue()
    if output:
        save_text(output, content)
    else:
        sys.stdout.write(content)


def migrate(_args: argparse.Namespace) -> None:
    legacy = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "passbench" / "config.json"
    destination = config_path()
    if destination.exists():
        raise ValueError(f"Passbench v1 config already exists at {destination}; no migration performed.")
    print("This copies only the old script's salted verifier. It does not copy old aggregate statistics or alter the old files.")
    if input("Type 'migrate' to continue: ") != "migrate":
        print("Cancelled.")
        return
    old = load(legacy, {})
    try:
        salt = bytes.fromhex(old["salt"])
        digest = bytes.fromhex(old["hash"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Legacy verifier is missing or malformed; original files were left untouched.") from exc
    if len(salt) != 32 or len(digest) != 64:
        raise ValueError("Legacy verifier is malformed; original files were left untouched.")
    migrated = {"schema": 1, "theme": "auto", "active_profile": "default",
                "profiles": {"default": {"salt": salt.hex(), "verifier": digest.hex()}}}
    save(destination, migrated)
    print("Verifier copied into the Passbench v1 config. Original config and statistics remain untouched.")


def reset(_args: argparse.Namespace) -> None:
    answer = input("Delete Passbench statistics? Type 'reset' to confirm: ")
    if answer == "reset":
        stats_path().unlink(missing_ok=True)
        print("Statistics removed.")
    else:
        print("Cancelled.")


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def positive_float(value: str) -> float:
    number = float(value)
    if number <= 0 or not math.isfinite(number):
        raise argparse.ArgumentTypeError("must be a positive number")
    return number


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="passbench", description="Private typing practice for dedicated memorized phrases.")
    p.add_argument("--version", action="version", version=f"Passbench {__version__}")
    sub = p.add_subparsers(dest="command")
    s = sub.add_parser("setup", help="create or replace a practice profile")
    s.add_argument("--name")
    s.set_defaults(func=setup)
    s = sub.add_parser("stats", help="show aggregate performance")
    s.set_defaults(func=stats_cmd)
    s = sub.add_parser("history", help="show verified attempt history")
    s.add_argument("--limit", type=positive_int, default=20)
    s.set_defaults(func=history)
    s = sub.add_parser("profiles", help="list profile names")
    s.set_defaults(func=profiles)
    s = sub.add_parser("config", help="show or change preferences")
    s.add_argument("--theme", choices=["auto", "amber", "mono", "ascii"])
    s.add_argument("--profile")
    s.set_defaults(func=config_cmd)
    s = sub.add_parser("export", help="export statistics only")
    s.add_argument("--format", choices=["json", "csv"], default="json")
    s.add_argument("--file")
    s.set_defaults(func=export)
    s = sub.add_parser("reset", help="remove statistics")
    s.set_defaults(func=reset)
    s = sub.add_parser("migrate", help="copy a legacy script verifier after confirmation")
    s.set_defaults(func=migrate)
    s = sub.add_parser("play", help="start a practice session")
    s.add_argument("--profile")
    s.add_argument("--attempts", type=positive_int)
    s.add_argument("--minutes", type=positive_float)
    s.add_argument("--theme", choices=["auto", "amber", "mono", "ascii"])
    s.set_defaults(func=play)
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        values = list(sys.argv[1:] if argv is None else argv)
        commands = {"setup", "play", "stats", "history", "profiles", "config", "export", "reset", "migrate", "--help", "-h", "--version"}
        if values and values[0] == "--setup":
            values[0] = "setup"
        elif values and values[0] == "--reset":
            values[0] = "reset"
        elif not values or values[0] not in commands:
            values.insert(0, "play")
        args = parser().parse_args(values)
        if args.command is None or args.command == "play":
            if args.command is None:
                args = parser().parse_args(["play"])
            play(args)
        else:
            args.func(args)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"passbench: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    return 0
