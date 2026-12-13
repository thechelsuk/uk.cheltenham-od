#!/usr/bin/env bash
# Bring the Pi in line with the repository, called by run.sh after each pull:
# install _python/pi/crontab.txt as the Pi's crontab, and the packages in
# _python/requirements.txt into the active virtual environment, whenever either
# file has changed since it was last installed. So a schedule or dependency
# change is a push, and nobody logs in to the Pi.
#
# Never fails the run: a problem is printed and the install is tried again on
# the next run. The crontab is refused unless it still runs both data manifests,
# so a push can't remove the line that keeps this going.
#
# PI_SYNC_ROOT, PI_SYNC_STATE, PI_SYNC_CRONTAB and PI_SYNC_PIP replace the
# repository, the folder holding the installed hashes, the crontab command and
# the pip command (for the tests).
set -uo pipefail

main() {
    local root state crontab_cmd pip_cmd
    root="${PI_SYNC_ROOT:-$(cd "$(dirname "$0")/../.." && pwd)}"
    state="${PI_SYNC_STATE:-$root/.pi-state}"
    crontab_cmd="${PI_SYNC_CRONTAB:-crontab}"
    pip_cmd="${PI_SYNC_PIP:-python -m pip}"
    mkdir -p "$state"

    local file hash
    file="$root/_python/pi/crontab.txt"
    if [[ -f "$file" ]]; then
        hash="$(cksum < "$file")"
        if [[ "$hash" != "$(cat "$state/crontab.hash" 2>/dev/null || true)" ]]; then
            if ! grep -q 'run\.sh every-5-minutes' "$file" || ! grep -q 'run\.sh hourly' "$file"; then
                echo "ERROR: crontab.txt no longer runs run.sh every-5-minutes and hourly, so it was not installed" >&2
            elif "$crontab_cmd" "$file"; then
                echo "$hash" > "$state/crontab.hash"
                echo "installed crontab.txt as the Pi's crontab"
            else
                echo "WARN: could not install crontab.txt, will try again next run" >&2
            fi
        fi
    fi

    file="$root/_python/requirements.txt"
    if [[ -f "$file" ]]; then
        hash="$(cksum < "$file")"
        if [[ "$hash" != "$(cat "$state/requirements.hash" 2>/dev/null || true)" ]]; then
            # shellcheck disable=SC2086
            if $pip_cmd install -q -r "$file"; then
                echo "$hash" > "$state/requirements.hash"
                echo "installed requirements.txt"
            else
                echo "WARN: could not install requirements.txt, will try again next run" >&2
            fi
        fi
    fi
}

main "$@"
exit 0
