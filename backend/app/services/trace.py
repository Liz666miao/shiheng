"""单轮调用上下文（trace）：耗时与 token 统计

用 ContextVar 保存一个可变 dict，run_agent / resume_agent 在入口设置，
LLM 适配器往里累加 usage，finalize 节点写调用日志时读取。
"""
import time
from contextvars import ContextVar

_current: ContextVar[dict | None] = ContextVar("trace_ctx", default=None)


def start_trace() -> tuple[dict, object]:
    ctx = {"started": time.time(), "tokens_in": 0, "tokens_out": 0, "llm_calls": 0}
    return ctx, _current.set(ctx)


def reset_trace(token) -> None:
    try:
        _current.reset(token)
    except ValueError:
        # 跨任务恢复时 token 可能已失效，忽略即可
        pass


def current() -> dict:
    return _current.get() or {}


def record_usage(usage: dict) -> None:
    ctx = _current.get()
    if ctx is None or not usage:
        return
    ctx["tokens_in"] += int(usage.get("prompt_tokens") or 0)
    ctx["tokens_out"] += int(usage.get("completion_tokens") or 0)
    ctx["llm_calls"] += 1


def elapsed_ms() -> int:
    ctx = _current.get() or {}
    started = ctx.get("started")
    return int((time.time() - started) * 1000) if started else 0
