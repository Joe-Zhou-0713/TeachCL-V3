"""Select one adaptive feedback pattern using exact segment-count thresholds."""

from interaction_tracker import code_interaction
from social_modes import count_valid_segments


PATTERNS = {
    "P0": "Insufficient interaction",
    "P1": "Critical examination with limited integration",
    "P2": "Integration with limited critical examination",
    "P3": "Consolidate substantive engagement",
    "P4": "Feedback, clarification or acceptance",
    "P5": "Generation requests",
    "P6": "Externalization",
    "P7": "Mixed interaction",
}


def detect_interaction_pattern(conversation_history, coding_result=None):
    coding = coding_result if coding_result is not None else code_interaction(conversation_history)
    counts = count_valid_segments(coding)
    n = sum(counts.values())
    combined = counts["S4"] + counts["S5"]
    # Insertion order also implements the specified group tie-break.
    groups = {
        "G3": counts["S2b"] + counts["S2c"] + counts["S3"],
        "G2": counts["S2a"],
        "G1": counts["S1"],
    }
    rules_checked = []

    def check(rule, condition):
        rules_checked.append(f"{rule}: {str(condition).lower()}")
        return condition

    p7_group = None
    # Compare integer products so decisions never depend on rounding.
    if not check("N > 5", n > 5):
        pattern = "P0"
    elif check("P1 (S5 > 30% and S4 < 10%)", counts["S5"] * 10 > n * 3 and counts["S4"] * 10 < n):
        pattern = "P1"
    elif check("P2 (S4 > 30% and S5 < 10%)", counts["S4"] * 10 > n * 3 and counts["S5"] * 10 < n):
        pattern = "P2"
    elif check("P3 (T >= 40%)", combined * 5 >= n * 2):
        pattern = "P3"
    elif check("P4 (G3 > 30%)", groups["G3"] * 10 > n * 3):
        pattern = "P4"
    elif check("P5 (G2 > 30%)", groups["G2"] * 10 > n * 3):
        pattern = "P5"
    elif check("P6 (G1 > 30%)", groups["G1"] * 10 > n * 3):
        pattern = "P6"
    else:
        pattern = "P7"
        p7_group = max(groups, key=groups.get)
        rules_checked.append("P7 (no group > 30%): true")

    def percent(count):
        return round(count * 100 / n, 2) if n else 0.0

    research_log = {
        "N": n,
        "counts": counts,
        "p": {code: percent(count) for code, count in counts.items()},
        "T": percent(combined),
        **{group: percent(count) for group, count in groups.items()},
        "rules_checked": rules_checked,
        "pattern": pattern,
        "p7_group": p7_group,
    }
    return {
        "pattern": pattern,
        "pattern_label": PATTERNS[pattern],
        "p7_group": p7_group,
        "research_log": research_log,
    }
