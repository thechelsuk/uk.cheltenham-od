#!/usr/bin/env python3
"""Run again, the same day, the fetchers a refresh workflow left under a
warning (a source that was unavailable, so the last good data was kept):

    python _python/retry_soft_failures.py <runner>

Reads _data/fetch-status/<runner>.json and runs each script with a
warning_since through fetch_status.py, so a success clears the warning and
another unavailable source leaves it in place. Does nothing when no script
has a warning. Started daily by the Pi (and the Cloudflare watchdog) through
the retry-soft-failures workflow."""
import json
import pathlib
import subprocess
import sys

import fetch_status

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_script(runner, script):
    return subprocess.run([sys.executable, str(ROOT / "_python" / "fetch_status.py"), runner, script], cwd=ROOT).returncode


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in fetch_status.RUNNERS or argv[0] == "pi":
        raise SystemExit(f"usage: retry_soft_failures.py <{'|'.join(r for r in fetch_status.RUNNERS if r != 'pi')}>")
    runner = argv[0]
    try:
        data = json.loads((fetch_status.STATUS_DIR / f"{runner}.json").read_text())
    except (OSError, ValueError):
        return 0
    for script in sorted(fetch_status.soft_failed(data)):
        print(f"Retrying {script}")
        run_script(runner, script)
    return 0


if __name__ == "__main__":
    sys.exit(main())
