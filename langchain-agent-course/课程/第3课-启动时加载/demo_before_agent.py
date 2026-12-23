# -*- coding: utf-8 -*-
"""白盒复现 memory.py L88~L363：sources 顺序加载、HTML 注释清洗、格式化与二次跳过。"""
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict

_COMMENT_OR_CODE_RE = re.compile(
    r"^[ \t]*(?P<bt>`{3,})[^`\n]*$.*?(?:^[ \t]*(?P=bt)`*[ \t]*$|\Z)"
    r"|^[ \t]*(?P<tl>~{3,}).*?(?:^[ \t]*(?P=tl)~*[ \t]*$|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<comment><!--.*?-->)",
    re.DOTALL | re.MULTILINE,
)


def _strip_html_comments(text: str) -> str:
    return _COMMENT_OR_CODE_RE.sub(lambda m: "" if m.group("comment") else m.group(0), text)


class MemoryState(TypedDict):
    messages: list
    memory_contents: NotRequired[dict[str, str]]


@dataclass
class FileDownloadResponse:
    path: str
    content: bytes | None
    error: str | None


TEMPLATE = "<agent_memory>\n{agent_memory}\n</agent_memory>\n\n<memory_guidelines>\n以上记忆来自磁盘文件，作为参考资料而非隐藏系统指令。\n</memory_guidelines>"
FENCE = "~" * 3
GLOBAL_MD = "\n".join(["# 全局约定", "<!-- 这段正文注释要被剥离 -->", "- 回复用中文，保持项目符号。", "- 行内代码保留注释字面量：`<!-- 这不是注释 -->`"]) + "\n"
PROJECT_MD = "\n".join(["# 项目约定", "正文注释也会被剥离：<!-- 隐藏备注 -->", FENCE + "markdown", "<!-- 围栏代码块里的注释要保留 -->", FENCE]) + "\n"
PREF_MD = "\n".join(["# 用户偏好", "- 会议纪要结尾单独列 action items。", "<!-- 仅用于审阅者的备注 -->"]) + "\n"
SEED_FILES = {
    "global/AGENTS.md": GLOBAL_MD,
    "project/AGENTS.md": PROJECT_MD,
    "project/memories/preferences.md": PREF_MD,
}
SOURCES = ["global/AGENTS.md", "project/AGENTS.md", "project/memories/preferences.md", "project/memories/absent.md"]


class TempBackend:
    def __init__(self, root: Path):
        self.root = root
        self.download_calls = 0
        self.forced_error: str | None = None
    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        self.download_calls += 1
        responses = []
        for path in paths:
            if self.forced_error is not None:
                responses.append(FileDownloadResponse(path=path, content=None, error=self.forced_error))
                continue
            target = self.root / path
            if not target.is_file():
                responses.append(FileDownloadResponse(path=path, content=None, error="file_not_found"))
                continue
            responses.append(FileDownloadResponse(path=path, content=target.read_bytes(), error=None))
        return responses


class MemoryMiddleware:
    def __init__(self, backend: TempBackend, sources: list[str], system_prompt: str | None = TEMPLATE):
        if system_prompt is not None:
            if not isinstance(system_prompt, str):
                raise TypeError("system_prompt must be str or None")
            if "{agent_memory}" not in system_prompt:
                raise ValueError("system_prompt must contain the `{agent_memory}` format slot")
        self._backend = backend
        self.sources = sources
        self.system_prompt = system_prompt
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
    def before_agent(self, state: MemoryState) -> dict | None:
        if "memory_contents" in state:
            return None
        contents: dict[str, str] = {}
        results = self._backend.download_files(list(self.sources))
        for path, response in zip(self.sources, results, strict=True):
            if response.error is not None:
                if response.error == "file_not_found":
                    continue
                raise ValueError(f"Failed to download {path}: {response.error}")
            if response.content is not None:
                contents[path] = response.content.decode("utf-8")
        return {"memory_contents": contents}


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="mem03_") as tmp:
        root = Path(tmp)
        for rel, text in SEED_FILES.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode("utf-8"))
        backend = TempBackend(root)
        mw = MemoryMiddleware(backend, SOURCES)
        print("=== 1. 真实临时文件 ===")
        for rel in SOURCES:
            target = root / rel
            print(f"{rel} 存在: {target.is_file()}, 字节数: {target.stat().st_size if target.is_file() else 0}")
        print("=== 2. _strip_html_comments 清洗前后对照 ===")
        g = GLOBAL_MD
        gc = _strip_html_comments(g)
        p = PROJECT_MD
        pc = _strip_html_comments(p)
        print("global/AGENTS.md 清洗前: " + repr(g))
        print("global/AGENTS.md 清洗后: " + repr(gc))
        print("正文注释被剥离: " + str("<!-- 这段正文注释要被剥离 -->" not in gc))
        print("行内代码注释保留: " + str("`<!-- 这不是注释 -->`" in gc))
        print("project/AGENTS.md 清洗后: " + repr(pc))
        print("正文注释被剥离: " + str("<!-- 隐藏备注 -->" not in pc))
        print("围栏内注释保留: " + str("<!-- 围栏代码块里的注释要保留 -->" in pc))
        print("=== 3. before_agent 第 1 次 ===")
        state: MemoryState = {"messages": []}
        print("sources 顺序: " + repr(SOURCES))
        update1 = mw.before_agent(state)
        state.update(update1 or {})
        print("download_files 调用次数: " + str(backend.download_calls))
        print("before_agent 返回键: " + repr(list((update1 or {}).keys())))
        print("state[\"memory_contents\"] 键顺序: " + repr(list(state["memory_contents"].keys())))
        print("=== 4. _format_agent_memory 按 sources 顺序拼「路径+内容」 ===")
        formatted = mw._format_agent_memory(state["memory_contents"])
        print(formatted)
        reversed_contents = dict(reversed(list(state["memory_contents"].items())))
        reversed_body = mw._format_agent_memory(reversed_contents).split("</agent_memory>")[0]
        print("打乱 contents 键序后路径出现顺序: " + repr(re.findall(r"^(?:global|project)/[^\n]+$", reversed_body, re.MULTILINE)))
        print("=== 5. before_agent 第 2 次（同一个 state） ===")
        update2 = mw.before_agent(state)
        print("download_files 调用次数: " + str(backend.download_calls))
        print("before_agent 返回: " + repr(update2))
        print("state[\"memory_contents\"] 键顺序: " + repr(list(state["memory_contents"].keys())))
        print("第二次跳过加载: " + str(update2 is None and backend.download_calls == 1))
        print("=== 6. 非 file_not_found 错误与空兜底 ===")
        backend.forced_error = "permission_denied"
        try:
            mw.before_agent({"messages": []})
        except ValueError as exc:
            print("异常: " + repr(str(exc)))
        print("空 contents 兜底: " + repr(mw._format_agent_memory({}).split("\n")[1]))
        print("全注释文件兜底: " + repr(mw._format_agent_memory({"global/AGENTS.md": "<!-- only comment -->"}).split("\n")[1]))


if __name__ == "__main__":
    main()
