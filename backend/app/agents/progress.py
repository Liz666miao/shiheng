"""智能体推理进度事件（仅流式接口使用）

用 contextvar 把事件回调注入 LangGraph 节点内部，节点执行中就能推送
“正在检索菜谱”这类进度；非流式接口不绑定回调时 emit 自动降级为空操作。
"""
import contextvars
from typing import Awaitable, Callable, Optional

ProgressSink = Callable[[str, dict], Awaitable[None]]

_sink: contextvars.ContextVar[Optional[ProgressSink]] = contextvars.ContextVar(
    "agent_progress", default=None
)


def bind(sink: ProgressSink):
    return _sink.set(sink)


def reset(token) -> None:
    _sink.reset(token)


async def emit(event: str, **data) -> None:
    """推送进度；任何异常都不能影响主流程。"""
    sink = _sink.get()
    if sink is None:
        return
    try:
        await sink(event, data)
    except Exception:  # noqa: BLE001
        pass
