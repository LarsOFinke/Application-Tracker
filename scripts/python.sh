# Shared interpreter discovery for dev and Linux builds.
supported_python() {
    "$1" -c 'import sys; sys.exit(not ((3, 11) <= sys.version_info[:2] < (3, 14)))' \
        >/dev/null 2>&1
}

find_python() {
    local candidate
    local uv_dir="${UV_PYTHON_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/uv/python}"
    if [[ -n "${PYTHON_BIN:-}" ]]; then
        supported_python "$PYTHON_BIN" || {
            echo "PYTHON_BIN=$PYTHON_BIN must point to Python 3.11–3.13." >&2
            return 1
        }
        printf '%s\n' "$PYTHON_BIN"
        return
    fi
    for candidate in "$@" python3.13 python3.12 python3.11 python3 \
        "$uv_dir"/cpython-3.{13,12,11}*/bin/python3 \
        "$HOME"/Projekte/*/.tools/python/cpython-3.13/bin/python3.13; do
        if supported_python "$candidate"; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    echo 'Install Python 3.11–3.13 or set PYTHON_BIN to a compatible interpreter.' >&2
    return 1
}
