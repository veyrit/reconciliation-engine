#!/usr/bin/env bash
# Install this checkout into its own Python 3.13 environment.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

python3.13 -I -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))'
if [[ -L .venv || ( -e .venv && ! -f .venv/pyvenv.cfg ) ]]; then
    echo "Expected a repository-local Python virtual environment at .venv." >&2
    exit 1
fi
if [[ ! -f .venv/pyvenv.cfg ]]; then
    python3.13 -m venv --without-pip .venv
fi
venv_python="$PWD/.venv/bin/python"
"$venv_python" -I -c 'from pathlib import Path; import sys; sys.exit(not (sys.version_info[:2] == (3, 13) and sys.prefix != sys.base_prefix and Path(sys.prefix).resolve() == Path(".venv").resolve()))'

if "$venv_python" -I -m pip --version >/dev/null 2>&1; then
    pip_cmd=("$venv_python" -I -m pip)
elif command -v pip3 >/dev/null && pip3 --python "$venv_python" --version >/dev/null 2>&1; then
    pip_cmd=(pip3 --python "$venv_python")
else
    "$venv_python" -I -m ensurepip
    pip_cmd=("$venv_python" -I -m pip)
fi

"${pip_cmd[@]}" install --only-binary=:all: --require-hashes -r requirements-build.txt -r requirements-export.txt
"${pip_cmd[@]}" install --no-index --no-build-isolation --no-deps .
"${pip_cmd[@]}" check
.venv/bin/veyrit-reconcile --help >/dev/null
echo "Installed .venv/bin/veyrit-reconcile"
