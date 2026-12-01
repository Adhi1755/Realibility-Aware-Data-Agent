"""Thin LLM boundary. The LLM only ever returns structured data (a forced tool call whose
input is validated by Pydantic); its output is never executed."""

from copy import deepcopy
from typing import Any, Protocol

import anthropic

from app.core.exceptions import LLMError, LLMNotConfiguredError
from app.core.logging import get_logger

logger = get_logger(__name__)


class LLMClient(Protocol):
    model: str

    async def generate_structured(
        self, *, system: str, user: str, tool_name: str, tool_description: str, input_schema: dict[str, Any]
    ) -> dict[str, Any]:
        """Return a JSON object conforming (hopefully) to `input_schema`."""
        ...


def inline_json_schema_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve local $ref/$defs so the schema is self-contained and provider-friendly."""
    defs = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                target = deepcopy(defs[node["$ref"].rsplit("/", 1)[-1]])
                extra = {k: v for k, v in node.items() if k != "$ref"}
                return resolve({**target, **extra})
            return {k: resolve(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


class AnthropicLLMClient:
    def __init__(self, api_key: str | None, model: str, max_tokens: int = 2048, timeout: float = 60.0) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2) if api_key else None

    async def generate_structured(
        self, *, system: str, user: str, tool_name: str, tool_description: str, input_schema: dict[str, Any]
    ) -> dict[str, Any]:
        if self._client is None:
            raise LLMNotConfiguredError("ANTHROPIC_API_KEY is not configured.")
        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                tools=[{"name": tool_name, "description": tool_description, "input_schema": input_schema}],
                tool_choice={"type": "tool", "name": tool_name},
            )
        except anthropic.APIError as exc:
            logger.error("llm_request_failed", extra={"error_type": type(exc).__name__, "detail": str(exc)})
            raise LLMError("The language model request failed.") from exc

        for block in response.content:
            if getattr(block, "type", None) == "tool_use" and block.name == tool_name:
                if isinstance(block.input, dict):
                    return block.input
        raise LLMError("The language model did not return a structured plan.")
