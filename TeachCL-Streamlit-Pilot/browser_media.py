"""Deliver generated media through the Streamlit session itself."""

import base64
import html
import json
from math import cos, radians, sin
from pathlib import Path

import streamlit as st
from social_modes import DISPLAY_CATEGORIES, doughnut_start_angle


def _callout_groups(counts, total):
    """Assign nonzero contribution labels to the sides of their actual sectors."""
    groups = {-1: [], 1: []}
    vertical = []
    start = doughnut_start_angle(counts)
    for label in DISPLAY_CATEGORIES:
        count = counts[label]
        if not count:
            continue
        end = start + 360 * count / total
        middle = (start + end) / 2
        entry = {"label": label, "start": start, "end": end, "anchor": middle}
        x = sin(radians(middle))
        if abs(x) < 0.12:
            vertical.append(entry)
        else:
            groups[1 if x > 0 else -1].append(entry)
        start = end

    for entry in vertical:
        side = min(groups, key=lambda direction: len(groups[direction]))
        middle = entry["anchor"]
        offset = min(30, (entry["end"] - entry["start"]) / 4)
        entry["anchor"] += offset * side * (1 if cos(radians(middle)) >= 0 else -1)
        groups[side].append(entry)

    for entries in groups.values():
        entries.sort(key=lambda entry: -cos(radians(entry["anchor"])))
    return groups


def show_chart(png, chart_data=None):
    encoded = base64.b64encode(png).decode("ascii")
    image = (
        f'<img class="callout-chart" src="data:image/png;base64,{encoded}" '
        'alt="Your interactions with Aiden in this task" '
        'style="display:block;width:100%;height:auto;">'
    )
    if not chart_data:
        st.html(image)
        return

    total = chart_data["total"]
    counts = chart_data["counts"]
    percentages = chart_data["percentages"]
    stops = []
    current = 0
    for label, (_, color) in DISPLAY_CATEGORIES.items():
        count = counts[label]
        if count:
            end = current + count * 100 / total
            stops.append(f"{color} {current:.8f}% {end:.8f}%")
            current = end
    gradient = (
        f"conic-gradient(from {doughnut_start_angle(counts):.8f}deg, " + ", ".join(stops) + ")"
        if len(stops) > 1
        else stops[0].split()[0]
    )

    def label_markup(entry):
        label = entry["label"]
        color = DISPLAY_CATEGORIES[label][1]
        count = counts[label]
        percentage = f"{percentages[label]:.1f}%"
        title = html.escape(label.replace("Aiden's", "the chatbot's").replace("Aiden", "the chatbot"))
        attributes = ""
        if count:
            attributes = (
                f' class="has-slice" data-slice-start="{entry["start"]}" data-slice-end="{entry["end"]}"'
                f' data-anchor-angle="{entry["anchor"]}" data-color="{color}"'
                f' data-percentage="{percentage}" data-count="{count}"'
            )
        return (
            f'<li{attributes}><span class="chart-swatch" style="background:{color}"></span>'
            f'<span class="chart-label">{title}</span>'
            f'<strong class="chart-value">{percentage} ({count})</strong></li>'
        )

    groups = _callout_groups(counts, total)

    def side_markup(side):
        entries = groups[side]
        align = ""
        if len(entries) == 1:
            y = -cos(radians(entries[0]["anchor"]))
            align = " single-top" if y < -0.3 else " single-bottom" if y > 0.3 else " single-center"
        name = "left" if side < 0 else "right"
        return (
            f'<ul class="compact-chart-labels chart-labels-{name}{align}">'
            + "".join(label_markup(entry) for entry in entries)
            + "</ul>"
        )

    empty = "".join(label_markup({"label": label}) for label in DISPLAY_CATEGORIES if not counts[label])
    zero_group = f'<ul class="chart-zero-categories">{empty}</ul>' if empty else ""
    script = (Path(__file__).with_name("visualization") / "chart_callouts.js").read_text(encoding="utf-8")
    st.html(
        '<div class="interaction-chart-responsive">'
        f'<div class="wide-chart">{image}</div>'
        '<div class="compact-chart">'
        f'{side_markup(-1)}'
        f'<div class="compact-doughnut" style="background:{gradient}" '
        f'role="img" aria-label="Distribution of {total} contributions">'
        f'<div class="compact-doughnut-center"><strong>{total}</strong><span>contributions</span></div></div>'
        f'{side_markup(1)}'
        f'{zero_group}'
        '<p class="compact-chart-note">Note. A single message may contain multiple contributions.</p>'
        '<canvas class="compact-callout-canvas" aria-hidden="true"></canvas>'
        f'</div></div><script>{script}</script>',
        unsafe_allow_javascript=True,
    )


def download_file(label, data, filename, mime, *, primary=False):
    if isinstance(data, str):
        data = data.encode("utf-8")
    encoded = base64.b64encode(data).decode("ascii")
    background = "#ff4b4b" if primary else "#ffffff"
    foreground = "#ffffff" if primary else "#31333f"
    border = "#ff4b4b" if primary else "#d0d3d9"
    # All payload bytes are base64 encoded; the filename and MIME type are app generated.
    st.iframe(
        f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
body {{ margin: 0; font-family: system-ui, sans-serif; }}
button {{ font: inherit; padding: 10px 15px; border-radius: 8px; cursor: pointer;
    background: {background}; color: {foreground}; border: 1px solid {border}; }}
</style></head><body>
<button id="download" type="button">{html.escape(label)}</button>
<script>
document.getElementById("download").addEventListener("click", () => {{
    const raw = atob("{encoded}");
    const bytes = Uint8Array.from(raw, char => char.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], {{type: {json.dumps(mime)}}}));
    const link = document.createElement("a");
    link.href = url;
    link.download = {json.dumps(filename)};
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
}});
</script></body></html>""",
        height=52,
    )
