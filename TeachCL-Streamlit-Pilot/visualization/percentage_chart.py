"""Render the six-category, participant-facing interaction doughnut chart."""

from io import BytesIO
from math import cos, radians, sin
from textwrap import fill
from threading import Lock

import matplotlib

matplotlib.use("Agg")

from matplotlib.figure import Figure
from matplotlib.colors import to_rgb

from social_modes import DISPLAY_CATEGORIES, count_valid_segments, doughnut_start_angle


_render_lock = Lock()
CHART_STYLE_VERSION = "callout_labels_v4"


def build_percentage_chart_data(coding_result):
    """Aggregate valid segments, combining S2b and S2c only for display."""
    code_counts = count_valid_segments(coding_result)
    total = sum(code_counts.values())

    def percent(count):
        return round(count * 100 / total, 1) if total else 0.0

    counts = {
        label: sum(code_counts[code] for code in codes)
        for label, (codes, _) in DISPLAY_CATEGORIES.items()
    }
    return {
        "counts": counts,
        "percentages": {label: percent(count) for label, count in counts.items()},
        "total": total,
        "connecting_and_questioning": percent(code_counts["S4"] + code_counts["S5"]),
        "questioning": percent(code_counts["S5"]),
        "show_chart": total > 5,
    }


def render_percentage_doughnut_chart(chart_data):
    """Render the chart only when at least six valid segments exist."""
    if not chart_data or not chart_data["show_chart"]:
        return None

    with _render_lock:
        return _render_chart(chart_data)


def _render_chart(chart_data):
    labels = list(DISPLAY_CATEGORIES)
    colors = [DISPLAY_CATEGORIES[label][1] for label in labels]
    counts = chart_data["counts"]
    percentages = chart_data["percentages"]
    total = chart_data["total"]

    zero_labels = [label for label in labels if not counts[label]]
    extra_rows = len(zero_labels)
    figure_height = 6.8 + extra_rows * 0.33
    fig = Figure(figsize=(11.8, figure_height), dpi=160, facecolor="white")
    ax = fig.add_axes([0.015, (0.78 + extra_rows * 0.33) / figure_height, 0.97, 5.9 / figure_height])
    wedges, _ = ax.pie(
        [counts[label] for label in labels],
        startangle=(90 - doughnut_start_angle(counts)) % 360,
        counterclock=False,
        colors=colors,
        wedgeprops={"width": 0.54, "edgecolor": "white", "linewidth": 1.6},
    )
    ax.text(0, 0.07, f"{total}", ha="center", va="center", fontsize=32, fontweight="semibold", color="#16324A")
    ax.text(0, -0.13, "contributions", ha="center", va="center", fontsize=14, color="#536A7C")
    ax.set(aspect="equal")
    ax.set_xlim(-2.88, 2.88)
    ax.set_ylim(-1.45, 1.45)
    ax.axis("off")

    sides = {-1: [], 1: []}
    for label, color, wedge in zip(labels, colors, wedges):
        if not counts[label]:
            continue
        angle = radians((wedge.theta1 + wedge.theta2) / 2)
        x, y = cos(angle), sin(angle)
        side = 1 if x >= 0 else -1
        if abs(x) < 0.12:
            side = min(sides, key=lambda direction: len(sides[direction]))
        value = f"{percentages[label]:.1f}% ({counts[label]})"
        line_color = tuple(channel * 0.72 for channel in to_rgb(color))
        # Very narrow slices cannot accommodate a horizontal value without overlap.
        value_on_slice = counts[label] * 100 / total >= 4.0
        if value_on_slice:
            red, green, blue = to_rgb(color)
            luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
            ax.text(0.74 * x, 0.74 * y, value, ha="center", va="center",
                    fontsize=12.5, fontweight="semibold",
                    color="#ffffff" if luminance < 0.47 else "#16324A")
        display_label = _display_label(label)
        if not value_on_slice:
            display_label += f"\n{value}"
        # A near-vertical wedge connects from its chosen side of the arc.
        if abs(x) < 0.12:
            offset = min(30, (wedge.theta2 - wedge.theta1) / 4)
            anchor_angle = angle - radians(offset) * side * (1 if y > 0 else -1)
            x, y = cos(anchor_angle), sin(anchor_angle)
        sides[side].append((y, x, fill(display_label, width=24), line_color))

    for side, entries in sides.items():
        entries.sort(key=lambda item: item[0])
        positions = _label_positions(
            [entry[0] for entry in entries], [entry[2].count("\n") + 1 for entry in entries]
        )
        for (y, x, label, color), position in zip(entries, positions):
            anchor_x, anchor_y = 0.95 * x, 0.95 * y
            ax.plot([anchor_x, side * 1.12, side * 1.30],
                    [anchor_y, position, position], color=color, linewidth=1.2)
            ax.scatter([anchor_x], [anchor_y], color=[color], s=22, zorder=5)
            ax.text(side * 1.35, position, label, va="center",
                    ha="left" if side > 0 else "right", fontsize=14, color="#16324A")

    for index, label in enumerate(zero_labels):
        x = 0.055
        y = (0.78 + (extra_rows - index - 1) * 0.33) / figure_height
        fig.text(x, y, "●", color=DISPLAY_CATEGORIES[label][1], fontsize=12, va="center")
        fig.text(x + 0.022, y, f"{_display_label(label)} — 0.0% (0)",
                 fontsize=12, color="#536A7C", va="center")

    fig.text(
        0.5, 0.038, "Note. A single message may contain multiple contributions.",
        ha="center", fontsize=12, style="italic", color="#536A7C",
    )

    image = BytesIO()
    fig.savefig(image, format="png", facecolor="white")
    return image.getvalue()


def _display_label(label):
    return label.replace("Aiden's", "the chatbot's").replace("Aiden", "the chatbot")


def _label_positions(values, lines):
    """Keep labels in vertical order with enough separation for wrapped text."""
    if not values:
        return []
    lower, upper = -1.34, 1.34
    half_heights = [0.062 * count for count in lines]
    margin = 0.07
    positions = [max(lower + half_heights[0], min(upper - half_heights[0], values[0]))]
    for index, value in enumerate(values[1:], start=1):
        separation = half_heights[index - 1] + half_heights[index] + margin
        positions.append(max(positions[-1] + separation, min(upper - half_heights[index], value)))
    overflow = max(0, positions[-1] + half_heights[-1] - upper)
    return [position - overflow for position in positions]
