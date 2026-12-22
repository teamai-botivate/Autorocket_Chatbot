"""Makes an OpenAI client look like the Anthropic streaming interface that agent.run_turn uses, so one tool loop serves both
providers. Input is Anthropic-format (system blocks, tools, messages); output events/final message are Anthropic-shaped."""
from __future__ import annotations

import json
from types import SimpleNamespace as NS
from typing import Any


class _Block:
    def __init__(self, **kw: Any):
        self.__dict__.update(kw)

    def model_dump(self, **_: Any) -> dict:
        return dict(self.__dict__)


def _tool_text(c: Any) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(str(b.get("text", "")) for b in c if isinstance(b, dict))
    return str(c)


def to_openai_messages(system: Any, messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    stext = system if isinstance(system, str) else "\n\n".join(str(b.get("text", "")) for b in (system or []) if isinstance(b, dict))
    if stext:
        out.append({"role": "system", "content": stext})
    for m in messages:
        role, c = m["role"], m["content"]
        if isinstance(c, str):
            out.append({"role": role, "content": c})
        elif role == "assistant":
            text = "".join(b.get("text", "") for b in c if b.get("type") == "text")
            calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)}} for b in c if b.get("type") == "tool_use"]
            msg: dict[str, Any] = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
        else:
            for b in c:
                if b.get("type") == "tool_result":
                    out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": _tool_text(b.get("content"))})
            parts: list[dict] = []
            for b in c:
                t = b.get("type")
                if t == "text":
                    parts.append({"type": "text", "text": b.get("text", "")})
                elif t == "image":
                    s = b["source"]
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{s['media_type']};base64,{s['data']}"}})
                elif t == "document":
                    s = b["source"]
                    parts.append({"type": "file", "file": {"filename": "document.pdf", "file_data": f"data:{s['media_type']};base64,{s['data']}"}})
            if parts:
                out.append({"role": "user", "content": parts})
    return out


def to_openai_tools(tools: list[dict] | None) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""), "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}} for t in (tools or [])]


_STOP = {"tool_calls": "tool_use", "stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}


class _Stream:
    def __init__(self, client: Any, kw: dict):
        self._c, self._kw, self._final = client, kw, None

    async def __aenter__(self) -> "_Stream":
        return self

    async def __aexit__(self, *a: Any) -> bool:
        return False

    async def __aiter__(self):
        kw = self._kw
        params: dict[str, Any] = dict(model=kw["model"], messages=to_openai_messages(kw.get("system"), kw["messages"]), stream=True,
                                      stream_options={"include_usage": True}, max_completion_tokens=kw.get("max_tokens"))
        tools = to_openai_tools(kw.get("tools"))
        if tools:
            params["tools"] = tools
            if (kw.get("tool_choice") or {}).get("type") == "none":
                params["tool_choice"] = "none"
        text, calls, finish, refusal, usage = "", {}, None, False, None
        started: set[int] = set()
        resp = await self._c.chat.completions.create(**params)
        async for chunk in resp:
            if getattr(chunk, "usage", None):
                usage = chunk.usage
            for ch in (getattr(chunk, "choices", None) or []):
                d = getattr(ch, "delta", None)
                if d is not None:
                    if getattr(d, "refusal", None):
                        refusal = True
                    if getattr(d, "content", None):
                        text += d.content
                        yield NS(type="content_block_delta", delta=NS(type="text_delta", text=d.content))
                    for tc in (getattr(d, "tool_calls", None) or []):
                        i = getattr(tc, "index", 0) or 0
                        cur = calls.setdefault(i, {"id": "", "name": "", "args": ""})
                        if getattr(tc, "id", None):
                            cur["id"] = tc.id
                        fn = getattr(tc, "function", None)
                        if fn is not None:
                            if getattr(fn, "name", None):
                                cur["name"] += fn.name
                            if getattr(fn, "arguments", None):
                                cur["args"] += fn.arguments
                        if i not in started and cur["id"] and cur["name"]:
                            started.add(i)
                            yield NS(type="content_block_start", content_block=NS(type="tool_use", id=cur["id"], name=cur["name"]))
                if getattr(ch, "finish_reason", None):
                    finish = ch.finish_reason
        blocks: list[_Block] = []
        cut_off = finish == "length"
        if text:
            blocks.append(_Block(type="text", text=text))
        for i in sorted(calls):
            c = calls[i]
            try:
                inp = json.loads(c["args"] or "{}")
            except ValueError:
                if cut_off:  # the answer hit the token limit in the middle of a tool call: drop it instead of running it empty
                    continue
                inp = {}
            blocks.append(_Block(type="tool_use", id=c["id"] or f"call_{i}", name=c["name"], input=inp if isinstance(inp, dict) else {}))
        cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0 if usage else 0
        pt = (getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
        stop = "refusal" if refusal and not calls else _STOP.get(finish or "stop", "end_turn")
        if cut_off and not any(isinstance(getattr(b, "id", None), str) for b in blocks):
            stop = "max_tokens"
        elif calls and stop == "end_turn":
            stop = "tool_use"
        self._final = NS(content=blocks, stop_reason=stop, usage=NS(input_tokens=max(pt - cached, 0), output_tokens=(getattr(usage, "completion_tokens", 0) or 0) if usage else 0,
                                                                    cache_read_input_tokens=cached, cache_creation_input_tokens=0))

    async def get_final_message(self):
        if self._final is None:
            async for _ in self.__aiter__():
                pass
        return self._final


class OpenAIAdapter:
    """`adapter.messages.stream(**anthropic_style_kwargs)` over any object exposing `.chat.completions.create(**kw)`."""

    def __init__(self, client: Any):
        self._c = client
        self.messages = self

    def stream(self, **kw: Any) -> _Stream:
        return _Stream(self._c, kw)


def make_openai_client(api_key: str) -> OpenAIAdapter:
    from openai import AsyncOpenAI  # imported lazily: only needed when a company uses an OpenAI key

    return OpenAIAdapter(AsyncOpenAI(api_key=api_key, max_retries=2, timeout=120))
