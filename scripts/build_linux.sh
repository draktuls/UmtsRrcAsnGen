#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
if [[ $# != 0 ]]; then
    echo "Usage: bash $0" >&2
    exit 2
fi
python=$("${PYTHON:-python3}" -c 'import sys; print(sys.executable)')
cd -- "$root"
export PYTHONPATH="$root/src:$root/scripts${PYTHONPATH:+:$PYTHONPATH}"
if [[ ! -d .deps/pycrate-0.8.1.dist-info ]]; then
    "$python" -m pip install --target .deps -r requirements.txt
fi
"$python" scripts/prepare.py
cmake -S . -B build/ninja-linux -G Ninja -DCMAKE_BUILD_TYPE=Release "-DPython3_EXECUTABLE=$python"
cmake --build build/ninja-linux --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-8}"
