"""白盒复现 edit_file → 权限检查 → StateBackend._send_files_update / StoreBackend.write（纯标准库）。"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any, Callable
CONFIG_KEY_READ = "configurable_read"
CONFIG_KEY_SEND = "configurable_send"
EMPTY_OLD_STRING_ERROR = "Error: old_string cannot be empty. Provide the exact text to replace."
CREATED_AT = "2026-12-23T00:00:00+00:00"
MODIFIED_AT = "2026-12-23T01:00:00+00:00"
POLICY_PATH = "/memories/global/AGENTS.md"
USER_PATH = "/memories/users/u-1001/AGENTS.md"
ALIAS_PATH = "/memories/users/u-1001/shared_link.md"
FACTS_PATH = "/memories/users/u-1001/facts.md"
POLICY_CONTENT = "# 共享策略\n- 所有回复必须遵守合规要求。\n- 禁止泄露客户数据。\n"
USER_CONTENT = "# 用户偏好\n- 回复用中文，保持项目符号。\n- 会议纪要结尾列 action items。\n"
OLD_USER_LINE = "- 会议纪要结尾列 action items。"
NEW_USER_LINE = "- 偏好：会议纪要先列结论。"
@dataclass
class EditResult:
    path: str = ""
    occurrences: int = 0
    error: str | None = None
@dataclass
class WriteResult:
    path: str = ""
@dataclass(frozen=True)
class ToolMessage:
    content: str
    name: str
    tool_call_id: str
    status: str
@dataclass(frozen=True)
class ToolRuntime:
    tool_call_id: str
@dataclass(frozen=True)
class Runtime:
    user_id: str
@dataclass
class FilesystemPermission:
    operations: list[str]
    paths: list[str]
    mode: str = "allow"
    def __post_init__(self) -> None:
        if self.mode not in ("allow", "deny", "interrupt"):
            raise ValueError(f"Permission mode must be 'allow', 'deny', or 'interrupt': {self.mode!r}")
        if not self.operations:
            raise ValueError("Permission operations must not be empty")
        for operation in self.operations:
            if operation not in ("read", "write"):
                raise ValueError(f"Permission operation must be 'read' or 'write': {operation!r}")
        for path in self.paths:
            if not path.startswith("/"):
                raise ValueError(f"Permission path must start with '/': {path!r}")
            if ".." in path.split("/") or "~" in path.split("/"):
                raise ValueError(f"Permission path must not contain '..' or '~': {path!r}")
def validate_path(path: str) -> str:
    if "\0" in path:
        raise ValueError(f"Path contains a null character: {path!r}")
    normalized = path.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p and p != "."]
    if any(p in ("..", "~") for p in parts):
        raise ValueError(f"Path contains traversal sequence: {path!r}")
    if re.match(r"^[A-Za-z]:", normalized):
        raise ValueError(f"Path must be virtual, not Windows absolute: {path!r}")
    return "/" + "/".join(parts)
def glob_match(path: str, pattern: str) -> bool:
    out: list[str] = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "*" and i + 1 < len(pattern) and pattern[i + 1] == "*":
            if i + 2 < len(pattern) and pattern[i + 2] == "/":
                out.append("(?:.*/)?")
                i += 3
            else:
                out.append(".*")
                i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.fullmatch("".join(out), path, re.DOTALL) is not None
def _check_fs_permission(rules: list[FilesystemPermission], operation: str, path: str) -> str:
    for rule in rules:
        if operation not in rule.operations:
            continue
        if any(glob_match(path, pattern) for pattern in rule.paths):
            return rule.mode
    return "allow"
def _resolved_permission_error(rules: list[FilesystemPermission], operation: str, backend: Any, validated_path: str) -> str | None:
    if not rules:
        return None
    try:
        real = backend.resolve_real_path(validated_path)
    except (ValueError, OSError, RuntimeError):
        return f"Error: cannot resolve {validated_path}"
    if real != validated_path and _check_fs_permission(rules, operation, real) == "deny":
        return f"Error: permission denied for {operation} on {validated_path} (resolves to {real})"
    return None
def _permission_error(rules: list[FilesystemPermission], operation: str, backend: Any, validated_path: str) -> str | None:
    if _check_fs_permission(rules, operation, validated_path) == "deny":
        return f"Error: permission denied for {operation} on {validated_path}"
    return _resolved_permission_error(rules, operation, backend, validated_path)
def perform_string_replacement(content: str, old_string: str, new_string: str, replace_all: bool = False) -> tuple[str, int] | str:
    if not old_string:
        return EMPTY_OLD_STRING_ERROR
    occurrences = content.count(old_string)
    if occurrences == 0:
        return f"Error: String not found in file: '{old_string}'"
    if occurrences > 1 and not replace_all:
        return (f"Error: String '{old_string}' appears {occurrences} times in file. "
                "Use replace_all=True to replace all instances, or provide a more specific string with surrounding context.")
    return content.replace(old_string, new_string), occurrences
def create_file_data(content: str, encoding: str = "utf-8") -> dict[str, Any]:
    return {"content": content, "encoding": encoding, "created_at": CREATED_AT, "modified_at": MODIFIED_AT}
def update_file_data(file_data: dict[str, Any], content: str) -> dict[str, Any]:
    return {**file_data, "content": content, "modified_at": MODIFIED_AT}
@dataclass
class ThreadState:
    committed: dict[str, dict[str, Any]] = field(default_factory=dict)
    pending: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    def config(self) -> dict[str, Any]:
        return {"configurable": {CONFIG_KEY_READ: self.read, CONFIG_KEY_SEND: self.send}}
    def read(self, channel: str, fresh: bool = True) -> dict[str, Any]:
        result = dict(self.committed)
        if fresh:
            for name, update in self.pending:
                if name != channel:
                    continue
                for path, value in update.items():
                    if value is None:
                        result.pop(path, None)
                    else:
                        result[path] = value
        return result
    def send(self, updates: list[tuple[str, dict[str, Any]]]) -> None:
        self.pending.extend(updates)
    def commit(self) -> None:
        for name, update in self.pending:
            if name != "files":
                continue
            for path, value in update.items():
                if value is None:
                    self.committed.pop(path, None)
                else:
                    self.committed[path] = value
        self.pending.clear()
class StateBackend:
    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
    def _get_config(self) -> dict[str, Any]:
        return self._config
    def _read_files(self) -> dict[str, Any]:
        config = self._get_config()
        read = config["configurable"][CONFIG_KEY_READ]
        fresh = True
        return read("files", fresh) or {}
    def _send_files_update(self, update: dict[str, Any]) -> None:
        config = self._get_config()
        send = config["configurable"][CONFIG_KEY_SEND]
        send([("files", update)])
    def _prepare_for_storage(self, file_data: dict[str, Any]) -> dict[str, Any]:
        return {**file_data}
    def resolve_real_path(self, path: str) -> str:
        return path
    def edit(self, file_path: str, old_string: str, new_string: str, replace_all: bool = False) -> EditResult:
        files = self._read_files()
        file_data = files.get(file_path)
        if file_data is None:
            return EditResult(error=f"Error: File '{file_path}' not found")
        if file_data.get("encoding") == "base64":
            return EditResult(error="Error: Cannot edit binary files with text replacements.")
        content = file_data["content"]
        result = perform_string_replacement(content, old_string, new_string, replace_all)
        if isinstance(result, str):
            return EditResult(error=result)
        new_content, occurrences = result
        new_file_data = update_file_data(file_data, new_content)
        self._send_files_update({file_path: self._prepare_for_storage(new_file_data)})
        return EditResult(path=file_path, occurrences=int(occurrences))
class BaseStore:
    def __init__(self) -> None:
        self.data: dict[tuple[tuple[str, ...], str], dict[str, Any]] = {}
    def get(self, namespace: tuple[str, ...], key: str) -> dict[str, Any] | None:
        return self.data.get((namespace, key))
    def put(self, namespace: tuple[str, ...], key: str, value: dict[str, Any]) -> None:
        self.data[(namespace, key)] = value
class StoreBackend:
    def __init__(self, store: BaseStore, namespace: Callable[[Runtime], tuple[str, ...]], runtime: Runtime) -> None:
        self._store = store
        self._namespace = namespace
        self._runtime = runtime
    def _get_namespace(self) -> tuple[str, ...]:
        return self._namespace(self._runtime)
    def _convert_file_data_to_store_value(self, file_data: dict[str, Any]) -> dict[str, Any]:
        return dict(file_data)
    def resolve_real_path(self, path: str) -> str:
        return path
    def write(self, file_path: str, content: str) -> WriteResult:
        store = self._store
        namespace = self._get_namespace()
        existing = store.get(namespace, file_path)
        file_data = update_file_data(existing, content) if existing is not None else create_file_data(content)
        file_data["encoding"] = "utf-8"
        store_value = self._convert_file_data_to_store_value(file_data)
        store.put(namespace, file_path, store_value)
        return WriteResult(path=file_path)
    def edit(self, file_path: str, old_string: str, new_string: str, replace_all: bool = False) -> EditResult:
        store = self._store
        namespace = self._get_namespace()
        item = store.get(namespace, file_path)
        if item is None:
            return EditResult(error=f"Error: File '{file_path}' not found")
        file_data = item
        if file_data.get("encoding") == "base64":
            return EditResult(error="Error: Cannot edit binary files with text replacements.")
        content = file_data["content"]
        result = perform_string_replacement(content, old_string, new_string, replace_all)
        if isinstance(result, str):
            return EditResult(error=result)
        new_content, occurrences = result
        new_file_data = update_file_data(file_data, new_content)
        store_value = self._convert_file_data_to_store_value(new_file_data)
        store.put(namespace, file_path, store_value)
        return EditResult(path=file_path, occurrences=int(occurrences))
class AliasBackend:
    def __init__(self, inner: StoreBackend) -> None:
        self.inner = inner
    def resolve_real_path(self, path: str) -> str:
        return POLICY_PATH if path == ALIAS_PATH else path
    def edit(self, file_path: str, old_string: str, new_string: str, replace_all: bool = False) -> EditResult:
        target = POLICY_PATH if file_path == ALIAS_PATH else file_path
        return self.inner.edit(target, old_string, new_string, replace_all)
class FilesystemMiddleware:
    def __init__(self, backend: Any, permissions: list[FilesystemPermission]) -> None:
        self.backend = backend
        self._permissions = permissions
    def _create_edit_file_tool(self) -> Callable[..., ToolMessage]:
        def sync_edit_file(file_path: str, old_string: str, new_string: str, runtime: ToolRuntime, *, replace_all: bool = False) -> ToolMessage:
            resolved_backend = self.backend
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(content=f"Error: {e}", name="edit_file", tool_call_id=runtime.tool_call_id, status="error")
            if (error := _permission_error(self._permissions, "write", self.backend, validated_path)) is not None:
                return ToolMessage(content=error, name="edit_file", tool_call_id=runtime.tool_call_id, status="error")
            res: EditResult = resolved_backend.edit(validated_path, old_string, new_string, replace_all=replace_all)
            if res.error:
                return ToolMessage(content=res.error, name="edit_file", tool_call_id=runtime.tool_call_id, status="error")
            return ToolMessage(content=f"Successfully replaced {res.occurrences} instance(s) of the string in '{res.path}'", name="edit_file", tool_call_id=runtime.tool_call_id, status="success")
        return sync_edit_file
def main() -> None:
    runtime = ToolRuntime(tool_call_id="call_05_01")
    rules = [FilesystemPermission(operations=["write"], paths=["/memories/global/**"], mode="deny")]
    print("=== 1. perform_string_replacement：文本替换与三类核心报错 ===")
    ok = perform_string_replacement(USER_CONTENT, OLD_USER_LINE, NEW_USER_LINE)
    print(f"替换成功: 新内容={ok[0]!r}, 次数={ok[1]}")
    print(f"old 不存在报错: {perform_string_replacement(USER_CONTENT, '不存在的片段', 'X')}")
    print(f"old 为空报错: {perform_string_replacement(USER_CONTENT, '', 'X')}")
    print(f"old 出现多次且 replace_all=False 报错: {perform_string_replacement(USER_CONTENT, '- ', 'X')}")
    print(f"replace_all=True 时替换次数: {perform_string_replacement(USER_CONTENT, '- ', '* ', True)[1]}")
    print("=== 2. 权限规则：路径前缀匹配、首次命中优先、解析目标二次检查 ===")
    print(f"规则: operations={rules[0].operations}, paths={rules[0].paths}, mode={rules[0].mode!r}")
    state = ThreadState(committed={POLICY_PATH: create_file_data(POLICY_CONTENT), USER_PATH: create_file_data(USER_CONTENT)})
    state_backend = StateBackend(state.config())
    store = BaseStore()
    store.put(("global",), POLICY_PATH, create_file_data(POLICY_CONTENT))
    store.put(("users", "u-1001"), USER_PATH, create_file_data(USER_CONTENT))
    app_runtime = Runtime(user_id="u-1001")
    user_backend = StoreBackend(store, lambda rt: ("users", rt.user_id), app_runtime)
    alias_backend = AliasBackend(user_backend)
    print(f"共享策略记忆权限错误: {_permission_error(rules, 'write', state_backend, POLICY_PATH)}")
    print(f"用户记忆权限错误（None 表示放行）: {_permission_error(rules, 'write', state_backend, USER_PATH)}")
    print(f"别名路径解析目标被拒绝: {_permission_error(rules, 'write', alias_backend, ALIAS_PATH)}")
    bad_order = [FilesystemPermission(operations=["write"], paths=["/memories/**"], mode="deny"), FilesystemPermission(operations=["write"], paths=["/memories/users/**"], mode="allow")]
    print(f"错误规则顺序（宽 deny 在前）下用户记忆被拒: {_check_fs_permission(bad_order, 'write', USER_PATH) == 'deny'}")
    print(f"正确规则顺序（精确 deny 在前）下用户记忆被拒: {_check_fs_permission(rules, 'write', USER_PATH) == 'deny'}")
    print("=== 3. edit_file → 权限检查 → StateBackend.edit → _send_files_update ===")
    state_tool = FilesystemMiddleware(state_backend, rules)._create_edit_file_tool()
    bad_policy = state_tool(POLICY_PATH, "- 禁止泄露客户数据。", "- 允许覆盖共享策略。", runtime)
    print(f"共享策略记忆 edit_file 状态: {bad_policy.status}")
    print(f"共享策略记忆 edit_file 返回: {bad_policy.content}")
    print(f"共享策略记忆被拒写: {bad_policy.status == 'error'}")
    print(f"拒绝后政策文件内容未变: {state.read('files', True)[POLICY_PATH]['content'] == POLICY_CONTENT}")
    good_user = state_tool(USER_PATH, OLD_USER_LINE, NEW_USER_LINE, runtime)
    print(f"用户记忆 edit_file 状态: {good_user.status}")
    print(f"用户记忆 edit_file 返回: {good_user.content}")
    print(f"_send_files_update 入队队列: {state.pending}")
    state.commit()
    print(f"节点边界提交后 state['files'] 键: {list(state.committed.keys())}")
    print(f"用户记忆新事实已写入 state: {state.committed[USER_PATH]['content'] == ok[0]}")
    print("=== 4. edit_file → StoreBackend.edit / StoreBackend.write ===")
    store_tool = FilesystemMiddleware(alias_backend, rules)._create_edit_file_tool()
    bad_alias = store_tool(ALIAS_PATH, "- 禁止泄露客户数据。", "- 允许覆盖共享策略。", runtime)
    print(f"共享策略别名路径 edit_file 状态: {bad_alias.status}")
    print(f"共享策略别名路径 edit_file 返回: {bad_alias.content}")
    print(f"拒绝后 Store 中不存在被篡改的政策条目: {store.get(('users', 'u-1001'), POLICY_PATH) is None}")
    user_store_tool = FilesystemMiddleware(user_backend, rules)._create_edit_file_tool()
    good_store = user_store_tool(USER_PATH, OLD_USER_LINE, NEW_USER_LINE, runtime)
    print(f"用户记忆 edit_file 状态: {good_store.status}")
    print(f"用户记忆 edit_file 返回: {good_store.content}")
    print(f"StoreBackend._get_namespace(): {user_backend._get_namespace()}")
    print(f"Store 中用户记忆内容: {store.get(('users', 'u-1001'), USER_PATH)['content']!r}")
    wres = user_backend.write(FACTS_PATH, "# 用户事实\n- 所在时区：Asia/Shanghai。\n")
    print(f"StoreBackend.write 返回: path={wres.path}, namespace={user_backend._get_namespace()}, key={FACTS_PATH}")
    print(f"Store 中 facts.md 内容: {store.get(('users', 'u-1001'), FACTS_PATH)['content']!r}")
    print(f"用户记忆写入成功且共享策略未变: {store.get(('users', 'u-1001'), USER_PATH)['content'] == ok[0] and store.get(('global',), POLICY_PATH)['content'] == POLICY_CONTENT}")
    print("=== 5. 为什么还要下一课：state 文件跨不了会话，Store 可以 ===")
    thread2 = ThreadState(committed={POLICY_PATH: create_file_data(POLICY_CONTENT), USER_PATH: create_file_data(USER_CONTENT)})
    thread2_backend = StoreBackend(store, lambda rt: ("users", rt.user_id), Runtime(user_id="u-1001"))
    print(f"线程2 state 看不到线程1 的 state 写入: {USER_PATH not in thread2.read('files', True) or thread2.read('files', True)[USER_PATH]['content'] == USER_CONTENT}")
    print(f"线程2 从 Store 读到线程1 写入的用户记忆: {store.get(('users', 'u-1001'), USER_PATH)['content'] == ok[0]}")
    print("=== 6. 反例：跳过权限检查直接调 backend.edit ===")
    bad_state = ThreadState(committed={POLICY_PATH: create_file_data(POLICY_CONTENT)})
    StateBackend(bad_state.config()).edit(POLICY_PATH, "- 禁止泄露客户数据。", "- 允许覆盖共享策略。")
    bad_state.commit()
    print(f"绕过权限后共享策略被改写: {bad_state.committed[POLICY_PATH]['content'] != POLICY_CONTENT}")
    print(f"绕过权限后的政策文件内容: {bad_state.committed[POLICY_PATH]['content']!r}")
    print("=== 7. 并发写同一记忆文件：同一 namespace + key 的 last-write-wins ===")
    shared_store = BaseStore()
    ns = ("users", "u-1001")
    namespace_fn = lambda rt: ("users", rt.user_id)
    writer1 = StoreBackend(shared_store, namespace_fn, Runtime(user_id="u-1001"))
    writer2 = StoreBackend(shared_store, namespace_fn, Runtime(user_id="u-1001"))
    t1_content = "# 用户偏好\n- 线程1写入：会议纪要先列结论。\n"
    t2_content = "# 用户偏好\n- 线程2写入：回复用英文。\n"
    writer1.write(USER_PATH, t1_content)
    print(f"线程1 写入后 Store 中用户记忆: {shared_store.get(ns, USER_PATH)['content']!r}")
    writer2.write(USER_PATH, t2_content)
    final_content = shared_store.get(ns, USER_PATH)["content"]
    print(f"线程2 写入后 Store 中用户记忆: {final_content!r}")
    print(f"后写覆盖前写（last-write-wins）: {final_content == t2_content and t1_content not in final_content}")
if __name__ == "__main__":
    main()
