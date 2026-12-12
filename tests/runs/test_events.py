import json

import pytest

from job_outreach.runs.events import parse_line


def line(obj: dict) -> str:
    return json.dumps(obj)


def test_init_event_carries_session_id():
    evs = parse_line(line({"type": "system", "subtype": "init", "session_id": "abc", "model": "m"}))
    assert [e.kind for e in evs] == ["init"]
    assert evs[0].data["session_id"] == "abc"


def test_assistant_text_and_tool_use_become_separate_events():
    msg = {
        "type": "assistant",
        "message": {
            "content": [
                {"type": "text", "text": "Looking at Jobright"},
                {
                    "type": "tool_use",
                    "name": "mcp__chrome__navigate",
                    "input": {"url": "https://x"},
                },
            ]
        },
    }
    evs = parse_line(line(msg))
    assert [e.kind for e in evs] == ["text", "tool_use"]
    assert evs[0].summary == "Looking at Jobright"
    assert evs[1].summary.startswith("mcp__chrome__navigate")


def test_tool_result_is_summarised_and_truncated():
    msg = {
        "type": "user",
        "message": {"content": [{"type": "tool_result", "content": "x" * 1000, "is_error": True}]},
    }
    (ev,) = parse_line(line(msg))
    assert ev.kind == "tool_result"
    assert len(ev.summary) <= 300
    assert ev.data["is_error"] is True


def test_tool_result_with_block_list_content():
    msg = {
        "type": "user",
        "message": {
            "content": [{"type": "tool_result", "content": [{"type": "text", "text": "hello"}]}]
        },
    }
    (ev,) = parse_line(line(msg))
    assert ev.summary == "hello"


def test_result_event_has_cost_turns_and_error_flag():
    evs = parse_line(
        line(
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "total_cost_usd": 0.42,
                "num_turns": 7,
                "result": "done",
                "session_id": "abc",
            }
        )
    )
    assert evs[0].kind == "result"
    assert evs[0].data["cost_usd"] == 0.42
    assert evs[0].data["turns"] == 7
    assert evs[0].data["is_error"] is False


def test_non_json_and_unknown_lines_become_raw_or_nothing():
    (ev,) = parse_line("not json at all")
    assert ev.kind == "raw"
    assert parse_line("") == []
    assert parse_line(line({"type": "mystery"})) == []


@pytest.mark.parametrize(
    "obj",
    [
        {"type": "assistant", "message": None},
        {"type": "assistant", "message": {"content": "x"}},
        {"type": "assistant", "message": {"content": [1, None, "s"]}},
        {"type": "user", "message": {"content": [None, 3]}},
        {"type": "user", "message": "x"},
    ],
)
def test_malformed_shapes_never_raise(obj):
    assert isinstance(parse_line(line(obj)), list)
