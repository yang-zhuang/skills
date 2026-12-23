# -*- coding: utf-8 -*-
"""白盒演示：同一套读写逻辑跑内存态、真实磁盘、跨线程 Store 三种后端。"""
import json
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
DISK_PATH = BASE_DIR / "demo_backends_disk.txt"
STORE_PATH = BASE_DIR / "demo_backends_store.sqlite3"
NAMESPACE = ("user_01", "memories")
OTHER_NAMESPACE = ("user_02", "memories")
KEY = "/memories/AGENTS.md"
CONTENT_1 = "# 会议纪要偏好\n- 用项目符号，不要长段落。\n"
CONTENT_2 = "# 会议纪要偏好\n- 用项目符号，不要长段落。\n- 结尾单独列 action items。\n"
class MemoryBackend:
    def __init__(self):
        self.files = {}
    def write(self, path, content):
        self.files[path] = content
        return f"written:{path}"
    def read(self, path):
        return self.files.get(path)
class DiskBackend:
    def __init__(self, path):
        self.path = Path(path)
    def write(self, path, content):
        self.path.write_text(content, encoding="utf-8")
        return f"written:{path}"
    def read(self, path):
        if not self.path.exists():
            return None
        return self.path.read_text(encoding="utf-8")
class SqliteStoreBackend:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS store (namespace TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (namespace, key))")
    def _get_namespace(self):
        return NAMESPACE
    def put(self, namespace, key, value):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT OR REPLACE INTO store (namespace, key, value) VALUES (?, ?, ?)", (json.dumps(list(namespace)), key, json.dumps(value, ensure_ascii=False)))
    def get(self, namespace, key):
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT value FROM store WHERE namespace = ? AND key = ?", (json.dumps(list(namespace)), key)).fetchone()
        return json.loads(row[0]) if row else None
    def write(self, path, content):
        file_data = {"content": content, "encoding": "utf-8"}
        self.put(self._get_namespace(), path, file_data)
        return f"written:{path}"
    def read(self, path):
        item = self.get(self._get_namespace(), path)
        return item["content"] if item else None
    def rows(self):
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute("SELECT namespace, key FROM store ORDER BY namespace, key").fetchall()
class CompositeRouter:
    def __init__(self, default, routes):
        self.default = default
        self.routes = dict(sorted(routes.items(), key=lambda item: len(item[0]), reverse=True))
    def _get_backend_and_key(self, key):
        for prefix, backend in self.routes.items():
            if key.startswith(prefix):
                return backend, key[len(prefix):], prefix
        return self.default, key, "default"
def read_write_round(backend, label, content):
    write_result = backend.write(KEY, content)
    read_result = backend.read(KEY)
    print(f"{label} write: {write_result}")
    print(f"{label} read: {repr(read_result)}")
    return read_result
def child_restart_check():
    print("=== 新进程启动（模拟重启） ===")
    mem = MemoryBackend()
    disk = DiskBackend(DISK_PATH)
    store = SqliteStoreBackend(STORE_PATH)
    print(f"内存态 read: {repr(mem.read(KEY))}")
    print(f"真实磁盘 read: {repr(disk.read(KEY))}")
    print(f"Store read: {repr(store.read(KEY))}")
def main():
    if "--child" in sys.argv:
        child_restart_check()
        return
    for path in (DISK_PATH, STORE_PATH):
        if path.exists():
            path.unlink()
    print("=== 1. 三个后端初始状态（同一读函数） ===")
    mem = MemoryBackend()
    disk = DiskBackend(DISK_PATH)
    store = SqliteStoreBackend(STORE_PATH)
    for label, backend in (("内存态", mem), ("真实磁盘", disk), ("Store", store)):
        print(f"{label} read(初始): {repr(backend.read(KEY))}")
    print("=== 2. 同一段读写逻辑：第一次写 CONTENT_1 ===")
    read_write_round(mem, "内存态", CONTENT_1)
    read_write_round(disk, "真实磁盘", CONTENT_1)
    read_write_round(store, "Store", CONTENT_1)
    print(f"磁盘文件存在: {DISK_PATH.exists()}，字节数: {DISK_PATH.stat().st_size}")
    print(f"Store 行: {store.rows()}")
    print("=== 3. 同一段读写逻辑：更新为 CONTENT_2 ===")
    read_write_round(mem, "内存态", CONTENT_2)
    read_write_round(disk, "真实磁盘", CONTENT_2)
    read_write_round(store, "Store", CONTENT_2)
    print(f"磁盘文件字节数: {DISK_PATH.stat().st_size}")
    print(f"Store 行数: {len(store.rows())}")
    print("=== 4. 真正新建进程（模拟重启） ===")
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--child"], capture_output=True, text=True, encoding="utf-8", check=True)
    print(proc.stdout.rstrip())
    print("=== 5. 真实两个线程：线程1写，线程2读 ===")
    shared_store = SqliteStoreBackend(STORE_PATH)
    shared_mem = MemoryBackend()
    written = threading.Event()
    thread_results = []
    def thread1():
        shared_store.write(KEY, CONTENT_2)
        shared_mem.write(KEY, CONTENT_2)
        thread_results.append(("线程1", "写后自读", shared_store.read(KEY) == CONTENT_2))
        written.set()
    def thread2():
        written.wait()
        thread_results.append(("线程2", "读线程1写的Store", shared_store.read(KEY) == CONTENT_2))
        thread_results.append(("线程2", "读线程1写的内存dict", shared_mem.read(KEY) == CONTENT_2))
        thread_results.append(("线程2", "默认命名空间看不到用户2", shared_store.get(OTHER_NAMESPACE, KEY) is None))
        other = SqliteStoreBackend(STORE_PATH)
        other.put(OTHER_NAMESPACE, KEY, {"content": "# 用户2的私有记忆\n", "encoding": "utf-8"})
        thread_results.append(("线程2", "用户2写入后默认命名空间未变", shared_store.read(KEY) == CONTENT_2))
    t1 = threading.Thread(target=thread1, name="writer")
    t2 = threading.Thread(target=thread2, name="reader")
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    for name, action, ok in thread_results:
        print(f"{name} {action}: {ok}")
    print(f"Store 全部 (namespace, key): {shared_store.rows()}")
    print("=== 6. 路由白盒（mirror composite.py L285） ===")
    router = CompositeRouter(default=mem, routes={"/memories/": store})
    for path in ("/memories/AGENTS.md", "/draft.md"):
        backend, stripped, prefix = router._get_backend_and_key(path)
        kind = "StoreBackend" if backend is store else "MemoryBackend"
        print(f"{path} -> {kind}, key={stripped}, prefix={prefix}")
if __name__ == "__main__":
    main()
