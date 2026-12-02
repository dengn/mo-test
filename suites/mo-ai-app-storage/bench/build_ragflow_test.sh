#!/bin/bash
set -eu
source /workspace/matrixone-env/activate.sh
export PATH=/workspace/mo-ai-dec/cache/debian-linker/unpack/usr/lib/llvm-19/bin:$PATH
export LD_LIBRARY_PATH=/workspace/mo-ai-dec/cache/debian-linker/unpack/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}
export UV_CACHE_DIR=/workspace/mo-ai-dec/cache XDG_CACHE_HOME=/workspace/mo-ai-dec/cache UV_PROJECT_ENVIRONMENT=/workspace/mo-ai-dec/ragflow-build-venv UV_PYTHON_INSTALL_DIR=/workspace/mo-ai-dec/cache/uv-python RAGFLOW_NATIVE_LIBS_DIR=/workspace/mo-ai-dec/cache/ragflow-native
export GOTOOLCHAIN=auto
target=$(cd "$(dirname "$0")/.." && pwd)
cd "$target/sources/ragflow"
exec ./build.sh --test -c -o "$target/bins/ragflow-dao.test" ./internal/dao
