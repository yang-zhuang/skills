"""Micro-benchmarks that isolate where the time actually goes.

Run inside WSL with the paddleocr venv activated:
    python /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy/scripts/micro_bench.py
"""

import time

import paddle


def sync():
    paddle.device.synchronize()


def bench(label, fn, iters=5):
    paddle.set_device("gpu:0")
    fn()
    sync()
    start = time.perf_counter()
    for _ in range(iters):
        fn()
    sync()
    total = time.perf_counter() - start
    print(f"[bench] {label}: {total / iters * 1000:.1f} ms/iter")
    return total / iters


def main():
    print(f"[info] cuda={paddle.device.is_compiled_with_cuda()} device={paddle.device.get_device()}")

    # 1. Plain matmul
    a = paddle.randn([1024, 1024])
    bench("matmul 1024x1024", lambda: paddle.matmul(a, a))

    # 2. Embedding lookup - the exact op the stack pointed at
    vocab, hidden = 103424, 1536
    weight = paddle.randn([vocab, hidden])
    ids = paddle.randint(0, vocab, [1, 1024])
    place = str(weight.place)
    print(f"[info] embedding weight place: {place}")
    bench("embedding [1,1024] x [{vocab},{hidden}]", lambda: paddle.nn.functional.embedding(ids, weight))

    # 3. Softmax + layer norm, typical transformer ops
    b = paddle.randn([1, 16, 1024])
    bench("softmax", lambda: paddle.nn.functional.softmax(b, axis=-1))

    # 4. Silu / activation
    bench("silu", lambda: paddle.nn.functional.silu(b))

    print("[done]")


if __name__ == "__main__":
    main()
