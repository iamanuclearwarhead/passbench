import json
import os
import pty
import select
import subprocess
import sys
import time

import pytest

from passbench.cli import live_status
from passbench.core import new_verifier, result, summarize, verify
from passbench.store import load, save


def test_scrypt_verification_synthetic_phrase():
    salt, digest = new_verifier("synthetic practice phrase")
    assert verify("synthetic practice phrase", salt, digest)
    assert not verify("wrong synthetic phrase", salt, digest)


def test_unicode_and_constant_verification():
    salt, digest = new_verifier("café 雪")
    assert verify("café 雪", salt, digest)
    assert not verify("café 雨", salt, digest)


def test_metrics_and_summary():
    row = result(10.0, 12.0, 11, 2)
    assert row.cps == 5
    assert row.wpm == 60
    summary = summarize([{"elapsed": row.elapsed, "wpm": row.wpm, "corrections": 2}])
    assert summary["fastest"] == 2
    assert summary["corrections"] == 2
    assert summary["wpm_stddev"] == 0


def test_atomic_storage_permissions_and_corruption(tmp_path):
    path = tmp_path / "secret.json"
    save(path, {"safe": True})
    assert path.stat().st_mode & 0o777 == 0o600
    assert load(path, {}) == {"safe": True}
    path.write_text("{")
    with pytest.raises(ValueError):
        load(path, {})


def test_cli_help_version_and_malformed_state(tmp_path):
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME=str(tmp_path), XDG_STATE_HOME=str(tmp_path))
    root = [sys.executable, "-m", "passbench"]
    assert subprocess.run(root + ["--help"], env=env, capture_output=True, check=False).returncode == 0
    assert b"1.0.0" in subprocess.run(root + ["--version"], env=env, capture_output=True, check=False).stdout
    bad = tmp_path / "passbench-v1" / "config.json"
    bad.parent.mkdir()
    bad.write_text("not json")
    run = subprocess.run(root + ["profiles"], env=env, capture_output=True, check=False)
    assert run.returncode == 2 and b"Cannot read" in run.stderr


def test_pty_backspace_unicode_and_interrupt():
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME="/tmp/passbench-test-config", XDG_STATE_HOME="/tmp/passbench-test-state")
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(sys.executable, [sys.executable, "-c", "from passbench.ui import read_attempt, Palette; print(read_attempt(0, Palette()))"], env)
    time.sleep(.15)
    os.write(fd, "a☃x\x7f☃\r".encode())
    output = b""
    deadline = time.time() + 3
    while time.time() < deadline:
        ready, _, _ = select.select([fd], [], [], .1)
        if ready:
            try:
                output += os.read(fd, 4096)
            except OSError:
                break
            if b"corrections" in output:
                break
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 0
    assert "a☃☃" in output.decode(errors="replace")
    assert "1" in output.decode(errors="replace")


def test_bracketed_paste_is_discarded_and_flagged():
    env = dict(os.environ, PYTHONPATH="src")
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(sys.executable, [sys.executable, "-c", "from passbench.ui import read_attempt, Palette; print(read_attempt(0, Palette()))"], env)
    time.sleep(.1)
    os.write(fd, b"\x1b[200~synthetic phrase\x1b[201~\r")
    output = b""
    end = time.time() + 3
    while time.time() < end:
        ready, _, _ = select.select([fd], [], [], .1)
        if ready:
            try:
                output += os.read(fd, 4096)
            except OSError:
                break
        got, status = os.waitpid(pid, os.WNOHANG)
        if got:
            assert os.waitstatus_to_exitcode(status) == 0
            break
    else:
        os.kill(pid, 9)
        pytest.fail("paste pseudo-terminal process did not exit")
    assert "True" in output.decode(errors="replace")
    assert "synthetic phrase" not in output.decode(errors="replace")


def test_cli_rejects_wrong_and_records_correct_synthetic_phrase(tmp_path):
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME=str(tmp_path / "config"),
               XDG_STATE_HOME=str(tmp_path / "state"), NO_COLOR="1")
    conf = tmp_path / "config" / "passbench-v1"
    conf.mkdir(parents=True)
    salt, digest = new_verifier("synthetic phrase")
    (conf / "config.json").write_text(json.dumps({
        "schema": 1, "theme": "mono", "active_profile": "demo",
        "profiles": {"demo": {"salt": salt, "verifier": digest}},
    }))
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(sys.executable, [sys.executable, "-m", "passbench", "play", "--attempts", "2"], env)
    output = b""

    def until(needle, timeout=8):
        nonlocal output
        deadline = time.time() + timeout
        while needle not in output and time.time() < deadline:
            ready, _, _ = select.select([fd], [], [], .1)
            if ready:
                try:
                    output += os.read(fd, 4096)
                except OSError:
                    break
        assert needle in output, output.decode(errors="replace")

    try:
        until(b"Ready")
        time.sleep(.05)
        os.write(fd, b"wrong phrase\r")
        until(b"Incorrect; attempt excluded")
        deadline = time.time() + 3
        while output.count(b"Ready") < 2 and time.time() < deadline:
            ready, _, _ = select.select([fd], [], [], .1)
            if ready:
                output += os.read(fd, 4096)
        assert output.count(b"Ready") >= 2
        time.sleep(.05)
        for char in "synthetic phrase":
            os.write(fd, char.encode())
            time.sleep(.03)
        os.write(fd, b"\r")
        until(b"Session summary", 10)
        _, status = os.waitpid(pid, 0)
        assert os.waitstatus_to_exitcode(status) == 0
        state_path = tmp_path / "state" / "passbench-v1" / "stats.json"
        state = json.loads(state_path.read_text())
        assert state["attempts"] == 2
        assert len(state["accepted"]) == 1
        assert b"Incorrect; attempt excluded" in output
        assert b"Verified" in output
        assert "synthetic phrase" not in state_path.read_text()
    finally:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


def test_explicit_legacy_config_migration_preserves_source(tmp_path):
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME=str(tmp_path / "xdg"),
               XDG_STATE_HOME=str(tmp_path / "state"))
    old = tmp_path / "xdg" / "passbench" / "config.json"
    old.parent.mkdir(parents=True)
    salt, digest = new_verifier("synthetic legacy phrase")
    legacy = {"salt": salt, "hash": digest}
    old.write_text(json.dumps(legacy))
    old_stats = old.parent / "stats.json"
    old_stats.write_text('{"best": 42, "total": 3, "valid": 2, "sum": 50}')
    migrated = subprocess.run([sys.executable, "-m", "passbench", "migrate"],
                              env=env, input="migrate\n", text=True, capture_output=True, check=False)
    assert migrated.returncode == 0, migrated.stderr
    assert json.loads(old.read_text()) == legacy
    assert old_stats.exists()
    new = json.loads((tmp_path / "xdg" / "passbench-v1" / "config.json").read_text())
    assert new["profiles"]["default"] == {"salt": salt, "verifier": digest}


def test_timed_attempt_exits_and_restores_terminal():
    env = dict(os.environ, PYTHONPATH="src")
    pid, fd = pty.fork()
    if pid == 0:
        code = ("import termios,sys,time; from passbench.ui import read_attempt,Palette,SessionTimeout; "
                "fd=sys.stdin.fileno(); before=termios.tcgetattr(fd); "
                "try: read_attempt(0,Palette(),deadline=time.monotonic()+.1); "
                "except SessionTimeout: pass; "
                "assert termios.tcgetattr(fd)==before; print('restored')")
        os.execve(sys.executable, [sys.executable, "-c", code], env)
    output = b""
    deadline = time.time() + 3
    while time.time() < deadline:
        ready, _, _ = select.select([fd], [], [], .1)
        if ready:
            try:
                output += os.read(fd, 4096)
            except OSError:
                break
        got, status = os.waitpid(pid, os.WNOHANG)
        if got:
            assert os.waitstatus_to_exitcode(status) == 0, output.decode(errors="replace")
            break
    else:
        os.kill(pid, 9)
        pytest.fail("timed pseudo-terminal process did not exit")
    assert b"restored" in output


def test_export_includes_only_statistics_and_private_file(tmp_path):
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME=str(tmp_path / "config"),
               XDG_STATE_HOME=str(tmp_path / "state"))
    state_dir = tmp_path / "state" / "passbench-v1"
    state_dir.mkdir(parents=True)
    (state_dir / "stats.json").write_text(json.dumps({
        "schema": 1, "attempts": 2, "verified": 1,
        "accepted": [{"timestamp": 1, "elapsed": 2, "characters": 8,
                      "wpm": 42, "cps": 3.5, "corrections": 1, "profile": "demo"}],
    }))
    for fmt in ("json", "csv"):
        output = tmp_path / f"stats.{fmt}"
        run = subprocess.run([sys.executable, "-m", "passbench", "export", "--format", fmt,
                              "--file", str(output)], env=env, capture_output=True, check=False)
        assert run.returncode == 0, run.stderr
        content = output.read_text()
        assert "accuracy" in content and "42" in content
        assert "verifier" not in content and "salt" not in content
        assert output.stat().st_mode & 0o777 == 0o600


def test_corrupted_statistics_are_reported_cleanly(tmp_path):
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME=str(tmp_path / "config"),
               XDG_STATE_HOME=str(tmp_path / "state"))
    state_dir = tmp_path / "state" / "passbench-v1"
    state_dir.mkdir(parents=True)
    (state_dir / "stats.json").write_text('{"schema":1,"attempts":1,"verified":1,"accepted":[{}]}')
    run = subprocess.run([sys.executable, "-m", "passbench", "stats"], env=env,
                         capture_output=True, check=False)
    assert run.returncode == 2
    assert b"malformed history" in run.stderr


def test_setup_keeps_synthetic_phrase_hidden(tmp_path):
    env = dict(os.environ, PYTHONPATH="src", XDG_CONFIG_HOME=str(tmp_path / "config"),
               XDG_STATE_HOME=str(tmp_path / "state"))
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(sys.executable, [sys.executable, "-m", "passbench", "setup", "--name", "demo"], env)
    output = b""

    def wait_for(needle):
        nonlocal output
        end = time.time() + 5
        while needle not in output and time.time() < end:
            ready, _, _ = select.select([fd], [], [], .1)
            if ready:
                output += os.read(fd, 4096)
        assert needle in output, output.decode(errors="replace")

    wait_for(b"Practice phrase:")
    os.write(fd, b"synthetic phrase\n")
    wait_for(b"Confirm phrase:")
    os.write(fd, b"synthetic phrase\n")
    wait_for(b"Phrase text was not stored")
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 0
    config_path = tmp_path / "config" / "passbench-v1" / "config.json"
    config = json.loads(config_path.read_text())
    assert "synthetic phrase" not in config_path.read_text()
    assert len(config["profiles"]["demo"]["verifier"]) == 128
    assert "synthetic phrase" not in output.decode(errors="replace")


def test_keyboard_interrupt_restores_terminal():
    env = dict(os.environ, PYTHONPATH="src")
    pid, fd = pty.fork()
    if pid == 0:
        code = ("import termios,sys\nfrom passbench.ui import read_attempt,Palette\n"
                "fd=sys.stdin.fileno(); before=termios.tcgetattr(fd)\n"
                "try:\n read_attempt(0,Palette())\n"
                "except KeyboardInterrupt:\n pass\n"
                "assert termios.tcgetattr(fd)==before\nprint('restored')")
        os.execve(sys.executable, [sys.executable, "-c", code], env)
    time.sleep(.1)
    os.write(fd, b"\x03")
    output = b""
    end = time.time() + 3
    while time.time() < end:
        ready, _, _ = select.select([fd], [], [], .1)
        if ready:
            try:
                output += os.read(fd, 4096)
            except OSError:
                break
        got, status = os.waitpid(pid, os.WNOHANG)
        if got:
            assert os.waitstatus_to_exitcode(status) == 0, output.decode(errors="replace")
            break
    else:
        os.kill(pid, 9)
        pytest.fail("interrupt pseudo-terminal process did not exit")
    assert b"restored" in output



def test_live_status_compacts_for_narrow_terminals():
    narrow = live_status(123, 4.2, 5, 24, " | ")
    wide = live_status(123, 4.2, 5, 80)
    assert len(narrow) <= 23
    assert "123c" in narrow and "+5" in narrow
    assert "Typing 123 chars" in wide and "corrections" in wide
