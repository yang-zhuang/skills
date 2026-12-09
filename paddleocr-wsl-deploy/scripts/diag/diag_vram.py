"""Report what CUDA thinks the GPU has, and current allocator flags.

On WSL2 in WDDM mode, CUDA often reports more memory than the card's
dedicated VRAM (it includes shared system memory). Paddle then sizes its
cache pool against that larger number, reserves more than the card holds,
and every access to the overflow pages traps into system memory.
"""

import paddle

paddle.set_device("gpu:0")

print(f"[info] device={paddle.device.get_device()}")

props = paddle.device.cuda.get_device_properties()
print(f"[info] props.name={props.name}")
print(f"[info] props.total_memory={props.total_memory / 1024**2:.0f}MiB")

print(f"[info] memory_allocated={paddle.device.cuda.memory_allocated() / 1024**2:.0f}MiB")
print(f"[info] max_memory_allocated={paddle.device.cuda.max_memory_allocated() / 1024**2:.0f}MiB")
print(f"[info] max_memory_reserved={paddle.device.cuda.max_memory_reserved() / 1024**2:.0f}MiB")

import os

for key in (
    "FLAGS_fraction_of_gpu_memory_to_use",
    "FLAGS_initial_gpu_memory_in_mb",
    "FLAGS_reallocate_gpu_memory_in_mb",
    "FLAGS_gpu_allocator_strategy",
):
    print(f"[env] {key}={os.environ.get(key, '<unset>')}")

# Show what Paddle reports as the per-device limit.
try:
    limit = paddle.device.cuda.memory_allocated()  # touch API to ensure init
    print(f"[info] limit probe ok={limit is not None}")
except Exception as exc:
    print(f"[info] limit probe error={exc}")

print("[done]")
