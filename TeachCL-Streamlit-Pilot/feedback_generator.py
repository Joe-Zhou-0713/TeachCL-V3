"""Generate adaptive feedback from the selected research pattern."""

import json
import re

from llm_client import call_openai
from prompts import load_prompt


P0_FEEDBACK = (
    "This design phase included only a few coded contributions, so there is limited evidence "
    "to reflect on your collaboration with Aiden. In your next design phase, try to engage "
    "further by sharing your ideas and discussing at least one of Aiden's suggestions before "
    "moving on. What would you like to explore together in the next phase?"
)


def load_feedback_prompt():
    return load_prompt("Scaffolding_Feedback.txt")


def validate_feedback(feedback_text):
    """Check user-facing constraints without evaluating pedagogical content."""
    errors = []
    sentence_count = len(re.findall(r"[.!?](?=\s|$)", feedback_text))
    if not 2 <= sentence_count <= 4:
        errors.append("Use 2–4 sentences.")
    if feedback_text.count("?") != 1 or not feedback_text.endswith("?"):
        errors.append("End with exactly one open reflective question.")
    if re.search(r"\b(?:S[1-5][abc]?|P[0-7]|G[1-3])\b|<research_log>|</research_log>", feedback_text, re.IGNORECASE):
        errors.append("Remove internal codes and research logs.")
    if re.search(r"^\s*(?:[-*#]|\d+\.)\s", feedback_text, re.MULTILINE):
        errors.append("Use connected prose without headings or lists.")
    return {
        "is_valid": not errors,
        "errors": errors,
        "word_count": len(feedback_text.split()),
        "sentence_count": sentence_count,
    }


def feedback_sections(feedback_text):
    """Split the two feedback paragraphs; earlier session records may have one paragraph."""
    parts = re.split(r"\n\s*\n", feedback_text.strip(), maxsplit=1)
    if len(parts) == 2:
        return tuple(part.strip() for part in parts)
    sentences = re.split(r"(?<=[.!?])\s+", feedback_text.strip())
    split_at = max(1, len(sentences) - 2)
    return " ".join(sentences[:split_at]), " ".join(sentences[split_at:])


def _validate_targeted_feedback(feedback_text):
    validation = validate_feedback(feedback_text)
    paragraphs = re.split(r"\n\s*\n", feedback_text.strip())
    if len(paragraphs) != 2 or not all(paragraph.strip() for paragraph in paragraphs):
        validation["errors"].append("Return exactly two paragraphs separated by a blank line.")
    validation["is_valid"] = not validation["errors"]
    return validation


def generate_feedback(conversation_history, pattern_result, interaction_codes=None, teacher_declined=False):
    if teacher_declined:
        return {
            "feedback": "Understood. We can close our reflection here.",
            "validation": {"is_valid": True, "errors": [], "word_count": None, "sentence_count": None},
        }

    if pattern_result["pattern"] == "P0":
        return {"feedback": P0_FEEDBACK, "validation": validate_feedback(P0_FEEDBACK)}

    payload = {
        "conversation_history": conversation_history,
        "coded_transcript": interaction_codes,
        "selected_pattern": pattern_result["pattern"],
        "research_log": pattern_result["research_log"],
    }
    prompt = load_feedback_prompt()
    feedback_text = call_openai(system_prompt=prompt, user_input=json.dumps(payload, ensure_ascii=False)).strip()
    validation = _validate_targeted_feedback(feedback_text)
    if not validation["is_valid"]:
        payload["format_corrections"] = validation["errors"]
        feedback_text = call_openai(system_prompt=prompt, user_input=json.dumps(payload, ensure_ascii=False)).strip()
        validation = _validate_targeted_feedback(feedback_text)
    if not validation["is_valid"]:
        raise ValueError("The feedback model did not return valid participant-facing feedback.")
    looking_back, looking_ahead = feedback_sections(feedback_text)
    return {
        "feedback": feedback_text,
        "looking_back": looking_back,
        "looking_ahead": looking_ahead,
        "validation": validation,
    }
