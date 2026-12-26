#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

source scripts/python.sh

if [[ -n "${DEV_PYTHON:-}" ]]; then
    dev_python="$DEV_PYTHON"
    supported_python "$dev_python" || {
        echo 'DEV_PYTHON must use Python 3.11–3.13.' >&2
        exit 1
    }
else
    dev_python="$PWD/.venv/bin/python"
    if [[ ! -x "$dev_python" ]] || ! supported_python "$dev_python"; then
        python_bin="$(find_python)"
        if [[ -e .venv ]]; then
            [[ -f .venv/pyvenv.cfg ]] || { echo '.venv exists but is not a virtual environment' >&2; exit 1; }
            rm -rf .venv
        fi
        "$python_bin" -m venv .venv
        echo "Created .venv with $($dev_python -V)"
    fi
    if ! "$dev_python" -c 'import kivy, sqlalchemy, pytest, ruff; import importlib.metadata; importlib.metadata.version("application-tracker")' >/dev/null 2>&1; then
        "$dev_python" -m pip install -e '.[dev]'
    fi
fi

"$dev_python" -c 'import kivy, sqlalchemy' >/dev/null
PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" exec "$dev_python" -m application_tracker.app
