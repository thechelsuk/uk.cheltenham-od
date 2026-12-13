import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("retry_soft_failures", ROOT / "_python" / "retry_soft_failures.py")
retry = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(retry)

WARNED = {"last_ok": "2026-11-02", "failing_since": None, "last_error": None,
          "warning_since": "2026-12-02T00:20Z", "last_warning": "kept"}
FINE = {"last_ok": "2026-12-02", "failing_since": None, "last_error": None}


@pytest.fixture
def status(tmp_path, monkeypatch):
    monkeypatch.setattr(retry.fetch_status, "STATUS_DIR", tmp_path)
    (tmp_path / "refresh-monthly.json").write_text(json.dumps({"runner": "refresh-monthly", "scripts": {
        "_python/car-parks.py": WARNED, "_python/hotels.py": WARNED, "_python/epc.py": FINE}}))
    return tmp_path


def test_only_scripts_with_a_warning_are_retried(status, monkeypatch):
    ran = []
    monkeypatch.setattr(retry, "run_script", lambda runner, script: ran.append((runner, script)) or 0)
    assert retry.main(["refresh-monthly"]) == 0
    assert ran == [("refresh-monthly", "_python/car-parks.py"), ("refresh-monthly", "_python/hotels.py")]


def test_nothing_to_retry_runs_nothing(status, monkeypatch):
    (status / "refresh-monthly.json").write_text(json.dumps({"runner": "refresh-monthly", "scripts": {"_python/epc.py": FINE}}))
    ran = []
    monkeypatch.setattr(retry, "run_script", lambda runner, script: ran.append(script) or 0)
    assert retry.main(["refresh-monthly"]) == 0
    assert ran == []


def test_a_missing_status_file_runs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(retry.fetch_status, "STATUS_DIR", tmp_path)
    assert retry.main(["refresh-monthly"]) == 0


def test_an_unknown_runner_is_rejected(status):
    with pytest.raises(SystemExit):
        retry.main(["nonsense"])


def test_a_retry_that_fails_does_not_stop_the_others(status, monkeypatch):
    ran = []
    monkeypatch.setattr(retry, "run_script", lambda runner, script: ran.append(script) or 1)
    assert retry.main(["refresh-monthly"]) == 0
    assert len(ran) == 2


def test_the_retry_workflow_dispatches_only_this_script():
    text = (ROOT / ".github" / "workflows" / "retry-soft-failures.yml").read_text()
    assert "workflow_dispatch:" in text
    assert not [line for line in text.splitlines() if line.strip() == "schedule:"]
    assert "python _python/retry_soft_failures.py refresh-monthly" in text


def test_the_retry_is_in_the_crontab_and_the_watchdog_schedules():
    cron = (ROOT / "_python" / "pi" / "crontab.txt").read_text()
    js = (ROOT / "cloudflare" / "pi-watchdog" / "src" / "schedules.js").read_text()
    assert "dispatch.sh retry-soft-failures.yml" in cron
    assert '"retry-soft-failures.yml"' in js


@pytest.mark.parametrize("name", ["car-parks", "hotels", "racing"])
def test_the_overpass_fetchers_keep_their_last_good_data(name):
    text = (ROOT / "_python" / f"{name}.py").read_text()
    assert "sys.exit(helper.keep_last_good(main, OUT))" in text
