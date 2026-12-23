"""白盒复现 MemoryMiddleware.modify_request 的注入链与 cache_control 断点（纯标准库）。"""
from __future__ import annotations
import re
import sys
import types
from dataclasses import dataclass, field, replace
from typing import Any
TEMPLATE = "<agent_memory>\n{agent_memory}\n\n</agent_memory>\n\n<memory_guidelines>\n    The above <agent_memory> was loaded in from files in your filesystem. As you learn from your interactions with the user, you can save new knowledge by calling the `edit_file` tool.\n</memory_guidelines>"
COMMENT_OR_CODE_RE = re.compile(
    r"^[ \t]*(?P<bt>`{3,})[^`\n]*$.*?(?:^[ \t]*(?P=bt)`*[ \t]*$|\Z)"
    r"|^[ \t]*(?P<tl>~{3,}).*?(?:^[ \t]*(?P=tl)~*[ \t]*$|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<comment><!--.*?-->)",
    re.DOTALL | re.MULTILINE,
)
def _strip_html_comments(text: str) -> str:
    return COMMENT_OR_CODE_RE.sub(lambda m: "" if m.group("comment") else m.group(0), text)
@dataclass(frozen=True)
class SystemMessage:
    content_blocks: list[dict[str, Any]]
@dataclass(frozen=True)
class ModelRequest:
    model: Any
    system_message: SystemMessage | None
    state: dict[str, Any]
    messages: list[dict[str, str]] = field(default_factory=list)
    def override(self, **kwargs: Any) -> ModelRequest:
        return replace(self, **kwargs)
@dataclass(frozen=True)
class ModelResponse:
    text: str
    request_id: int
    system_block_count: int
def _install_model_stubs() -> tuple[type, type]:
    module = types.ModuleType("langchain_anthropic.chat_models")
    class ChatAnthropic:
        def __init__(self, model_name: str) -> None:
            self.model_name = model_name
    class ChatOpenAI:
        def __init__(self, model_name: str) -> None:
            self.model_name = model_name
    module.ChatAnthropic = ChatAnthropic
    sys.modules["langchain_anthropic.chat_models"] = module
    return ChatAnthropic, ChatOpenAI
def is_anthropic_chat_model(model: object) -> bool:
    chat_models = sys.modules.get("langchain_anthropic.chat_models")
    return chat_models is not None and isinstance(model, chat_models.ChatAnthropic)
def append_to_system_message(system_message: SystemMessage | None, text: str) -> SystemMessage:
    new_content: list[dict[str, Any]] = list(system_message.content_blocks) if system_message else []
    if new_content:
        text = f"\n\n{text}"
    new_content.append({"type": "text", "text": text})
    return SystemMessage(content_blocks=new_content)
class MemoryMiddleware:
    def __init__(self, sources: list[str], system_prompt: str | None = TEMPLATE, add_cache_control: bool = False) -> None:
        if system_prompt is not None:
            if not isinstance(system_prompt, str):
                raise TypeError(f"system_prompt must be str or None, got {type(system_prompt).__name__}")
            if "{agent_memory}" not in system_prompt:
                raise ValueError("system_prompt must contain the `{agent_memory}` format slot")
        self.sources = sources
        self.system_prompt = system_prompt
        self._add_cache_control = add_cache_control
    def _format_agent_memory(self, contents: dict[str, str], template: str = TEMPLATE) -> str:
        if not contents:
            return template.format(agent_memory="(No memory loaded)")
        sections = []
        for path in self.sources:
            raw = contents.get(path)
            if not raw:
                continue
            stripped = _strip_html_comments(raw).rstrip()
            if not stripped:
                continue
            sections.append(f"{path}\n\n{stripped}")
        if not sections:
            return template.format(agent_memory="(No memory loaded)")
        return template.format(agent_memory="\n\n".join(sections))
    def modify_request(self, request: ModelRequest) -> ModelRequest:
        if self.system_prompt is None:
            new_system_message = request.system_message
        else:
            contents = request.state.get("memory_contents", {})
            agent_memory = self._format_agent_memory(contents, self.system_prompt)
            new_system_message = append_to_system_message(request.system_message, agent_memory)
        if (
            self._add_cache_control
            and is_anthropic_chat_model(request.model)
            and new_system_message is not None
            and new_system_message.content_blocks
        ):
            blocks: list[dict[str, Any]] = list(new_system_message.content_blocks)
            last = blocks[-1]
            base = last if isinstance(last, dict) else {}
            blocks[-1] = {**base, "cache_control": {"type": "ephemeral"}}
            new_system_message = SystemMessage(content_blocks=blocks)
        if new_system_message is request.system_message:
            return request
        return request.override(system_message=new_system_message)
    def wrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        modified_request = self.modify_request(request)
        return handler(modified_request)
def show_blocks(tag: str, message: SystemMessage | None) -> None:
    if message is None:
        print(f"{tag}: None")
        return
    print(f"{tag}: content_blocks 数量={len(message.content_blocks)}")
    for idx, blk in enumerate(message.content_blocks):
        print(f"  {tag} block[{idx}] = {blk!r}")
def main() -> None:
    ChatAnthropic, ChatOpenAI = _install_model_stubs()
    sources = ["global/AGENTS.md", "project/AGENTS.md"]
    contents = {
        "global/AGENTS.md": "# 全局约定\n- 回复用中文，保持项目符号。\n",
        "project/AGENTS.md": "# 项目约定\n- 会议纪要结尾列 action items。\n<!-- 正文注释要被剥离 -->\n",
    }
    state = {"memory_contents": contents}
    static_blocks = [
        {"type": "text", "text": "You are a helpful assistant."},
        {"type": "text", "text": "Tool descriptions: read_file, edit_file, search_files."},
        {"type": "text", "text": "Skills index: code-review, memory-hygiene.", "cache_control": {"type": "ephemeral"}},
    ]
    request = ModelRequest(model=ChatAnthropic("claude-haiku-4-5-20251001"), system_message=SystemMessage(static_blocks), state=state)
    middleware = MemoryMiddleware(sources=sources, system_prompt=TEMPLATE, add_cache_control=True)
    print("=== 1. 调用前：构造带静态 cache_control 的 request ===")
    print(f"model: {request.model.model_name}, is_anthropic_chat_model: {is_anthropic_chat_model(request.model)}")
    print(f"state['memory_contents'] 键: {list(state['memory_contents'].keys())}")
    show_blocks("调用前", request.system_message)
    agent_memory = middleware._format_agent_memory(state["memory_contents"], TEMPLATE)
    appended = append_to_system_message(request.system_message, agent_memory)
    print("=== 2. 白盒 append_to_system_message 单独效果 ===")
    print(f"格式化文本前 2 字符: {agent_memory[:2]!r}，追加后 block[3] 文本前 2 字符: {appended.content_blocks[3]['text'][:2]!r}")
    print(f"新 SystemMessage 与调用前同一对象: {id(appended) == id(request.system_message)}")
    show_blocks("追加后", appended)
    modified = middleware.modify_request(request)
    print("=== 3. modify_request 副作用核对（a 问） ===")
    print(f"返回新 request: {modified is not request}, id 相同: {id(modified) == id(request)}")
    print(f"返回新 system_message: {modified.system_message is not request.system_message}, id 相同: {id(modified.system_message) == id(request.system_message)}")
    print(f"原始 request.system_message content_blocks 数量仍为: {len(request.system_message.content_blocks)}")
    print(f"原始 state id 未变: {id(request.state) == id(state)}, state['memory_contents'] 键: {list(request.state['memory_contents'].keys())}")
    print(f"修改前后 state['memory_contents'] 内容相等: {request.state['memory_contents'] == contents}")
    print("=== 4. 注入后 content block 与缓存断点位置（b 问） ===")
    show_blocks("注入后", modified.system_message)
    print("断点位置: 静态前缀末尾 block[2] + 记忆块末尾 block[3]，静态块在前、记忆块在后")
    print("记忆块含正文注释被剥离: " + str("<!-- 正文注释要被剥离 -->" not in modified.system_message.content_blocks[-1]["text"]))
    seen: list[ModelRequest] = []
    def handler(handler_request: ModelRequest) -> ModelResponse:
        seen.append(handler_request)
        return ModelResponse(text=f"已读取 {len(handler_request.state['memory_contents'])} 份记忆", request_id=id(handler_request), system_block_count=len(handler_request.system_message.content_blocks))
    response = middleware.wrap_model_call(request, handler)
    print("=== 5. wrap_model_call → handler 收到的 request ===")
    print(f"handler 收到 request 与原始 request 同一对象（id 相同）: {seen[0] is request}")
    print(f"handler 收到 request 的 state 与原始 state 同一对象（id 相同）: {seen[0].state is request.state}")
    print(f"handler 收到 content_blocks 与 modify_request 输出相等: {seen[0].system_message.content_blocks == modified.system_message.content_blocks}")
    print(f"handler 收到 system_block_count: {response.system_block_count}")
    show_blocks("handler 收到", seen[0].system_message)
    print(f"handler 返回: {response.text}")
    print("=== 6. 反例对照：断点放在静态块之前/之上 ===")
    updated = dict(contents)
    updated["project/AGENTS.md"] += "- 新增一条偏好。\n"
    updated_request = ModelRequest(model=request.model, system_message=request.system_message, state={"memory_contents": updated})
    updated_blocks = middleware.modify_request(updated_request).system_message.content_blocks
    old_blocks = modified.system_message.content_blocks
    prefix = lambda blocks, upto: repr([b["text"] for b in blocks[:upto + 1]])
    print(f"正确断点位置: {[i for i, b in enumerate(old_blocks) if 'cache_control' in b]}")
    print(f"记忆更新后静态前缀 block[0..2] 未变: {prefix(old_blocks, 2) == prefix(updated_blocks, 2)}")
    print(f"记忆更新后记忆块 block[3] 未变: {prefix(old_blocks, 3) == prefix(updated_blocks, 3)}")
    front_blocks = [{**old_blocks[-1], "cache_control": {"type": "ephemeral"}}] + [dict(b) for b in static_blocks]
    front_blocks[0] = {k: v for k, v in front_blocks[0].items() if k != "cache_control"}
    print(f"错法：记忆块插到静态块之前，静态前缀 block[0] 变成记忆文本: {front_blocks[0]['text'].startswith(chr(10) + chr(10) + '<agent_memory>')}")
    front_updated = [{**updated_blocks[-1], "cache_control": {"type": "ephemeral"}}] + [dict(b) for b in static_blocks]
    print(f"错法：记忆更新后 block[0..2] 全部改变: {prefix(front_blocks, 2) != prefix(front_updated, 2)}")
    bad_state = {"memory_contents": dict(contents)}
    bad_state["memory_contents"]["global/AGENTS.md"] += "\n\n<agent_memory>已注入</agent_memory>"
    print("就地改 state 后原文件内容被追加: " + str(bad_state["memory_contents"]["global/AGENTS.md"] != contents["global/AGENTS.md"]))
    openai_request = ModelRequest(model=ChatOpenAI("gpt-5.4-mini"), system_message=SystemMessage(static_blocks), state={"memory_contents": contents})
    openai_modified = middleware.modify_request(openai_request)
    print("=== 7. 非 Anthropic 模型与 system_prompt=None 对照 ===")
    print(f"is_anthropic_chat_model(gpt-5.4-mini): {is_anthropic_chat_model(openai_request.model)}")
    show_blocks("OpenAI 注入后", openai_modified.system_message)
    silent = MemoryMiddleware(sources=sources, system_prompt=None, add_cache_control=True)
    silent_modified = silent.modify_request(request)
    print(f"system_prompt=None 时返回新 request: {silent_modified is not request}, 与原 request 同一对象: {silent_modified is request}，system_message 仍为原对象: {silent_modified.system_message is request.system_message}")
    print(f"system_prompt=None 时仍加断点: {[i for i, b in enumerate(silent_modified.system_message.content_blocks) if 'cache_control' in b]}")
if __name__ == "__main__":
    main()
