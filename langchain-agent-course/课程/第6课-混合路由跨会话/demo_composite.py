"""白盒复现 CompositeBackend 前缀路由、双线程 Store 持久化与 checkpointer 对照（纯标准库）。"""
from __future__ import annotations
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable
CONFIG_KEY_READ = "configurable_read"
CONFIG_KEY_SEND = "configurable_send"
CREATED_AT = "2026-12-23T00:00:00+00:00"
MODIFIED_AT = "2026-12-23T01:00:00+00:00"
MEMORY_PATH = "/memories/users/u1/MEMORY.md"
GLOBAL_PATH = "/memories/global/AGENTS.md"
SCRATCH_PATH = "/scratch.txt"
ABSENT_PATH = "/memories/users/u1/ABSENT.md"
MEMORY_CONTENT = "# 用户 u1 记忆\n- 回复用中文，结论先行。\n"
SCRATCH_CONTENT = "# 临时草稿\n- 仅本次线程有效。\n"
NS_U1 = ("memories", "u1")
NS_U2 = ("memories", "u2")
def create_file_data(content: str) -> dict[str, Any]:
    return {"content": content, "encoding": "utf-8", "created_at": CREATED_AT, "modified_at": MODIFIED_AT}
@dataclass
class WriteResult:
    path: str = ""
@dataclass
class FileDownloadResponse:
    path: str
    content: bytes | None = None
    error: str | None = None
@dataclass
class Item:
    namespace: tuple[str, ...]
    key: str
    value: dict[str, Any]
class BaseStore:
    def __init__(self) -> None:
        self._data: dict[tuple[tuple[str, ...], str], Item] = {}
    def get(self, namespace: tuple[str, ...], key: str) -> Item | None:
        return self._data.get((namespace, key))
    def put(self, namespace: tuple[str, ...], key: str, value: dict[str, Any]) -> None:
        self._data[(namespace, key)] = Item(namespace=namespace, key=key, value=value)
    def keys(self, namespace: tuple[str, ...]) -> list[str]:
        return sorted(k for ns, k in self._data if ns == namespace)
class ThreadState:
    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        self.files: dict[str, Any] = {}
        self.pending: list[tuple[str, dict[str, Any]]] = []
        self.config = {"configurable": {CONFIG_KEY_READ: lambda _fresh: self.files, CONFIG_KEY_SEND: self.pending.extend}}
    def commit(self) -> None:
        for channel, update in self.pending:
            if channel == "files":
                self.files.update(update)
        self.pending.clear()
class Checkpointer:
    def __init__(self) -> None:
        self._snapshots: dict[str, dict[str, Any]] = {}
    def put(self, thread_id: str, state: dict[str, Any]) -> None:
        self._snapshots[thread_id] = dict(state)
    def get_tuple(self, thread_id: str) -> dict[str, Any] | None:
        snap = self._snapshots.get(thread_id)
        return dict(snap) if snap is not None else None
class StateBackend:
    name = "StateBackend"
    def __init__(self, state: ThreadState) -> None:
        self._state = state
    def _get_config(self) -> dict[str, Any]:
        return self._state.config
    def _read_files(self) -> dict[str, Any]:
        return self._get_config()["configurable"][CONFIG_KEY_READ](True) or {}
    def _send_files_update(self, update: dict[str, Any]) -> None:
        config = self._get_config()
        send = config["configurable"][CONFIG_KEY_SEND]
        send([("files", update)])
    def write(self, file_path: str, content: str) -> WriteResult:
        self._send_files_update({file_path: create_file_data(content)})
        return WriteResult(path=file_path)
    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        state_files = self._read_files()
        responses: list[FileDownloadResponse] = []
        for path in paths:
            file_data = state_files.get(path)
            if file_data is None:
                responses.append(FileDownloadResponse(path=path, content=None, error="file_not_found"))
                continue
            responses.append(FileDownloadResponse(path=path, content=file_data["content"].encode("utf-8"), error=None))
        return responses
class StoreBackend:
    name = "StoreBackend"
    def __init__(self, namespace: Callable[[Any], tuple[str, ...]], store: BaseStore) -> None:
        self._namespace = namespace
        self._store = store
    def _get_namespace(self, runtime: Any = None) -> tuple[str, ...]:
        return self._namespace(runtime)
    def _get_store(self) -> BaseStore:
        return self._store
    def write(self, file_path: str, content: str) -> WriteResult:
        store = self._get_store()
        namespace = self._get_namespace()
        store.put(namespace, file_path, create_file_data(content))
        return WriteResult(path=file_path)
    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        store = self._get_store()
        namespace = self._get_namespace()
        responses: list[FileDownloadResponse] = []
        for path in paths:
            item = store.get(namespace, path)
            if item is None:
                responses.append(FileDownloadResponse(path=path, content=None, error="file_not_found"))
                continue
            responses.append(FileDownloadResponse(path=path, content=item.value["content"].encode("utf-8"), error=None))
        return responses
def _route_for_path(default: Any, sorted_routes: list[tuple[str, Any]], path: str) -> tuple[Any, str, str | None]:
    for route_prefix, backend in sorted_routes:
        prefix_no_slash = route_prefix.rstrip("/")
        if path == prefix_no_slash:
            return backend, "/", route_prefix
        normalized_prefix = route_prefix if route_prefix.endswith("/") else f"{route_prefix}/"
        if path.startswith(normalized_prefix):
            suffix = path[len(normalized_prefix):]
            backend_path = f"/{suffix}" if suffix else "/"
            return backend, backend_path, route_prefix
    return default, path, None
def _route_for_path_bad_order(default: Any, routes: dict[str, Any], path: str) -> tuple[Any, str, str | None]:
    mixed = {"/": default, **routes}
    for route_prefix, backend in mixed.items():
        normalized_prefix = route_prefix if route_prefix.endswith("/") else f"{route_prefix}/"
        if path == route_prefix.rstrip("/") or path.startswith(normalized_prefix):
            suffix = path[len(normalized_prefix):]
            backend_path = f"/{suffix}" if suffix else "/"
            return backend, backend_path, route_prefix
    return default, path, None
class CompositeBackend:
    name = "CompositeBackend"
    def __init__(self, default: Any, routes: dict[str, Any]) -> None:
        self.default = default
        self.routes = routes
        self.sorted_routes = sorted(routes.items(), key=lambda x: len(x[0]), reverse=True)
        self.last_batches: dict[str, list[str]] = {}
    def _get_backend_and_key(self, key: str) -> tuple[Any, str]:
        backend, stripped_key, _route_prefix = _route_for_path(default=self.default, sorted_routes=self.sorted_routes, path=key)
        return backend, stripped_key
    def write(self, file_path: str, content: str) -> WriteResult:
        backend, stripped_key = self._get_backend_and_key(file_path)
        res = backend.write(stripped_key, content)
        if res.path is not None and stripped_key != file_path:
            res.path = file_path
        return res
    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        results: list[FileDownloadResponse | None] = [None] * len(paths)
        self.last_batches = {}
        backend_batches: dict[Any, list[tuple[int, str]]] = defaultdict(list)
        for idx, path in enumerate(paths):
            backend, stripped_path = self._get_backend_and_key(path)
            backend_batches[backend].append((idx, stripped_path))
        for backend, batch in backend_batches.items():
            indices, stripped_paths = zip(*batch, strict=False)
            self.last_batches[backend.name] = list(stripped_paths)
            batch_responses = backend.download_files(list(stripped_paths))
            for i, orig_idx in enumerate(indices):
                results[orig_idx] = FileDownloadResponse(path=paths[orig_idx], content=batch_responses[i].content if i < len(batch_responses) else None, error=batch_responses[i].error if i < len(batch_responses) else None)
        return results
class CompositeBackendWrongOrder(CompositeBackend):
    name = "CompositeBackendWrongOrder"
    def _get_backend_and_key(self, key: str) -> tuple[Any, str]:
        backend, stripped_key, _route_prefix = _route_for_path_bad_order(default=self.default, routes=self.routes, path=key)
        return backend, stripped_key
def build_context(thread_id: str, store: BaseStore, wrong_order: bool = False) -> dict[str, Any]:
    state = ThreadState(thread_id)
    state_backend = StateBackend(state)
    store_backend = StoreBackend(namespace=lambda _rt: NS_U1, store=store)
    cls = CompositeBackendWrongOrder if wrong_order else CompositeBackend
    composite = cls(default=state_backend, routes={"/memories/": store_backend})
    return {"state": state, "state_backend": state_backend, "store_backend": store_backend, "composite": composite}
def main() -> None:
    store = BaseStore()
    checkpointer = Checkpointer()
    results: dict[str, Any] = {}
    print("=== 1. _route_for_path：最长前缀优先与前缀剥离 ===")
    sb1 = StateBackend(ThreadState("route-demo"))
    st1 = StoreBackend(namespace=lambda _rt: NS_U1, store=store)
    routes = {"/memories/": st1, "/memories/global/": sb1}
    comp_demo = CompositeBackend(default=sb1, routes=routes)
    print("未排序的 routes 键顺序:", list(routes))
    print("按长度降序的 sorted_routes:", [(p, b.name) for p, b in comp_demo.sorted_routes])
    print("最长前缀是否排在前面:", comp_demo.sorted_routes[0][0] == "/memories/global/")
    for path in [MEMORY_PATH, GLOBAL_PATH, "/memories/", SCRATCH_PATH]:
        backend, stripped = comp_demo._get_backend_and_key(path)
        print(f"{path} -> {backend.name}, stripped={stripped}")
    b_mem, k_mem = comp_demo._get_backend_and_key(MEMORY_PATH)
    print("路由命中是否 StoreBackend:", b_mem is st1)
    print("剥离后路径是否为 /users/u1/MEMORY.md:", k_mem == "/users/u1/MEMORY.md")
    def worker(thread_id: str, action: str, wrong_order: bool = False) -> None:
        ctx = build_context(thread_id, store, wrong_order=wrong_order)
        comp = ctx["composite"]
        if action == "write":
            r_mem = comp.write(MEMORY_PATH, MEMORY_CONTENT)
            r_scratch = comp.write(SCRATCH_PATH, SCRATCH_CONTENT)
            ctx["state"].commit()
            checkpointer.put(thread_id, {"files": dict(ctx["state"].files)})
            results[thread_id] = {"ctx": ctx, "mem_write": r_mem.path, "scratch_write": r_scratch.path}
        else:
            responses = comp.download_files([MEMORY_PATH, SCRATCH_PATH])
            results[thread_id] = {"ctx": ctx, "responses": responses}
    t1 = threading.Thread(target=worker, args=("thread-1", "write"))
    t2 = threading.Thread(target=worker, args=("thread-2", "read"))
    t1.start()
    t1.join()
    t2.start()
    t2.join()
    print("=== 2. 真实双线程：线程1 写记忆与草稿，线程2 按同一 namespace 读 ===")
    print("线程1 write 记忆返回 path:", results["thread-1"]["mem_write"])
    print("线程1 write 草稿返回 path:", results["thread-1"]["scratch_write"])
    print("Store 中 namespace=('memories', 'u1') 的 key:", store.keys(NS_U1))
    print("线程1 state['files'] 键:", sorted(results["thread-1"]["ctx"]["state"].files))
    r_mem, r_scratch = results["thread-2"]["responses"]
    print("线程2 读 MEMORY.md 内容:", repr(r_mem.content.decode("utf-8") if r_mem.content else None), "error=", r_mem.error)
    print("线程2 读 scratch.txt 内容:", repr(r_scratch.content.decode("utf-8") if r_scratch.content else None), "error=", r_scratch.error)
    print("线程2 是否能读到线程1 写入的记忆:", r_mem.content == MEMORY_CONTENT.encode("utf-8"))
    print("线程2 是否读不到 /scratch.txt:", r_scratch.content is None and r_scratch.error == "file_not_found")
    print("两线程是否各用独立 state 字典:", results["thread-1"]["ctx"]["state"] is not results["thread-2"]["ctx"]["state"])
    print("两线程是否共用同一个 BaseStore 实例:", results["thread-1"]["ctx"]["store_backend"]._get_store() is results["thread-2"]["ctx"]["store_backend"]._get_store())
    print("=== 3. CompositeBackend.download_files：按后端分批、按原序合并 ===")
    comp_t2 = results["thread-2"]["ctx"]["composite"]
    paths = [SCRATCH_PATH, MEMORY_PATH, ABSENT_PATH]
    responses = comp_t2.download_files(paths)
    print("分批情况:", comp_t2.last_batches)
    print("返回路径列表:", [r.path for r in responses])
    print("各条 error:", [r.error for r in responses])
    print("返回顺序是否与输入顺序一致:", [r.path for r in responses] == paths)
    print("=== 4. checkpointer vs store：换线程后谁能读到 ===")
    print("checkpointer 线程1 快照中的 files 键:", sorted(checkpointer.get_tuple("thread-1")["files"]))
    print("checkpointer 换线程读线程1 的快照:", checkpointer.get_tuple("thread-2"))
    item = store.get(NS_U1, "/users/u1/MEMORY.md")
    print("store 换线程读 ('memories', 'u1') 的 document:", repr(item.value["content"] if item else None))
    print("checkpointer 换线程是否读不到该 state 快照:", checkpointer.get_tuple("thread-2") is None)
    print("store 换线程是否读得到该 document:", item is not None and item.value["content"] == MEMORY_CONTENT)
    print("=== 5. 反例：把默认后端判断放在路由之前 ===")
    wrong_results: dict[str, Any] = {}
    def wrong_worker(thread_id: str, action: str) -> None:
        ctx = build_context(thread_id, store, wrong_order=True)
        if action == "write":
            ctx["composite"].write(MEMORY_PATH, MEMORY_CONTENT)
            ctx["state"].commit()
            wrong_results[thread_id] = {"ctx": ctx}
        else:
            wrong_results[thread_id] = {"responses": ctx["composite"].download_files([MEMORY_PATH])}
    wt1 = threading.Thread(target=wrong_worker, args=("wrong-1", "write"))
    wt2 = threading.Thread(target=wrong_worker, args=("wrong-2", "read"))
    wt1.start()
    wt1.join()
    wt2.start()
    wt2.join()
    bad_backend, bad_stripped = wrong_results["wrong-1"]["ctx"]["composite"]._get_backend_and_key(MEMORY_PATH)
    print("错误顺序下 /memories/users/u1/MEMORY.md 命中:", bad_backend.name, "stripped=" + bad_stripped)
    print("错误顺序下线程1 state['files'] 键:", sorted(wrong_results["wrong-1"]["ctx"]["state"].files))
    bad_resp = wrong_results["wrong-2"]["responses"][0]
    print("错误顺序下线程2 是否读不到该记忆:", bad_resp.content is None and bad_resp.error == "file_not_found")
    print("正确顺序下线程2 是否读得到该记忆:", r_mem.content == MEMORY_CONTENT.encode("utf-8"))
    print("=== 6. namespace 隔离：不同用户同路径互不串读 ===")
    u1_store = StoreBackend(namespace=lambda _rt: NS_U1, store=store)
    u2_store = StoreBackend(namespace=lambda _rt: NS_U2, store=store)
    u1_resp = u1_store.download_files(["/users/u1/MEMORY.md"])[0]
    u2_resp = u2_store.download_files(["/users/u1/MEMORY.md"])[0]
    print("u1 namespace ('memories', 'u1') 读到:", repr(u1_resp.content.decode("utf-8") if u1_resp.content else None))
    print("u2 namespace ('memories', 'u2') 读到:", repr(u2_resp.content.decode("utf-8") if u2_resp.content else None))
    print("u2 是否读不到 u1 的记忆:", u2_resp.content is None and u2_resp.error == "file_not_found")
if __name__ == "__main__":
    main()
