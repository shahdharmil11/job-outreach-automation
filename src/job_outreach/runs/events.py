"""Parse `claude -p --output-format stream-json` lines into display events. Pure functions."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

SUMMARY_MAX = 300


@dataclass(frozen=True)
class RunEvent:
    kind: str  # init | text | tool_use | tool_result | result | raw
    summary: str
    data: dict[str, Any] = field(default_factory=dict)


def _clip(text: str, limit: int = SUMMARY_MAX) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _block_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def _blocks(obj: dict) -> list[dict]:
    message = obj.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def parse_line(line: str) -> list[RunEvent]:
    line = line.strip()
    if not line:
        return []
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return [RunEvent("raw", _clip(line))]
    if not isinstance(obj, dict):
        return [RunEvent("raw", _clip(line))]

    kind = obj.get("type")
    if kind == "system" and obj.get("subtype") == "init":
        return [
            RunEvent(
                "init",
                f"Session started ({obj.get('model', 'unknown model')})",
                {"session_id": obj.get("session_id"), "model": obj.get("model")},
            )
        ]
    if kind == "assistant":
        events = []
        for block in _blocks(obj):
            if block.get("type") == "text" and block.get("text", "").strip():
                events.append(RunEvent("text", _clip(block["text"])))
            elif block.get("type") == "tool_use":
                args = json.dumps(block.get("input", {}), ensure_ascii=False)
                events.append(
                    RunEvent(
                        "tool_use",
                        _clip(f"{block.get('name', 'tool')} {args}"),
                        {"name": block.get("name")},
                    )
                )
        return events
    if kind == "user":
        events = []
        for block in _blocks(obj):
            if block.get("type") == "tool_result":
                events.append(
                    RunEvent(
                        "tool_result",
                        _clip(_block_text(block.get("content"))),
                        {"is_error": bool(block.get("is_error"))},
                    )
                )
        return events
    if kind == "result":
        is_error = bool(obj.get("is_error"))
        return [
            RunEvent(
                "result",
                _clip(str(obj.get("result") or obj.get("subtype") or "finished")),
                {
                    "is_error": is_error,
                    "cost_usd": obj.get("total_cost_usd"),
                    "turns": obj.get("num_turns"),
                    "session_id": obj.get("session_id"),
                },
            )
        ]
    return []
