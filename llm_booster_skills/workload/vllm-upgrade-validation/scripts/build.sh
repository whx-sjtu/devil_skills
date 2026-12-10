#!/usr/bin/env bash
# aiter/ and ATOM/ are under WORK_DIR. Default: $HOME (matches launch_docker home mount).
# If you run inside the container as root, set: export WORK_DIR=/home/<your-login>

WORK_DIR="${WORK_DIR:-$HOME}"

AITER_DIR="${WORK_DIR}/aiter"
AITER_REMOTE="${AITER_REMOTE:-git@github.com:ROCm/aiter.git}"
if [ ! -d "${AITER_DIR}/.git" ]; then
  if [ -e "${AITER_DIR}" ]; then
    echo ">>> ERROR: ${AITER_DIR} exists but is not a git clone. Remove it or set WORK_DIR." >&2
    exit 1
  fi
  echo ">>> Cloning aiter -> ${AITER_DIR}"
  git clone "${AITER_REMOTE}" "${AITER_DIR}"
fi
cd "${AITER_DIR}" || exit 1
git fetch origin
git checkout main
git pull --ff-only origin main 2>/dev/null || true

ATOM_DIR="${WORK_DIR}/ATOM"
ATOM_REMOTE="${ATOM_REMOTE:-git@github.com:ROCm/ATOM.git}"
if [ ! -d "${ATOM_DIR}/.git" ]; then
  if [ -e "${ATOM_DIR}" ]; then
    echo ">>> ERROR: ${ATOM_DIR} exists but is not a git clone. Remove it or set WORK_DIR." >&2
    exit 1
  fi
  echo ">>> Cloning ATOM -> ${ATOM_DIR}"
  git clone "${ATOM_REMOTE}" "${ATOM_DIR}"
fi
cd "${ATOM_DIR}" || exit 1
git fetch origin
git checkout main
git pull --ff-only origin main 2>/dev/null || true

export MAX_JOBS=$(nproc)
export PYTORCH_ROCM_ARCH="gfx950"
export CCACHE_DIR="${WORK_DIR}/.ccache"
export CCACHE_MAXSIZE=20G
if command -v ccache &>/dev/null; then
    export PATH="/usr/lib/ccache:$PATH"
    export CMAKE_CXX_COMPILER_LAUNCHER=ccache
    export CMAKE_C_COMPILER_LAUNCHER=ccache
fi

# pip uninstall -y vllm
# cd "${WORK_DIR}/vllm"
# pip install -r requirements/rocm-build.txt
# python3 setup.py develop

rm -rf "${WORK_DIR}/aiter/aiter/jit/build/"
rm -f "${WORK_DIR}/aiter/aiter/jit/"*.so
pip uninstall -y aiter
pip uninstall -y amd-aiter
cd "${WORK_DIR}/aiter"
pip install -r requirements.txt
python3 setup.py develop

pip install --upgrade triton
#pip uninstall -y transformers
#pip install "transformers>=4.48,<5.0"
pip install git+https://github.com/foundation-model-stack/fastsafetensors.git

cd "${ATOM_DIR}"
pip install -e . 2>&1 | tee build.log
