"""
豆包 LLM 适配器（火山引擎方舟，OpenAI 兼容接口）

支持：
- 普通对话
- 函数调用（function calling）
- JSON 模式
"""
from typing import Optional

import httpx
from app.core.config import settings
from app.common.logger import logger
from app.services.trace import record_usage


class DoubaoClient:
    def __init__(self):
        self.api_key = settings.doubao_api_key
        self.base_url = settings.doubao_base_url.rstrip("/")
        self.model = settings.doubao_model
        self.client: httpx.AsyncClient | None = None

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    @property
    def available(self) -> bool:
        return bool(self.api_key and not self.api_key.startswith("ark-your-key"))

    async def chat(
        self,
        messages: list[dict],
        temperature: float = 0.7,
        max_tokens: int = 1024,
        tools: Optional[list[dict]] = None,
        tool_choice: str = "auto",
        response_format: Optional[dict] = None,
    ) -> dict:
        """
        调用豆包对话接口。
        返回 {"content": str, "tool_calls": list|None, "usage": dict}
        """
        if not self.available:
            return {"content": "（LLM 未配置，使用规则推荐）", "tool_calls": None, "usage": {}}

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # 豆包 Seed 系列默认开启深度思考，这里关闭以降低响应延迟
        if self.model.startswith("doubao-seed"):
            payload["thinking"] = {"type": "disabled"}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format

        try:
            if self.client is None:
                self.client = httpx.AsyncClient(timeout=60.0)
            resp = await self.client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            choice = data["choices"][0]
            msg = choice["message"]
            usage = data.get("usage") or {}
            record_usage(usage)
            return {
                "content": msg.get("content") or "",
                "tool_calls": msg.get("tool_calls"),
                "usage": usage,
            }
        except (httpx.HTTPError, httpx.InvalidURL, KeyError, IndexError, TypeError, ValueError) as e:
            logger.error(f"豆包 API 调用失败: {e}")
            return {"content": "", "tool_calls": None, "usage": {}, "error": str(e)}

# 全局单例
doubao = DoubaoClient()
