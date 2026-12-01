"""Gemini provider for the LLM boundary (google-genai Interactions API).

Structured output follows the Gemini docs: a JSON Schema is sent as `response_format` with
mime type application/json and the model returns schema-conformant JSON, which the callers still
validate with Pydantic. Requests use `store=False` so prompts/outputs are not retained server-side.
Docs: https://ai.google.dev/gemini-api/docs/structured-output and /docs/interactions
"""

import asyncio
import json
import random
import time
from typing import Any

from app.core.exceptions import LLMError, LLMNotConfiguredError
from app.core.logging import get_logger

logger = get_logger(__name__)

# JSON Schema keywords Gemini documents as supported; everything else (title, default, $defs,
# exclusiveMinimum, pattern, ...) is stripped. Pydantic still enforces the full schema on the result.
_ALLOWED = {
    "type", "properties", "required", "items", "prefixItems", "enum", "description", "format",
    "minimum", "maximum", "minItems", "maxItems", "additionalProperties", "anyOf",
}  # fmt: skip


def to_gemini_schema(schema: Any) -> Any:
    """Reduce a (ref-inlined) Pydantic JSON Schema to the subset Gemini accepts."""
    if isinstance(schema, list):
        return [to_gemini_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema

    # Optional[X] -> {"type": [X, "null"]}, the nullable form Gemini documents.
    any_of = schema.get("anyOf")
    if isinstance(any_of, list):
        non_null = [s for s in any_of if not (isinstance(s, dict) and s.get("type") == "null")]
        if len(non_null) == 1 and len(non_null) != len(any_of) and isinstance(non_null[0], dict):
            merged = {**{k: v for k, v in schema.items() if k != "anyOf"}, **non_null[0]}
            t = merged.get("type")
            if isinstance(t, str):
                merged["type"] = [t, "null"]
            return to_gemini_schema(merged)

    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _ALLOWED:
            continue
        if key == "properties" and isinstance(value, dict):
            out[key] = {name: to_gemini_schema(sub) for name, sub in value.items()}
        elif key == "additionalProperties" and not isinstance(value, bool):
            out[key] = to_gemini_schema(value)
        else:
            out[key] = to_gemini_schema(value)
    return out


class _Throttle:
    """Shared pacing gate for every request this client makes.

    * `rpm` spaces requests evenly (free-tier friendly); falsy = no spacing.
    * `penalize()` pushes the gate back after a 429/5xx so ALL concurrent callers back off together
      instead of each retrying on its own and hammering a rate-limited key.
    """

    def __init__(self, rpm: int | None) -> None:
        self.interval = 60.0 / rpm if rpm else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next - now)
            self._next = max(now, self._next) + self.interval
        if delay:
            await asyncio.sleep(delay)

    def penalize(self, delay: float) -> None:
        self._next = max(self._next, time.monotonic() + delay)


def _status_of(exc: Exception) -> int | None:
    code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return code if isinstance(code, int) else None


MAX_RETRY_WAIT = 120.0  # a longer Retry-After (e.g. an exhausted daily quota) is not worth waiting for


def _api_message(exc: Exception) -> str | None:
    """Google's own explanation (e.g. which quota was exceeded), if the error carries one."""
    for source in (getattr(exc, "body", None), getattr(getattr(exc, "response", None), "text", None)):
        if isinstance(source, (dict, list)):
            source = json.dumps(source)
        if isinstance(source, str) and source:
            try:
                data = json.loads(source)
                data = data[0] if isinstance(data, list) and data else data
                msg = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
                if msg:
                    return str(msg)[:300]
            except (ValueError, AttributeError):
                continue
    return None


def _retry_after(exc: Exception) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        value = headers.get("retry-after") if headers else None
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class GeminiLLMClient:
    def __init__(
        self,
        api_key: str | None,
        model: str,
        *,
        timeout: float = 60.0,
        thinking_level: str | None = "low",
        temperature: float | None = None,
        requests_per_minute: int | None = None,
        max_retries: int = 3,
        sdk_client: Any | None = None,
    ) -> None:
        self.model = model
        self.timeout = timeout
        self.thinking_level = thinking_level
        self.temperature = temperature
        self.max_retries = max(0, max_retries)
        self._throttle = _Throttle(requests_per_minute)
        if sdk_client is not None:  # injected in tests
            self._client = sdk_client
        elif api_key:
            from google import genai

            self._client = genai.Client(api_key=api_key)
        else:
            self._client = None

    def _generation_config(self) -> dict[str, Any] | None:
        cfg: dict[str, Any] = {}
        if self.thinking_level:
            cfg["thinking_level"] = self.thinking_level
        if self.temperature is not None:
            cfg["temperature"] = self.temperature
        return cfg or None

    async def generate_structured(
        self, *, system: str, user: str, tool_name: str, tool_description: str, input_schema: dict[str, Any]
    ) -> dict[str, Any]:
        if self._client is None:
            raise LLMNotConfiguredError("GEMINI_API_KEY is not configured.")
        request: dict[str, Any] = {
            "model": self.model,
            "input": user,
            "system_instruction": f"{system}\n\n{tool_description}",
            "response_format": {"type": "text", "mime_type": "application/json", "schema": to_gemini_schema(input_schema)},
            "store": False,
            "timeout": self.timeout,
        }
        if (cfg := self._generation_config()) is not None:
            request["generation_config"] = cfg

        attempt = 0
        while True:
            await self._throttle.wait()
            try:
                interaction = await self._client.aio.interactions.create(**request)
                break
            except Exception as exc:  # SDK/HTTP errors share no stable public base class
                status = _status_of(exc)
                transient = status in (408, 429) or (status is not None and status >= 500) or status is None
                advised = _retry_after(exc)
                if transient and attempt < self.max_retries and not (advised and advised > MAX_RETRY_WAIT):
                    delay = advised or min(60.0, 2.0 * (2**attempt) + random.random())
                    attempt += 1
                    self._throttle.penalize(delay)  # every concurrent caller waits, not just this one
                    logger.warning("gemini_retry", extra={"attempt": attempt, "status": status, "delay_s": round(delay, 2)})
                    continue
                logger.error("gemini_request_failed", extra={"status": status, "error_type": type(exc).__name__})
                detail = _api_message(exc) if status in (404, 429) else None
                raise LLMError(f"{self._explain(status)} Google says: {detail}" if detail else self._explain(status)) from exc

        text = getattr(interaction, "output_text", None)
        if not text:
            raise LLMError("Gemini returned no structured output (the response may have been blocked or empty).")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError("Gemini returned output that is not valid JSON.") from exc
        if not isinstance(data, dict):
            raise LLMError("Gemini returned JSON that is not an object.")
        return data

    def _explain(self, status: int | None) -> str:
        if status in (401, 403):
            return "Gemini rejected the API key (check GEMINI_API_KEY and that the Gemini API is enabled for it)."
        if status == 404:
            return f"Gemini model '{self.model}' was not found (check GEMINI_MODEL)."
        if status == 429:
            return "Gemini rate limit reached; wait a moment and retry, or lower LLM_REQUESTS_PER_MINUTE."
        if status == 400:
            return "Gemini rejected the request as invalid."
        return "The Gemini request failed."
