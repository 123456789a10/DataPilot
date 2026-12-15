"""Run the course's MS-Agent backend with request-scoped analysis tools."""

import asyncio
import json
import time
import unicodedata

from ms_agent import LLMAgent
from ms_agent.llm.dashscope_llm import DashScope
from ms_agent.llm.utils import Message
from ms_agent.tools.base import ToolBase
from ms_agent.tools.tool_manager import ToolManager
from omegaconf import OmegaConf
from openai import APIError

from config.prompt import SYSTEM_PROMPT
from tools import ToolRegistry
from tools.analysis import Analysis, GOALS, LABELS

ACTIONS = {
    "quality": "先核对缺失字段和重复记录，再确认是否需要清洗或去重。",
    "trend": "核对峰值月份是否覆盖完整周期，并复查该时段的业务事件。",
    "groups": "结合各组记录量和业务规模，复核领先组的表现是否稳定。",
    "distribution": "回查标记记录对应的原始凭证，再决定是否修正数据。",
    "correlation": "先查看散点分布与极端观测，再考虑补充变量验证关联。",
}
DESCRIPTIONS = {
    "quality": "先运行质量诊断，返回大小、缺失和重复情况。",
    "trend": "按已选时间字段和聚合方式计算主指标月趋势与环比。",
    "groups": "按已选分组和聚合方式汇总主指标，返回最高分组与占比。",
    "distribution": "计算主指标均值、中位数和 IQR 待核查值。",
    "correlation": "计算主指标与第二指标的皮尔逊相关及有效对数。",
}


class DataTools(ToolBase):
    """Translate the skeleton's registry into MS-Agent tool definitions."""

    def __init__(self, config, analysis, progress=None):
        super().__init__(config)
        self.analysis = analysis
        self.progress = progress
        self.registry = ToolRegistry()
        for name, method in analysis.tools.items():
            self._register(name, method)

    def _register(self, name, method):
        def execute():
            if name in self.analysis.evidence:
                item = self.analysis.evidence[name]
                return {"ref": item["ref"], **item["public"]}
            start = time.perf_counter()
            try:
                fact, result, public = method()
            except ValueError:
                self._record(name, start, False)
                return {"error": "当前字段无法生成该项统计"}
            # IDs are based on the actual completion sequence within one analysis.
            ref = f"E{len(self.analysis.evidence) + 1:02}"
            self.analysis.evidence[name] = {
                "ref": ref,
                "title": LABELS[name],
                "fact": fact,
                "result": result,
                "public": public,
            }
            self._record(name, start, True, ref)
            return {"ref": ref, **public}

        self.registry.register(execute, name, DESCRIPTIONS[name])

    def _record(self, name, start, ok, ref=""):
        self.analysis.trace.append(
            {
                "tool": name,
                "title": LABELS[name],
                "status": "成功" if ok else "数据不足",
                "ref": ref,
                "ms": round(1000 * (time.perf_counter() - start), 1),
            }
        )

        if self.progress:
            self.progress(self.analysis.trace)

    async def connect(self):
        pass

    async def _get_tools_inner(self):
        return {"data": self.registry.all()}

    async def call_tool(self, server_name, *, tool_name, tool_args):
        return self.registry.call(tool_name, tool_args)


class LocalPlanner:
    """Offline model adapter. MS-Agent still dispatches every tool call."""

    def __init__(self, preferred):
        self.preferred = preferred

    def generate(self, messages, tools, **kwargs):
        completed = {message.name for message in messages if message.role == "tool"}
        pending = ["quality"] if not completed else self.preferred
        calls = [
            {
                "id": f"call_{name}",
                "type": "function",
                "tool_name": f"data---{name}",
                "arguments": "{}",
            }
            for name in pending
            if f"data---{name}" not in completed
        ]
        return Message(
            role="assistant", tool_calls=calls, content="" if calls else '{"insights":[]}'
        )


class OnlinePlanner(DashScope):
    """Apply one request deadline while reusing the framework's DashScope adapter."""

    def __init__(self, config, timeout):
        super().__init__(config)
        self.deadline = time.monotonic() + timeout
        self.client = self.client.with_options(max_retries=0)
        self.failure = ""

    def generate(self, messages, tools, **kwargs):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            self.failure = "TimeoutError"
        else:
            try:
                # In MS-Agent 1.6.0 the wrapped method performs parsing and
                # formatting. Avoid stacking framework retries on a timed call.
                return DashScope.generate.__wrapped__(
                    self,
                    messages,
                    tools=tools,
                    max_continue_runs=1,
                    **{**kwargs, "timeout": remaining},
                )
            except APIError as exc:
                self.failure = type(exc).__name__
        return Message(role="assistant", content='{"insights":[]}')


class DataPilotAgent(LLMAgent):
    """Keep dispatch in LLMAgent and bind its ToolManager to this request."""

    def __init__(self, settings, analysis, online, progress=None):
        config = OmegaConf.create(
            {
                "llm": {
                    "service": "dashscope",
                    "model": settings.model,
                    "dashscope_api_key": settings.api_key if online else "",
                    "dashscope_base_url": settings.base_url,
                },
                "prompt": {"system": SYSTEM_PROMPT},
                "generation_config": {
                    "stream": False,
                    "temperature": settings.temperature,
                    "max_tokens": 420,
                    "timeout": settings.timeout,
                    "extra_body": {"enable_thinking": False},
                },
                "max_chat_round": settings.rounds - 1,
                "save_history": False,
            }
        )
        super().__init__(config=config)
        self.settings = settings
        self.analysis = analysis
        self.online = online
        self.progress = progress

    def prepare_llm(self):
        if self.online:
            self.llm = OnlinePlanner(self.config, self.settings.timeout)
        else:
            self.llm = LocalPlanner(self.analysis.preferred())

    async def prepare_tools(self):
        self.tool_manager = ToolManager(self.config, {})
        self.tool_manager.register_tool(DataTools(self.config, self.analysis, self.progress))
        await self.tool_manager.connect()

    def log_output(self, content):
        # MS-Agent's default logger echoes tool results and full prompts.
        pass


def _suggestions(message, evidence):
    """Bind every allowed model suggestion to an existing measured fact."""
    allowed = {item["ref"] for item in evidence.values()}
    accepted = {}
    try:
        parsed = json.loads(message or "{}")
    except (TypeError, ValueError):
        return accepted
    entries = parsed.get("insights") if isinstance(parsed, dict) else None
    if not isinstance(entries, list):
        return accepted
    for entry in entries[:12]:
        if not isinstance(entry, dict):
            continue
        ref, action = entry.get("ref"), entry.get("action")
        if not isinstance(ref, str) or ref not in allowed or not isinstance(action, str):
            continue
        action = unicodedata.normalize("NFKC", action.strip())
        if not 4 <= len(action) <= 70 or not all(
            "\u3400" <= char <= "\u9fff" or char in " ,。!?" for char in action
        ):
            continue
        if any(phrase in action for phrase in ("导致", "证明", "翻倍", "增长", "下降", "必然")):
            continue
        accepted.setdefault(ref, action)
    return accepted


def analyze(frame, selection, settings, online=False, progress=None):
    """Return audited results, with identical data tools for both planning modes."""
    start = time.perf_counter()
    analysis = Analysis(frame, selection, settings.top_k)
    if online and not settings.api_key:
        raise ValueError("在线模式需要配置 DASHSCOPE_API_KEY")
    query = json.dumps({"goal": selection.goal, "tools": list(analysis.tools)}, ensure_ascii=False)
    messages = []
    fallback = ""

    def monitor(mode):
        if progress is None:
            return None

        def update(trace):
            progress(mode, list(trace))

        update([])
        return update

    if online:
        try:
            agent = DataPilotAgent(settings, analysis, True, monitor("DashScope"))
            messages = asyncio.run(agent.run(query))
            preferred = analysis.preferred()
            required = GOALS.get(selection.goal)
            if agent.llm.failure:
                fallback = f"在线调用未完成（{agent.llm.failure}），已切换本地规划。"
            elif (
                "quality" not in analysis.evidence
                or (required in preferred and required not in analysis.evidence)
                or (preferred and len(analysis.evidence) == 1)
            ):
                fallback = "模型未完成目标分析，已补齐本地工具流程。"
        except Exception as exc:
            fallback = f"在线调用未完成（{type(exc).__name__}），已切换本地规划。"
    if not online or fallback:
        # Re-run with fresh evidence so the returned audit matches one complete run.
        analysis = Analysis(frame, selection, settings.top_k)
        mode = "降级至本地规划" if fallback else "本地规划"
        local_agent = DataPilotAgent(settings, analysis, False, monitor(mode))
        local_messages = asyncio.run(local_agent.run(query))
        if not online:
            messages = local_messages
    assistants = [item for item in messages if item.role == "assistant"]
    final = assistants[-1].content if assistants and not fallback else ""
    suggestions = _suggestions(final, analysis.evidence)
    insights = [
        {
            "ref": item["ref"],
            "title": item["title"],
            "fact": item["fact"],
            "action": suggestions.get(item["ref"], ACTIONS[name]),
            "source": "通义千问建议" if item["ref"] in suggestions else "规则建议",
        }
        for name, item in analysis.evidence.items()
    ]
    return {
        "evidence": analysis.evidence,
        "trace": analysis.trace,
        "insights": insights,
        "mode": "DashScope" if online and not fallback else "离线规划",
        "model": settings.model if online else "",
        "notice": fallback,
        "tokens": {
            "input": sum(item.prompt_tokens for item in assistants) if online else 0,
            "output": sum(item.completion_tokens for item in assistants) if online else 0,
        },
        "seconds": round(time.perf_counter() - start, 2),
    }
