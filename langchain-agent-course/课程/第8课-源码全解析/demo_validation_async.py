# -*- coding: utf-8 -*-
"""第 8 课补充白盒：trace_policy 模拟、__init__ 双校验、异步双入口（纯标准库）。"""
import asyncio
from dataclasses import dataclass
from demo_full_chain import (
    MEMORY_TEMPLATE,
    MISSING_PATH,
    POLICY_ORIGINAL,
    POLICY_PATH,
    SOURCES,
    USER_ORIGINAL,
    USER_PATH,
    DownloadResult,
    MemoryMiddleware,
    ModelRequest,
    StateBackend,
    SystemMessage,
)
OMIT_PAYLOAD = "omit_payload"
@dataclass(frozen=True)
class TracePolicyView:
    process_inputs: str
def validate_system_prompt(system_prompt):
    if system_prompt is not None:
        if not isinstance(system_prompt, str):
            msg = f"system_prompt must be str or None, got {type(system_prompt).__name__}"
            raise TypeError(msg)
        if "{agent_memory}" not in system_prompt:
            msg = "system_prompt must contain the `{agent_memory}` format slot"
            raise ValueError(msg)
    return system_prompt
class AsyncStateBackend(StateBackend):
    def __init__(self, files=None, forced_error=None):
        super().__init__(files)
        self.forced_error = forced_error
    async def adownload_files(self, paths):
        if self.forced_error is not None:
            return [DownloadResult(error=self.forced_error) for _ in paths]
        return self.download_files(paths)
class AsyncMemoryMiddleware(MemoryMiddleware):
    async def abefore_agent(self, state, runtime=None, config=None):
        if "memory_contents" in state:
            return None
        contents = {}
        results = await self._backend.adownload_files(list(self.sources))
        for path, response in zip(self.sources, results, strict=True):
            if response.error is not None:
                if response.error == "file_not_found":
                    continue
                raise ValueError(f"Failed to download {path}: {response.error}")
            if response.content is not None:
                contents[path] = response.content.decode("utf-8")
        return {"memory_contents": contents}
    async def awrap_model_call(self, request, handler):
        modified_request = self.modify_request(request)
        return await handler(modified_request)
def step0_trace_policy():
    print("=== 0. 追踪策略：trace_policy 属追踪配置，白盒模拟 process_inputs 决策 ===")
    default_policy = TracePolicyView(process_inputs=OMIT_PAYLOAD)
    print(f"默认 trace_policy.process_inputs: {default_policy.process_inputs}")
    default_inputs = None if default_policy.process_inputs == OMIT_PAYLOAD else list(SOURCES)
    default_event = {"hook": "before_agent", "inputs": default_inputs}
    print(f"默认 trace 事件是否记录钩子名: {'hook' in default_event}")
    print(f"默认 trace 事件是否记录输入载荷: {default_event['inputs'] is not None}")
    print(f"默认 trace 记录的输入载荷: {default_event['inputs']}")
    custom_policy = TracePolicyView(process_inputs="include_payload")
    custom_inputs = None if custom_policy.process_inputs == OMIT_PAYLOAD else list(SOURCES)
    custom_event = {"hook": "before_agent", "inputs": custom_inputs}
    print(f"覆盖后 trace 事件是否记录输入载荷: {custom_event['inputs'] is not None}")
    print(f"覆盖后 trace 记录的来源路径数: {len(custom_event['inputs'] or [])}")
def step1_init_validation():
    print("=== 1. 构造双校验：TypeError / ValueError / 合法模板 / None ===")
    cases = [
        ("非 str 整数 123", 123, "TypeError"),
        ("缺插槽字符串 no slot", "no slot", "ValueError"),
        ("含 {agent_memory} 模板", MEMORY_TEMPLATE, "ok"),
        ("None 跳过注入片段", None, "ok"),
    ]
    for label, value, want in cases:
        try:
            validate_system_prompt(value)
            got = "ok"
        except (TypeError, ValueError) as exc:
            got = type(exc).__name__
            print(f"{label} 异常文案: {exc}")
        print(f"{label} 校验结果: {got}（预期 {want}）")
        print(f"{label} 校验结果是否与预期一致: {got == want}")
async def step2_abefore_agent():
    print("=== 2. 异步加载 abefore_agent：幂等 + file_not_found 跳过 + 非 file_not_found 抛错 ===")
    seed = {POLICY_PATH: POLICY_ORIGINAL, USER_PATH: USER_ORIGINAL}
    mw = AsyncMemoryMiddleware(backend=AsyncStateBackend(seed), sources=SOURCES, add_cache_control=True)
    state = {}
    update = await mw.abefore_agent(state)
    state.update(update or {})
    print(f"异步首次加载返回键: {list((update or {}).keys())}")
    print(f"异步键顺序是否与 sources 已加载项一致: {[k for k in SOURCES if k in state['memory_contents']] == list(state['memory_contents'].keys())}")
    print(f"缺失来源 {MISSING_PATH} 是否被 file_not_found 跳过: {MISSING_PATH not in state['memory_contents']}")
    snapshot = dict(state["memory_contents"])
    second = await mw.abefore_agent(state)
    print(f"第二次 abefore_agent 返回: {second}")
    print(f"第二次异步加载是否跳过且 state 不变: {second is None and state['memory_contents'] == snapshot}")
    bad = AsyncMemoryMiddleware(backend=AsyncStateBackend(seed, forced_error="permission_denied"), sources=SOURCES)
    try:
        await bad.abefore_agent({})
    except ValueError as exc:
        print(f"非 file_not_found 错误是否抛 ValueError: {isinstance(exc, ValueError)}")
        print(f"异常文案: {exc}")
async def step3_awrap_model_call():
    print("=== 3. 异步包装 awrap_model_call：复用 modify_request + await handler ===")
    seed = {POLICY_PATH: POLICY_ORIGINAL, USER_PATH: USER_ORIGINAL}
    mw = AsyncMemoryMiddleware(backend=AsyncStateBackend(seed), sources=SOURCES, add_cache_control=True)
    state = {}
    state.update(await mw.abefore_agent(state) or {})
    request = ModelRequest(system_message=SystemMessage([{"type": "text", "text": "# 基础系统提示词\n"}]), state=state, model="anthropic:claude-sonnet-4-5")
    seen = []
    async def handler(req):
        seen.append(req)
        return req
    result = await mw.awrap_model_call(request, handler)
    blocks = result.system_message.content_blocks
    sync_blocks = mw.modify_request(request).system_message.content_blocks
    print(f"异步 handler 是否收到注入后的 request: {len(seen) == 1 and seen[0] is result}")
    print(f"异步注入后 content block 数: {len(blocks)}")
    print(f"异步注入与同步 modify_request 块内容是否逐字一致: {blocks == sync_blocks}")
    print(f"异步末尾块 cache_control: {blocks[-1].get('cache_control')}")
    print(f"异步是否返回新 system_message 对象: {result.system_message is not request.system_message}")
    print(f"原 request 的 content block 数是否仍为 1: {len(request.system_message.content_blocks) == 1}")
async def main():
    step0_trace_policy()
    step1_init_validation()
    await step2_abefore_agent()
    await step3_awrap_model_call()
if __name__ == "__main__":
    asyncio.run(main())
