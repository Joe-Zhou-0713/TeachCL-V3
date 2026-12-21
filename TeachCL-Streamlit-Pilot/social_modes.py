"""Shared definitions and segment counts for adaptive reflection."""

CODE_LABELS = {
    "S1": "Sharing your own ideas or information",
    "S2a": "Asking Aiden to generate or revise a design",
    "S2b": "Asking for feedback",
    "S2c": "Asking for explanations",
    "S3": "Accepting suggestions without further discussion",
    "S4": "Connecting Aiden's ideas with your own to develop the design",
    "S5": "Questioning, qualifying or changing Aiden's suggestions to address limitations",
}

# S2b and S2c remain separate in the research data.
DISPLAY_CATEGORIES = {
    CODE_LABELS["S1"]: (("S1",), "#B5D4F4"),
    CODE_LABELS["S2a"]: (("S2a",), "#378ADD"),
    "Asking for feedback or explanations": (("S2b", "S2c"), "#185FA5"),
    CODE_LABELS["S3"]: (("S3",), "#EF9F27"),
    CODE_LABELS["S4"]: (("S4",), "#5DCAA5"),
    CODE_LABELS["S5"]: (("S5",), "#0F6E56"),
}

CODING_SCHEMA = "social_modes_v1"


def doughnut_start_angle(counts):
    """Center the largest sector at the bottom, preserving category order."""
    labels = list(DISPLAY_CATEGORIES)
    total = sum(counts.values())
    if not total:
        return 0.0
    largest_index = max(range(len(labels)), key=lambda index: counts[labels[index]])
    previous = sum(counts[label] for label in labels[:largest_index])
    return (180 - 360 * (previous + counts[labels[largest_index]] / 2) / total) % 360


def count_valid_segments(coding_result):
    """Count one final code per valid segment, including repeated codes."""
    counts = dict.fromkeys(CODE_LABELS, 0)
    for turn in (coding_result or {}).get("turns", []):
        for segment in turn.get("segments", []):
            code = segment.get("code")
            if code in counts:
                counts[code] += 1
    return counts
