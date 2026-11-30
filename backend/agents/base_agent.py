"""BidPilot BaseAgent - 所有 Agent 的基类"""

import logging
from ipaddress import ip_address
from urllib.parse import urlsplit
from typing import Any, Optional
from backend.config import LLM_JSON_MODE, MOCK_MODE

logger = logging.getLogger(__name__)


class LLMClient:
    """统一 LLM 调用抽象层"""

    def __init__(self):
        from backend.config import (
            MOCK_MODE,
            OPENAI_COMPATIBLE_MODE,
            CUSTOM_MODEL_MODE,
            LLM_API_KEY,
            LLM_BASE_URL,
            LLM_MODEL,
        )

        self.mock_mode = MOCK_MODE
        self.openai_mode = OPENAI_COMPATIBLE_MODE
        self.custom_mode = CUSTOM_MODEL_MODE
        self.api_key = LLM_API_KEY
        self.base_url = LLM_BASE_URL
        self.model = LLM_MODEL

    def _http_client(self):
        import httpx

        host = (urlsplit(self.base_url).hostname or "").lower().rstrip(".")
        try:
            loopback = ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost" or host.endswith(".localhost")
        return httpx.AsyncClient(timeout=60, trust_env=not loopback)

    async def chat(self, prompt: str, system: str = "") -> str:
        """调用 LLM，mock 模式返回空字符串由 Agent 自行处理"""
        if self.mock_mode:
            return ""
        if self.openai_mode and self.api_key and self.base_url:
            return await self._openai_chat(prompt, system)
        if self.custom_mode and self.base_url and self.model:
            return await self._custom_chat(prompt, system)
        logger.warning("未配置可用模型，返回空结果")
        return ""

    async def chat_json(self, prompt: str, system: str = "") -> str:
        """Request a JSON object from compatible providers when supported."""
        if self.mock_mode:
            return ""
        if self.openai_mode and self.api_key and self.base_url:
            return await self._openai_chat(
                prompt, system, response_format={"type": "json_object"}
            )
        return await self.chat(prompt, system)

    async def _openai_chat(
        self, prompt: str, system: str = "", response_format: dict | None = None
    ) -> str:
        """OpenAI Compatible 接口调用"""
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            messages = []
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": prompt})
            payload = {
                "model": self.model,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 4096,
            }
            if response_format:
                payload["response_format"] = response_format
            async with self._http_client() as client:
                endpoint = f"{self.base_url.rstrip('/')}/chat/completions"
                resp = await client.post(endpoint, json=payload, headers=headers)
                # Some OpenAI-compatible gateways do not implement structured
                # output. Retry once without the optional field only for the
                # provider's explicit unsupported-request status.
                if (
                    response_format
                    and resp.status_code in {400, 422}
                    and "response_format" in resp.text.lower()
                ):
                    payload.pop("response_format", None)
                    resp = await client.post(endpoint, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                return content if isinstance(content, str) else ""
        except Exception as e:
            logger.error("OpenAI Compatible 调用失败 (%s)", type(e).__name__)
            return ""

    async def _custom_chat(self, prompt: str, system: str = "") -> str:
        """Call an operator-configured private JSON inference endpoint."""
        import httpx

        headers = {"Authorization": "Bearer " + self.api_key} if self.api_key else {}
        try:
            async with self._http_client() as client:
                resp = await client.post(
                    self.base_url,
                    headers=headers,
                    json={
                        "model": self.model,
                        "system": system,
                        "prompt": prompt,
                        "stream": False,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                for key in ("response", "content"):
                    if isinstance(body.get(key), str) and body[key].strip():
                        return body[key]
                return ""
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            logger.error("自定义模型调用失败 (%s)", type(exc).__name__)
            return ""


# 全局 LLM 客户端
llm_client = LLMClient()


MODEL_TEXT_LIMIT = 12000


class AgentContext:
    """Agent 执行上下文"""

    def __init__(
        self,
        tender_id: str = "",
        tender_text: str = "",
        basic_info: Optional[dict] = None,
        requirements: Optional[list] = None,
        scoring: Optional[dict] = None,
        risks: Optional[list] = None,
        knowledge_refs: Optional[list] = None,
        previous_outputs: Optional[dict] = None,
    ):
        self.tender_id = tender_id
        self.tender_text = tender_text
        self._compact_source = None
        self.source_blocks = []
        self.source_note = ""
        self.model_enabled = True
        self.local_only = False
        self.model_text = tender_text
        self.basic_info = basic_info or {}
        self.requirements = requirements or []
        self.scoring = scoring or {}
        self.risks = risks or []
        self.knowledge_refs = knowledge_refs or []
        self.previous_outputs = previous_outputs or {}

    def contains_quote(self, text):
        if not isinstance(text, str) or len(text.strip()) < 4:
            return False
        if self._compact_source is None:
            self._compact_source = "".join(self.tender_text.split())
        return "".join(text.split()) in self._compact_source


class AgentResult:
    """Agent 执行结果"""

    def __init__(
        self,
        agent: str,
        output: Any = None,
        summary: str = "",
        references: Optional[list] = None,
        warnings: Optional[list] = None,
    ):
        self.used_fallback = False
        self.verified_source = False
        self.agent = agent
        self.output = output
        self.summary = summary
        self.references = references or []
        self.warnings = warnings or []


class BaseAgent:
    """所有 Agent 的基类"""

    uses_model = True
    output_format = "json"
    name: str = "BaseAgent"
    description: str = ""

    def __init__(self):
        self.logger = logging.getLogger(self.name)

    async def run(self, context: AgentContext) -> AgentResult:
        """执行 Agent，自动选择 mock 或 LLM 模式"""
        if MOCK_MODE or context.local_only or not self.uses_model:
            return await self.mock_run(context)
        if not context.model_enabled:
            return await self.rule_fallback(context)
        prompt = self._build_prompt(context)
        system = self._build_system_prompt()
        chat = (
            llm_client.chat_json
            if LLM_JSON_MODE and self.output_format == "json"
            else llm_client.chat
        )
        output = await chat(prompt=prompt, system=system)
        if not output:
            return await self.rule_fallback(context)
        return await self.llm_run(context, output)

    async def rule_fallback(self, context: AgentContext) -> AgentResult:
        result = await self.mock_run(context)
        result.used_fallback = True
        result.summary = f"模型结果不可用，已采用规则。{result.summary}"
        return result

    async def mock_run(self, context: AgentContext) -> AgentResult:
        """Mock 模式执行，子类必须实现"""
        raise NotImplementedError

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        """LLM 模式执行，子类可选实现"""
        return await self.mock_run(context)

    def _build_prompt(self, context: AgentContext) -> str:
        """构建 LLM prompt，子类可选覆盖"""
        return f"分析以下招标文件内容：\n\n{context.model_text}"

    def _build_system_prompt(self) -> str:
        """构建 LLM system prompt，子类可选覆盖"""
        return f"你是{self.description}。请严格按照招标文件内容进行分析，不确定的内容标注'需人工确认'。"
