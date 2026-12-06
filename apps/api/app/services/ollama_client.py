from collections.abc import AsyncIterator
import json
import logging
import re
from typing import Any

import httpx

logger = logging.getLogger("bcl.ollama_client")


def strip_think_and_fences(raw: str) -> str:
    """Remove <think> blocks and markdown code fences from LLM output."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def parse_llm_json(raw: str | dict[str, Any]) -> dict[str, Any]:
    """Parse a JSON object from LLM text, tolerating <think> tags and fences."""
    if isinstance(raw, dict):
        return raw
    cleaned = strip_think_and_fences(raw)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON object.")


def safe_int(value: Any, default: int, lo: int, hi: int) -> int:
    """Parse an integer safely from noisy LLM output and clamp to [lo, hi]."""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return max(lo, min(hi, int(value)))
    if isinstance(value, str):
        match = re.search(r"-?\d+", value)
        if match:
            return max(lo, min(hi, int(match.group(0))))
    return default


async def resolve_ollama_chat_model(
    base_url: str,
    preferred_model: str,
) -> str | None:
    """Check /api/tags and return preferred_model if installed, else best available chat model."""
    base = base_url.rstrip("/")
    probe_timeout = httpx.Timeout(2.5, connect=0.5)
    async with httpx.AsyncClient(timeout=probe_timeout) as client:
        tags_resp = await client.get(f"{base}/api/tags")
        if tags_resp.status_code != 200:
            return None
        installed = [
            str(m.get("name", ""))
            for m in (tags_resp.json().get("models") or [])
            if isinstance(m, dict) and m.get("name")
        ]
        if not installed or preferred_model in installed:
            return preferred_model

        qwen_match = next(
            (m for m in installed if "qwen" in m.lower() and "embed" not in m.lower()),
            None,
        )
        non_embed = next(
            (m for m in installed if "embed" not in m.lower() and "bge" not in m.lower()),
            None,
        )
        return qwen_match or non_embed or None


async def ollama_chat_iter_deltas(
    *,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    num_ctx: int = 8192,
    num_predict: int = 2048,
    response_format: str | dict[str, Any] | None = None,
    read_timeout_seconds: float = 120.0,
) -> AsyncIterator[str]:
    """
    Stream incremental content deltas from Ollama /api/chat (filtering out any <think>...</think> blocks).
    """
    base = base_url.rstrip("/")
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        "think": False,
        "options": {
            "temperature": temperature,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
        },
    }
    if response_format is not None:
        payload["format"] = response_format

    in_think = False
    pending = ""
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(read_timeout_seconds, connect=10.0)
    ) as client:
        async with client.stream("POST", f"{base}/api/chat", json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                piece = json.loads(line)
                msg = piece.get("message") or {}
                if isinstance(msg, dict) and msg.get("content"):
                    chunk = str(msg["content"])
                    pending += chunk
                    while pending:
                        if in_think:
                            end_idx = pending.find("</think>")
                            if end_idx == -1:
                                pending = ""
                                break
                            pending = pending[end_idx + len("</think>") :]
                            in_think = False
                        else:
                            start_idx = pending.find("<think>")
                            if start_idx == -1:
                                yield pending
                                pending = ""
                                break
                            if start_idx > 0:
                                yield pending[:start_idx]
                            pending = pending[start_idx + len("<think>") :]
                            in_think = True
                if piece.get("done"):
                    break


async def ollama_chat_stream(
    *,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    num_ctx: int = 8192,
    num_predict: int = 2048,
    response_format: str | dict[str, Any] | None = None,
    read_timeout_seconds: float = 120.0,
) -> str:
    """
    Call Ollama /api/chat with stream=True and a num_predict cap so long generations
    never hang silently until ReadTimeout.
    """
    chunks_buf: list[str] = []
    async for delta in ollama_chat_iter_deltas(
        base_url=base_url,
        model=model,
        messages=messages,
        temperature=temperature,
        num_ctx=num_ctx,
        num_predict=num_predict,
        response_format=response_format,
        read_timeout_seconds=read_timeout_seconds,
    ):
        chunks_buf.append(delta)
    return "".join(chunks_buf).strip()
