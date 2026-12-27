"""Sarvam chat completions (OpenAI-compatible) with a small tool-calling loop."""
import json
import logging
import time
from typing import Callable

import httpx

from .. import config
from . import sarvam_http

log = logging.getLogger("didi.llm")
URL = "https://api.sarvam.ai/v1/chat/completions"


class LLMError(Exception):
    """tool_log: tools that already ran in this turn before the model failed (their effects are real)."""
    tool_log: list = []


def chat(messages: list[dict], tools: list[dict] | None = None, temperature: float = 0.3,
         max_tokens: int = 2000, model: str | None = None, tool_choice=None) -> dict:
    if not config.SARVAM_API_KEY:
        raise LLMError("SARVAM_API_KEY is not set")
    model = model or config.LLM_MODEL
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if model == "sarvam-105b":
        body["reasoning_effort"] = "low"          # the only model that thinks before answering
    if tools:
        body["tools"] = tools
        body["tool_choice"] = tool_choice or "auto"
    for attempt in range(2):
        try:
            r = sarvam_http.post(URL, headers={"api-subscription-key": config.SARVAM_API_KEY},
                                 json=body, timeout=60)
        except httpx.HTTPError as e:
            raise LLMError(str(e)) from e
        if r.status_code != 429 or attempt:
            break
        time.sleep(0.8)                            # rate limited: one short wait, then one retry
    if r.status_code >= 300:
        raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]


def run_with_tools(messages: list[dict], tools: list[dict],
                   execute: Callable[[str, dict], dict], max_rounds: int = 6,
                   after_tools: Callable[[list[dict]], str | None] | None = None,
                   model: str | None = None) -> tuple[str, list[dict]]:
    """Call the model, run any tools it asks for, feed results back, until it answers in text.
    after_tools(tool_log) may return the reply itself (e.g. "Saved. Next question") to skip the extra
    model call that would only phrase it. Returns (final_text, tool_log)."""
    tool_log: list[dict] = []
    msgs = list(messages)
    nudged = False
    for _ in range(max_rounds):
        try:
            msg = chat(msgs, tools, model=model)
        except LLMError as e:
            e.tool_log = tool_log
            raise
        calls = msg.get("tool_calls") or []
        if not calls and not (msg.get("content") or "").strip() and not nudged:
            # the model sometimes spends the whole turn thinking and says nothing: ask once more
            nudged = True
            msgs.append({"role": "system", "content": "Answer now: call the tool you need, or reply in one or two short sentences."})
            continue
        if not calls:
            return (msg.get("content") or "").strip(), tool_log
        msgs.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            result = execute(name, args)
            tool_log.append({"tool": name, "args": args, "result": result})
            msgs.append({"role": "tool", "tool_call_id": c["id"],
                         "content": json.dumps(result, ensure_ascii=False)})
        if after_tools:
            done = after_tools(tool_log)
            if done:
                return done, tool_log
    return "Sorry, please give me a moment and send that again.", tool_log


def complete_json(system: str, user: str) -> dict:
    """One-shot JSON answer (used for marketplace listings)."""
    msg = chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
               temperature=0.4, max_tokens=1500)
    text = (msg.get("content") or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise LLMError("Model did not return JSON")
    return json.loads(text[start:end + 1])
