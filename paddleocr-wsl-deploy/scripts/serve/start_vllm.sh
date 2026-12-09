#!/usr/bin/env bash
# Start a vLLM OpenAI-compatible server for PaddleOCR-VL on a 6GB GPU.
#
# Key points for 6GB:
#   --gpu-memory-utilization 0.85  vLLM reserves 85% of VRAM for weights + KV cache
#   --max-model-len 4096           keep KV cache small (0.9B needs little)
#   --max-num-batched-tokens 2048  official 16384 is tuned for 80GB cards
#   --no-enable-prefix-caching     official guidance: OCR has no reusable prefixes
#   --mm-processor-cache-gb 0      official guidance: avoid image cache overhead
#   --enforce-eager                skip CUDA graph capture, saves VRAM and startup time
set -u

# 版本与服务参数统一从 config/versions.env 读
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../_versions.sh"

export PATH="$HOME/.local/bin:$PATH"
unset http_proxy https_proxy
# Hugging Face mirror (mainland China); comes from versions.env (HF_ENDPOINT)
export HF_ENDPOINT

# flashinfer's JIT sampling kernels fail to build here: its bundled CCCL headers
# reject the CUDA toolkit headers shipped with torch 2.14+cu130
# ("CUDA compiler and CUDA toolkit headers are incompatible").
# vLLM's native sampler is slower but needs no compilation.
export VLLM_USE_FLASHINFER_SAMPLER=0

source "$VLLM_VENV/bin/activate"

MODEL="${VLLM_MODEL:-$VLLM_HF_MODEL}"
PORT="${VLLM_PORT}"
GPU_UTIL="${VLLM_GPU_UTIL}"
MAX_LEN="${VLLM_MAX_LEN}"
MAX_BATCHED="${VLLM_MAX_BATCHED_TOKENS}"
# PaddleOCR's client asks for this name by default; also keep the HF id usable.
SERVED_NAME="${VLLM_SERVED_NAME}"

echo "=== vllm serve $MODEL port=$PORT util=$GPU_UTIL max_len=$MAX_LEN $(date '+%F %T') ==="

exec vllm serve "$MODEL" \
  --trust-remote-code \
  --served-model-name "$SERVED_NAME" "$MODEL" \
  --host 127.0.0.1 \
  --port "$PORT" \
  --gpu-memory-utilization "$GPU_UTIL" \
  --max-model-len "$MAX_LEN" \
  --max-num-batched-tokens "$MAX_BATCHED" \
  --no-enable-prefix-caching \
  --mm-processor-cache-gb 0 \
  --trust-request-mm-kwargs \
  --enforce-eager
