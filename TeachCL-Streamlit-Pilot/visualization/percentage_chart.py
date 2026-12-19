"""Render the six-category, participant-facing interaction doughnut chart."""

from io import BytesIO
from textwrap import fill
from threading import Lock

import matplotlib

matplotlib.use("Agg")

from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from social_modes import DISPLAY_CATEGORIES, count_valid_segments


_render_lock = Lock()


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

    fig = Figure(figsize=(10.4, 6), dpi=160, facecolor="white")
    fig.text(
        0.5, 0.94, f"Your interactions with Aiden in this task (N = {total} segments)",
        ha="center", va="center", fontsize=15, fontweight="semibold", color="#16324A",
    )
    ax = fig.add_axes([0.03, 0.23, 0.39, 0.61])
    ax.pie(
        [counts[label] for label in labels],
        startangle=90,
        counterclock=False,
        colors=colors,
        wedgeprops={"width": 0.34, "edgecolor": "white", "linewidth": 1.5},
    )
    ax.text(0, 0.07, f"{total}", ha="center", va="center", fontsize=25, color="#16324A")
    ax.text(0, -0.15, "contributions", ha="center", va="center", fontsize=11, color="#536A7C")
    ax.set(aspect="equal")

    legend = fig.add_axes([0.45, 0.20, 0.52, 0.65])
    legend.set_axis_off()
    for index, (label, color) in enumerate(zip(labels, colors)):
        y = 0.94 - index * 0.162
        legend.add_patch(Rectangle((0, y - 0.025), 0.034, 0.05, color=color, transform=legend.transAxes))
        legend.text(0.055, y, fill(label, width=42), va="center", fontsize=10.4, color="#16324A")
        legend.text(
            1.0, y, f"{percentages[label]:.1f}% ({counts[label]})",
            ha="right", va="center", fontsize=10.4, fontweight="semibold", color="#16324A",
        )

    fig.text(
        0.05, 0.13,
        f"Connecting + questioning together: {chart_data['connecting_and_questioning']:.1f}%",
        fontsize=11, fontweight="semibold", color="#16324A",
    )
    fig.text(
        0.95, 0.13, f"Questioning: {chart_data['questioning']:.1f}%",
        ha="right", fontsize=11, fontweight="semibold", color="#16324A",
    )
    fig.text(
        0.05, 0.065, "Each message may contain multiple contributions.",
        fontsize=10, color="#536A7C",
    )

    image = BytesIO()
    fig.savefig(image, format="png", facecolor="white")
    return image.getvalue()
