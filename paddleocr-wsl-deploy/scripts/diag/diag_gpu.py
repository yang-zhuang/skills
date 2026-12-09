"""Diagnose whether PaddlePaddle is actually using the GPU.

Run inside WSL with the paddleocr venv activated:
    python /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy/scripts/diag_gpu.py

Prints build flags, device selection, real tensor placement, and a small
matmul benchmark on both GPU and CPU so the slowdown can be attributed.
"""

import time

import paddle


def describe(label, value):
    print(f"{label}: {value}")


def main():
    print("=== 1. Paddle build / device ===")
    describe("paddle version", paddle.__version__)
    describe("compiled_with_cuda", paddle.device.is_compiled_with_cuda())

    try:
        describe("cuda device count", paddle.device.cuda.device_count())
    except Exception as exc:
        describe("cuda device count ERROR", exc)

    describe("current device", paddle.device.get_device())

    try:
        paddle.utils.run_check()
    except Exception as exc:
        describe("run_check ERROR", exc)

    print()
    print("=== 2. Tensor placement ===")
    x = paddle.randn([1024, 1024])
    describe("randn place", x.place)
    try:
        y = paddle.matmul(x, x)
        describe("matmul place", y.place)
        paddle.device.synchronize()
        describe("synchronize", "ok")
    except Exception as exc:
        describe("matmul ERROR", exc)

    print()
    print("=== 3. Matmul benchmark 512x512 x512 (20 iters) ===")
    for target in ("gpu", "cpu"):
        try:
            place = paddle.CUDAPlace(0) if target == "gpu" else paddle.CPUPlace()
            with paddle.set_device(target):
                a = paddle.randn([512, 512])
                b = paddle.randn([512, 512])
                paddle.device.synchronize()
                start = time.perf_counter()
                for _ in range(20):
                    c = paddle.matmul(a, b)
                paddle.device.synchronize()
                elapsed = time.perf_counter() - start
            describe(f"{target} 20x matmul", f"{elapsed:.4f}s  result_place={c.place}")
        except Exception as exc:
            describe(f"{target} benchmark ERROR", exc)

    print()
    print("=== 4. Memory info ===")
    try:
        alloc = paddle.device.cuda.memory_allocated()
        reserved = paddle.device.cuda.max_memory_reserved()
        describe("memory_allocated MiB", round(alloc / 1024 / 1024, 2))
        describe("max_memory_reserved MiB", round(reserved / 1024 / 1024, 2))
    except Exception as exc:
        describe("memory info ERROR", exc)


if __name__ == "__main__":
    main()
