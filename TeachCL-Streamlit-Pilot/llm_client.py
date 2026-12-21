"""Small OpenAI Responses API wrapper used by every model-backed feature."""

import hashlib
from openai import OpenAI

from prompts import load_prompt
from settings import get_setting

MODEL_NAME = "gpt-6.2-sol"
REASONING_EFFORT = "low"
RESPONSE_VERBOSITY = "medium"

def model_name():
    return MODEL_NAME


def model_profile():
    """Shared baseline configuration for each study arm's co-design chatbot."""
    return {
        "model": MODEL_NAME,
        "reasoning_effort": REASONING_EFFORT,
        "response_verbosity": RESPONSE_VERBOSITY,
        "temperature": None,
        "base_prompt": "System_Prompt.txt",
        "base_prompt_sha256": hashlib.sha256(load_prompt("System_Prompt.txt").encode("utf-8")).hexdigest(),
        "coding_output": "strict_json_schema",
        "feedback_pattern_selection": "deterministic_segment_thresholds",
    }


def _client():
    key = get_setting("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("The study OpenAI key is not configured.")
    return OpenAI(api_key=key)


def call_openai(system_prompt, user_input, *, structured_output=None):
    """Call the configured model using the server's study key."""
    client = _client()
    text = {"format": structured_output} if structured_output else {"verbosity": RESPONSE_VERBOSITY}
    response = client.responses.create(
        model=model_name(),
        reasoning={"effort": REASONING_EFFORT},
        text=text,
        instructions=system_prompt,
        input=user_input,
    )
    return response.output_text


def stream_openai(system_prompt, user_input):
    """Yield response text as the Responses API produces it."""
    client = _client()
    stream = client.responses.create(
        model=model_name(),
        reasoning={"effort": REASONING_EFFORT},
        text={"verbosity": RESPONSE_VERBOSITY},
        instructions=system_prompt,
        input=user_input,
        stream=True,
    )
    for event in stream:
        if event.type == "response.output_text.delta" and event.delta:
            yield event.delta


def conversation_input(messages):
    """Convert app messages into the Responses API's role/content format."""
    return [
        {"role": item["role"], "content": item["content"]}
        for item in messages
        if item.get("role") in {"user", "assistant"}
    ]
