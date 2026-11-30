"""AI 提供方：默认关；只有显式配置了才发网络请求。

设计（docs/08-ai.md）：模型不是可信组件。它只能提议工具调用，危险工具要人按确认
键；这里只负责「一次对话往返」，不替它执行任何东西。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


class ProviderError(RuntimeError):
    """提供方不可用/返回不可解析。"""


class Provider(Protocol):
    @property
    def name(self) -> str: ...

    def available(self) -> bool: ...

    def complete(self, messages: list[dict[str, str]]) -> str: ...


@dataclass(frozen=True)
class ScriptedProvider:
    """测试与演示用：按用户最后一句回固定文本，不发网络。"""

    name: str = "scripted"
    reply: str = "（scripted）收到：{last}"

    def available(self) -> bool:
        return True

    def complete(self, messages: list[dict[str, str]]) -> str:
        last = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        return self.reply.format(last=last)


@dataclass(frozen=True)
class OpenAICompatibleProvider:
    """任何 OpenAI 兼容端点（本地 ollama/vllm 或云）。没配就不 available。"""

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout: float = 60.0
    name: str = "openai-compatible"

    def available(self) -> bool:
        return bool(self.base_url and self.model)

    def complete(self, messages: list[dict[str, str]]) -> str:
        body = json.dumps(
            {"model": self.model, "messages": messages, "stream": False},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError(f"模型端点不可用：{exc}") from exc
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("模型返回里没有 choices[0].message.content") from exc
        return str(content)
