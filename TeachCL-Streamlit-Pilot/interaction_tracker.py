"""Segment teacher contributions and assign exactly one final social-mode code."""

import json
import re

from llm_client import call_openai
from prompts import load_prompt
from social_modes import CODE_LABELS, CODING_SCHEMA, count_valid_segments


CODING_OUTPUT_FORMAT = {
    "type": "json_schema",
    "name": "teacher_segment_coding",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "turns": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "turn": {"type": "integer"},
                        "segments": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "text": {"type": "string"},
                                    "code": {"type": ["string", "null"], "enum": [*CODE_LABELS, None]},
                                    "exclusion_reason": {
                                        "type": ["string", "null"],
                                        "enum": ["coordination", "greeting", "unresolved", None],
                                    },
                                },
                                "required": ["text", "code", "exclusion_reason"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["turn", "segments"],
                    "additionalProperties": False,
                },
            },
            "summary": {"type": "string"},
        },
        "required": ["turns", "summary"],
        "additionalProperties": False,
    },
}


def _parse_json(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise ValueError("The coding model did not return valid JSON.")
        return json.loads(match.group(0))


def _excluded(text, reason="unresolved"):
    return {"text": text, "code": None, "exclusion_reason": reason}


def _normalize_segments(source, items):
    """Keep verbatim nonoverlapping segments and retain any uncoded text."""
    if not isinstance(items, list):
        raise ValueError("The coding model did not return a segment list.")
    segments = []
    cursor = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("The coding model returned an invalid segment.")
        segment_text = item.get("text")
        if not isinstance(segment_text, str) or not segment_text.strip():
            raise ValueError("The coding model returned an empty segment.")
        start = source.find(segment_text, cursor)
        if start < 0:
            raise ValueError("The coding model returned non-verbatim or overlapping segments.")
        if source[cursor:start].strip():
            segments.append(_excluded(source[cursor:start]))
        code = item.get("code")
        if isinstance(code, str) and code in CODE_LABELS:
            segments.append({"text": segment_text, "code": code, "exclusion_reason": None})
        else:
            reason = item.get("exclusion_reason")
            if reason not in ("coordination", "greeting", "unresolved"):
                reason = "unresolved"
            segments.append(_excluded(segment_text, reason))
        cursor = start + len(segment_text)
    if source[cursor:].strip():
        segments.append(_excluded(source[cursor:]))
    return segments


def code_interaction(conversation_history):
    """Return all teacher turns with their ordered, individually coded segments."""
    transcript = [
        {"role": msg["role"], "text": str(msg.get("content", ""))}
        for msg in conversation_history
        if msg.get("role") in ("user", "assistant")
    ]
    teacher_turns = []
    for message in transcript:
        if message["role"] == "user":
            message["turn"] = len(teacher_turns) + 1
            teacher_turns.append(message)

    raw = call_openai(
        system_prompt=load_prompt("Coding_Prompt.txt"),
        user_input=json.dumps(transcript, ensure_ascii=False, indent=2),
        structured_output=CODING_OUTPUT_FORMAT,
    )
    result = _parse_json(raw)
    turns = result.get("turns")
    if not isinstance(turns, list):
        raise ValueError("The coding model did not return teacher turns.")

    by_turn = {}
    for item in turns:
        if not isinstance(item, dict):
            raise ValueError("The coding model returned an invalid turn.")
        turn = item.get("turn")
        if type(turn) is not int or not 1 <= turn <= len(teacher_turns) or turn in by_turn:
            raise ValueError("The coding model returned an invalid or duplicate turn number.")
        by_turn[turn] = item

    if len(by_turn) != len(teacher_turns):
        raise ValueError("The coding model omitted a teacher turn.")

    normalized_turns = []
    for message in teacher_turns:
        turn = message["turn"]
        segments = _normalize_segments(message["text"], by_turn[turn].get("segments"))
        normalized_turns.append({
            "turn": turn,
            "segments": segments,
            "codes": [segment["code"] for segment in segments if segment["code"]],
        })

    coding = {
        "schema": CODING_SCHEMA,
        "turns": normalized_turns,
        "summary": str(result.get("summary", "")),
    }
    coding["code_counts"] = count_valid_segments(coding)
    return coding
