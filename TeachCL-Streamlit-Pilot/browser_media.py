"""Deliver generated media through the Streamlit session itself."""

import base64
import html
import json

import streamlit as st


def show_chart(png):
    encoded = base64.b64encode(png).decode("ascii")
    st.html(
        f'<img src="data:image/png;base64,{encoded}" '
        'alt="Your interactions with Aiden in this task" '
        'style="display:block;width:100%;height:auto;">'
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
