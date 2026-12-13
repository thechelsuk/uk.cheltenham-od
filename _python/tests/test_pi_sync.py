"""The Pi installs its own crontab and Python packages from the repository
(_python/pi/sync.sh, called by run.sh after each pull), so a schedule or
dependency change is a push and never a login to the Pi. Offline: the
crontab and pip commands are replaced by fakes that record what they get."""
import os
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYNC = ROOT / "_python" / "pi" / "sync.sh"
GOOD = (
    "*/5 * * * *  /usr/bin/flock -n /tmp/chelt-od.lock $PI/run.sh every-5-minutes >> $LOG 2>&1\n"
    "3 * * * *    /usr/bin/flock -w 300 /tmp/chelt-od.lock $PI/run.sh hourly >> $LOG 2>&1\n"
)


@pytest.fixture
def pi(tmp_path):
    repo = tmp_path / "repo"
    (repo / "_python" / "pi").mkdir(parents=True)
    (repo / "_python" / "pi" / "crontab.txt").write_text(GOOD)
    (repo / "_python" / "requirements.txt").write_text("requests\n")
    log = tmp_path / "calls.log"
    fake = tmp_path / "fake.sh"
    fake.write_text(f'#!/usr/bin/env bash\necho "$(basename "$0") $*" >> "{log}"\n'
                    f'[[ -n "${{FAKE_FAIL:-}}" ]] && exit 1\nexit 0\n')
    fake.chmod(0o755)
    crontab = tmp_path / "crontab"
    pip = tmp_path / "pip"
    for name in (crontab, pip):
        name.write_text(fake.read_text())
        name.chmod(0o755)

    def run(**extra):
        env = {**os.environ, "PI_SYNC_ROOT": str(repo), "PI_SYNC_STATE": str(tmp_path / "state"),
               "PI_SYNC_CRONTAB": str(crontab), "PI_SYNC_PIP": str(pip), **extra}
        return subprocess.run(["bash", str(SYNC)], capture_output=True, text=True, env=env)

    def calls():
        return log.read_text().splitlines() if log.exists() else []

    run.repo, run.calls, run.state = repo, calls, tmp_path / "state"
    return run


def test_the_first_run_installs_the_crontab_and_the_packages(pi):
    result = pi()
    assert result.returncode == 0, result.stderr
    assert pi.calls() == [f"crontab {pi.repo}/_python/pi/crontab.txt", f"pip install -q -r {pi.repo}/_python/requirements.txt"]


def test_nothing_changes_nothing_is_run(pi):
    pi()
    before = pi.calls()
    assert pi().returncode == 0
    assert pi.calls() == before


def test_a_changed_crontab_is_installed_again(pi):
    pi()
    (pi.repo / "_python" / "pi" / "crontab.txt").write_text(GOOD + "17 12 * * * $PI/pi/dispatch.sh x.yml\n")
    pi()
    assert [c for c in pi.calls() if c.startswith("crontab")].__len__() == 2


def test_a_changed_requirements_file_installs_the_packages_again(pi):
    pi()
    (pi.repo / "_python" / "requirements.txt").write_text("requests\npyproj\n")
    pi()
    assert [c for c in pi.calls() if c.startswith("pip")].__len__() == 2
    assert len([c for c in pi.calls() if c.startswith("crontab")]) == 1


@pytest.mark.parametrize("missing", ["every-5-minutes", "hourly"])
def test_a_crontab_without_the_data_runs_is_refused(pi, missing):
    text = "".join(line for line in GOOD.splitlines(keepends=True) if missing not in line)
    (pi.repo / "_python" / "pi" / "crontab.txt").write_text(text)
    result = pi()
    assert result.returncode == 0
    assert "ERROR" in result.stderr + result.stdout
    assert not [c for c in pi.calls() if c.startswith("crontab")]


def test_a_failed_install_is_tried_again_next_run(pi):
    assert pi(FAKE_FAIL="1").returncode == 0
    pi()
    assert len([c for c in pi.calls() if c.startswith("crontab")]) == 2
    assert len([c for c in pi.calls() if c.startswith("pip")]) == 2


def test_a_failure_never_fails_the_run(pi):
    result = pi(FAKE_FAIL="1")
    assert result.returncode == 0
    assert "WARN" in result.stderr + result.stdout


def test_the_real_crontab_passes_the_guard(tmp_path):
    crontab = tmp_path / "crontab"
    log = tmp_path / "log"
    crontab.write_text(f'#!/usr/bin/env bash\necho "$*" >> "{log}"\n')
    crontab.chmod(0o755)
    real = tmp_path / "repo"
    (real / "_python" / "pi").mkdir(parents=True)
    (real / "_python" / "pi" / "crontab.txt").write_text((ROOT / "_python" / "pi" / "crontab.txt").read_text())
    (real / "_python" / "requirements.txt").write_text("")
    env = {**os.environ, "PI_SYNC_ROOT": str(real), "PI_SYNC_STATE": str(tmp_path / "state"),
           "PI_SYNC_CRONTAB": str(crontab), "PI_SYNC_PIP": "true"}
    assert subprocess.run(["bash", str(SYNC)], capture_output=True, text=True, env=env).returncode == 0
    assert log.read_text().strip().endswith("crontab.txt")


def test_run_sh_syncs_after_it_pulls_and_before_it_runs_scripts():
    text = (ROOT / "_python" / "run.sh").read_text()
    pull = text.index("git pull --rebase")
    sync = text.index("\n    _python/pi/sync.sh\n")
    assert pull < sync < text.index('python _python/fetch_status.py pi "$script"')


def test_the_sync_state_is_not_committed():
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert ".pi-state/" in ignored


def test_the_crontab_says_it_installs_itself():
    text = (ROOT / "_python" / "pi" / "crontab.txt").read_text()
    assert "Install or update it with" not in text
    assert "sync.sh" in text
