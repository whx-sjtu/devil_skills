#!/usr/bin/env bash
# Mount host home -> /home/<login> in container (same username as on host).

# docker.io/rocm/vllm-private:rocm7.2.1_kineto_amd_dev_vllm_custom_2026-03-09-15-49-18
# rocm/vllm-dev:nightly_main_20260118

IMAGE="docker.io/rocm/vllm-private:preview_0.17.0_rocm7.2.1RC5_build78_20260306"
# IMAGE="docker.io/rocm/vllm-dev:nightly_main_20260118"
# IMAGE="docker.io/rocm/pytorch-private:81_ubuntu24.04_py3.13_pytorch_release-2.9_rocprofiler"
# IMAGE="docker.io/rocm/vllm-private:dsfp4_0215"
# IMAGE="docker.io/rocm/atom-dev:vllm-latest"
IMAGE="docker.io/vllm/vllm-openai-rocm:v0.18.0"
if ! podman image exists "$IMAGE"; then
    podman pull --storage-opt ignore_chown_errors=true "$IMAGE"
fi

HOST_HOME="$(realpath "${HOME}")"
CONTAINER_HOME="/home/$(whoami)"

# --entrypoint: 只进 shell，不跑镜像默认的 vllm serve
podman run --rm -it \
    --device=/dev/kfd \
    --device=/dev/dri \
    --group-add keep-groups \
    --network host \
    --shm-size=16G \
    -v "${HOST_HOME}:${CONTAINER_HOME}" \
    -v /shared/data/amd_int/models:/models \
    --entrypoint /bin/bash \
    "$IMAGE"

# docker.io/rocm/vllm-private:rocm7.2.1_kineto_amd_dev_vllm_custom_2026-03-09-15-49-18
# docker exec -it vllm_atom_hattie /bin/bash
# podman exec -it vllm_atom_hattie /bin/bash
# tmux new -s mysession
# tmux attach -t mysession
# --name vllm_atom_hattie \
# rocm/vllm-dev:nightly_main_20260118 \
