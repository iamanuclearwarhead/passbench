import os
import subprocess


def run_installer(tmp_path, *args):
    env = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "config"),
               XDG_DATA_HOME=str(tmp_path / "data"), XDG_STATE_HOME=str(tmp_path / "state"))
    return subprocess.run(["./install.sh", *args], env=env,
                          capture_output=True, check=False), env


def test_installer_detects_system_installs_and_removes_only_its_files(tmp_path):
    prefix = tmp_path / "local"
    run, env = run_installer(tmp_path, "--prefix", str(prefix))
    assert run.returncode == 0, run.stderr.decode()
    assert b"detected" in run.stdout and b"no extra packages" in run.stdout
    launcher = prefix / "bin/passbench"
    version = subprocess.run([str(launcher), "--version"], env=env,
                             capture_output=True, check=False)
    assert version.returncode == 0 and b"1.0.0" in version.stdout
    assert (tmp_path / "config/fish/completions/passbench.fish").exists()
    assert (prefix / "share/man/man1/passbench.1").exists()

    xdg_config = tmp_path / "config/passbench-v1"
    xdg_state = tmp_path / "state/passbench-v1"
    xdg_config.mkdir()
    xdg_state.mkdir(parents=True)
    (xdg_config / "config.json").write_text("keep profile data")
    (xdg_state / "stats.json").write_text("keep score data")

    status, _ = run_installer(tmp_path, "status", "--prefix", str(prefix))
    assert status.returncode == 0 and b"look good" in status.stdout
    removed, _ = run_installer(tmp_path, "uninstall", "--prefix", str(prefix))
    assert removed.returncode == 0, removed.stderr.decode()
    assert not launcher.exists()
    assert (xdg_config / "config.json").read_text() == "keep profile data"
    assert (xdg_state / "stats.json").read_text() == "keep score data"


def test_installer_refuses_and_backs_up_existing_command(tmp_path):
    prefix = tmp_path / "local"
    launcher = prefix / "bin/passbench"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("my other passbench command\n")
    stopped, _ = run_installer(tmp_path, "--prefix", str(prefix))
    assert stopped.returncode == 2
    assert launcher.read_text() == "my other passbench command\n"

    installed, _ = run_installer(tmp_path, "--prefix", str(prefix), "--force", "--no-completions")
    assert installed.returncode == 0, installed.stderr.decode()
    backups = list(launcher.parent.glob("passbench.backup-*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "my other passbench command\n"
    undone, _ = run_installer(tmp_path, "uninstall", "--prefix", str(prefix))
    assert undone.returncode == 0
    assert backups[0].read_text() == "my other passbench command\n"
