"""Standalone TeachCL pilot for Streamlit Cloud and local development."""

import hmac
import html
import json
import re
import uuid
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import streamlit as st

from browser_media import download_file, show_chart
from conversation_export import (
    build_analysis_record, build_conversation_record, build_session_record,
    build_session_xlsx, format_session_text, utc_now,
)
from feedback_generator import feedback_sections, generate_feedback
from interaction_tracker import code_interaction
from llm_client import conversation_input, model_profile, stream_openai
from pattern_detector import detect_interaction_pattern
from prompts import load_prompt
from settings import get_setting
from social_modes import CODING_SCHEMA
from visualization.percentage_chart import (
    CHART_STYLE_VERSION,
    build_percentage_chart_data,
    render_percentage_doughnut_chart,
)


def _conversation_record(status="in_progress"):
    record = build_conversation_record(
        st.session_state.conversation_history,
        st.session_state.participant_id,
        st.session_state.research_session_id,
        st.session_state.session_started_at,
        status=status,
    )
    record["model_profile"] = st.session_state.get("model_profile")
    return record


def _show_participant_message(text):
    """Display the participant's original text and line breaks as typed."""
    st.html(f'<div class="participant-message-text">{html.escape(text)}</div>')


def _clear_analysis():
    st.session_state.analysis = None
    st.session_state.chart_bytes = None
    st.session_state.chart_style = None
    st.session_state.analysis_record = None
    st.session_state.analysis_stage = {}
    st.session_state.completed_session_record = None
    st.session_state.export_bytes = None
    st.session_state.collaboration_completed = False


def _new_conversation(participant_id):
    st.session_state.conversation_history = []
    st.session_state.participant_id = participant_id
    st.session_state.research_session_id = uuid.uuid4().hex
    st.session_state.session_started_at = utc_now()
    st.session_state.model_profile = model_profile()
    _clear_analysis()


def _return_to_id_form():
    st.session_state.pop("research_session_id", None)
    st.session_state.pop("participant_id", None)
    st.session_state.pop("participant_code_entry", None)
    st.session_state.conversation_history = []
    _clear_analysis()


def _file_stem(record):
    participant_id = str(record["participant_id"])
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", participant_id)
    if not stem or stem != participant_id:
        stem = f"{stem or 'participant'}_{record['session_id'][:8]}"
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", stem, re.IGNORECASE):
        stem = "P_" + stem
    return stem


def _build_download(record):
    """Package the workbook, JSON and TXT with the participant ID."""
    file_stem = _file_stem(record)
    folder_name = f"{file_stem}_data"
    zip_buffer = BytesIO()
    with ZipFile(zip_buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(f"{folder_name}/{file_stem}.xlsx", build_session_xlsx(record))
        archive.writestr(
            f"{folder_name}/{file_stem}.json",
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        )
        archive.writestr(f"{folder_name}/{file_stem}.txt", format_session_text(record))
    return zip_buffer.getvalue()


st.set_page_config(page_title="TeachCL Co-design Assistant", layout="centered", initial_sidebar_state="collapsed")
# Load the local chat and tidy chart legend styles on each rerun.
st.html(Path(__file__).with_name("ui.css"))
st.html(Path(__file__).with_name("chat_input_shortcuts.html"), unsafe_allow_javascript=True)
access_code = get_setting("TEACHCL_PILOT_ACCESS_CODE")
if access_code and not st.session_state.get("pilot_access_granted"):
    with st.form("pilot_access"):
        entered_code = st.text_input("Pilot access code", type="password")
        submitted = st.form_submit_button("Continue")
    if submitted:
        if hmac.compare_digest(entered_code.encode("utf-8"), access_code.encode("utf-8")):
            st.session_state.pilot_access_granted = True
            st.rerun()
        st.error("Incorrect access code.")
    st.stop()

if not get_setting("OPENAI_API_KEY"):
    st.error("The study OpenAI key is not configured. Please contact the study team.")
    st.stop()

try:
    max_turns = max(1, int(get_setting("TEACHCL_MAX_TURNS", "50")))
except ValueError:
    st.error("The study turn limit is not configured correctly.")
    st.stop()

if "research_session_id" not in st.session_state:
    st.title("TeachCL Co-design Assistant")
    with st.form("participant_entry"):
        participant_code = st.text_input("Participant code", max_chars=64, key="participant_code_entry")
        start = st.form_submit_button("Start conversation", type="primary")
    if start:
        if participant_code.strip():
            _new_conversation(participant_code.strip())
            st.rerun()
        st.error("Please enter your participant code.")
    st.stop()

if not st.session_state.conversation_history:
    st.session_state.model_profile = model_profile()
model_changed = st.session_state.get("model_profile") != model_profile()
previous_coding = st.session_state.analysis_stage.get("coding")
if not model_changed and previous_coding and previous_coding.get("schema") != CODING_SCHEMA:
    # Keep the dialogue, but reanalyze results from the former turn-level scheme.
    _clear_analysis()

if model_changed:
    st.info("The chatbot model or baseline prompt has changed. You can download your existing record and start a new conversation to use the updated settings.")
    if not st.session_state.collaboration_completed:
        record = _conversation_record()
        download_file("Download conversation so far (JSON)", json.dumps(record, ensure_ascii=False, indent=2),
                      f"{_file_stem(record)}_in_progress.json", "application/json")

finish_requested = False
if not st.session_state.collaboration_completed:
    st.title("TeachCL Co-design Assistant")
    st.caption("Co-design a lesson plan with AI, then review feedback and a visual reflection aid.")
    for message in st.session_state.conversation_history:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                _show_participant_message(message["content"])
            else:
                st.markdown(message["content"])

    turn_count = sum(m["role"] == "user" for m in st.session_state.conversation_history)
    if turn_count >= max_turns:
        st.info("The conversation has reached its turn limit. You can generate your reflection.")
    user_input = st.chat_input(
        "Share your instructional design ideas…",
        max_chars=8000,
        disabled=model_changed or st.session_state.collaboration_completed or turn_count >= max_turns,
    )
    if user_input:
        _clear_analysis()
        st.session_state.conversation_history.append({
            "role": "user", "content": user_input, "timestamp": utc_now(),
        })
        with st.chat_message("user"):
            _show_participant_message(user_input)
        streamed_chunks = []

        def _response_chunks():
            for chunk in stream_openai(
                system_prompt=load_prompt("System_Prompt.txt"),
                user_input=conversation_input(st.session_state.conversation_history),
            ):
                streamed_chunks.append(chunk)
                yield chunk

        try:
            with st.chat_message("assistant"):
                reply = st.write_stream(_response_chunks, cursor="▌")
            if not reply:
                raise RuntimeError("The model returned an empty reply.")
            st.session_state.conversation_history.append({
                "role": "assistant", "content": reply, "timestamp": utc_now(),
            })
        except Exception:
            if streamed_chunks:
                st.session_state.conversation_history.append({
                    "role": "assistant", "content": "".join(streamed_chunks),
                    "timestamp": utc_now(), "partial": True,
                })
            st.session_state.chat_error = True
        st.rerun()

    if st.session_state.pop("chat_error", False):
        st.error("Could not generate a complete response. Please continue the conversation or contact the study team.")

    st.divider()
    st.subheader("Interaction Feedback")
    st.write("Once you have finalized your instructional design, click below to receive your feedback and visual summary.")
    has_teacher_turn = any(m["role"] == "user" for m in st.session_state.conversation_history)
    finish_requested = st.button(
        "Finish and view feedback",
        disabled=model_changed or not has_teacher_turn or st.session_state.collaboration_completed,
    )
if finish_requested:
    history = st.session_state.conversation_history
    if st.session_state.analysis_record is None:
        st.session_state.analysis_record = build_analysis_record(
            st.session_state.participant_id,
            st.session_state.research_session_id,
            st.session_state.session_started_at,
        )
        st.session_state.analysis_record["analysis_timestamp"] = utc_now()
        st.session_state.analysis_stage = {}
    record = st.session_state.analysis_record
    stages = st.session_state.analysis_stage
    current_stage = "initialization"
    try:
        with st.spinner("Analyzing the collaboration and preparing feedback…"):
            current_stage = "interaction coding"
            if "coding" not in stages:
                coding = code_interaction(history)
                stages["coding"] = coding
                record["code_status"] = "complete"
                record["interaction_codes"] = coding
            coding = stages["coding"]

            current_stage = "interaction pattern detection"
            if "pattern" not in stages:
                pattern = detect_interaction_pattern(history, coding_result=coding)
                stages["pattern"] = pattern
                record["pattern_status"] = "complete"
                record["pattern"] = {
                    "name": pattern.get("pattern"),
                    "label": pattern.get("pattern_label"),
                    "p7_group": pattern.get("p7_group"),
                }
                record["research_log"] = pattern["research_log"]
            pattern = stages["pattern"]

            current_stage = "visualization"
            chart_data = build_percentage_chart_data(coding)
            if chart_data["show_chart"] and st.session_state.chart_bytes is None:
                try:
                    st.session_state.chart_bytes = render_percentage_doughnut_chart(chart_data)
                    st.session_state.chart_style = CHART_STYLE_VERSION
                except Exception:
                    # Preserve the numerical data for the required table fallback.
                    st.session_state.chart_bytes = None
            record["visualization"] = {
                "type": "percentage_doughnut",
                **chart_data,
                "render_mode": (
                    "withheld" if not chart_data["show_chart"]
                    else "doughnut" if st.session_state.chart_bytes else "table"
                ),
            }

            current_stage = "feedback generation"
            if "feedback" not in stages:
                feedback = generate_feedback(
                    conversation_history=history,
                    pattern_result=pattern,
                    interaction_codes=coding,
                )
                stages["feedback"] = feedback
                record["feedback_status"] = "complete"
                record["feedback_generated"] = True
                record["feedback_text"] = feedback.get("feedback")
                record["feedback_features"] = {
                    "validation": feedback.get("validation"),
                    "looking_back": feedback.get("looking_back"),
                    "looking_ahead": feedback.get("looking_ahead"),
                }
            record["analysis_status"] = "complete"
            record.pop("last_error_stage", None)
            record.pop("last_error_type", None)
            st.session_state.analysis = {"feedback": stages["feedback"]}

            current_stage = "record preparation"
            completed_record = build_session_record(
                _conversation_record(status="completed"), record
            )
            st.session_state.export_bytes = _build_download(completed_record)
            st.session_state.completed_session_record = completed_record
            st.session_state.collaboration_completed = True
            st.session_state.scroll_to_feedback = True
        st.rerun()
    except Exception as error:
        record["analysis_status"] = "partial"
        record["last_error_stage"] = current_stage
        record["last_error_type"] = type(error).__name__
        st.error(
            f"Analysis failed during {current_stage} ({type(error).__name__}). "
            "Your conversation is still available; please retry."
        )

analysis = st.session_state.analysis
if st.session_state.collaboration_completed and not model_changed:
    chart_data = st.session_state.completed_session_record["visualization"]
    feedback_result = analysis["feedback"]
    feedback = feedback_result["feedback"]
    if not chart_data["show_chart"]:
        # P0 presents only the fixed participation feedback in the reflection.
        with st.container(key="reflection_result"):
            st.markdown(feedback)
    else:
        if st.session_state.chart_bytes and st.session_state.get("chart_style") != CHART_STYLE_VERSION:
            try:
                st.session_state.chart_bytes = render_percentage_doughnut_chart(chart_data)
                st.session_state.chart_style = CHART_STYLE_VERSION
            except Exception:
                st.session_state.chart_bytes = None
        looking_back, looking_ahead = feedback_sections(feedback)
        with st.container(key="reflection_result"):
            st.header("Your Interaction with the Chatbot")
            st.caption("The chart shows the percentage of each type of contribution, with frequencies in parentheses.")
            with st.container(border=True, key="interaction_chart"):
                if st.session_state.chart_bytes:
                    show_chart(st.session_state.chart_bytes, chart_data)
                else:
                    st.table([
                        {
                            "Interaction": label.replace("Aiden's", "the chatbot's").replace("Aiden", "the chatbot"),
                            "Percentage": f"{chart_data['percentages'][label]:.1f}%",
                            "Contributions": count,
                        }
                        for label, count in chart_data["counts"].items()
                    ])
                    st.caption("Note. A single message may contain multiple contributions.")
            back_column, ahead_column = st.columns(2, gap="medium")
            with back_column:
                with st.container(key="looking_back"):
                    st.subheader("Looking back")
                    st.markdown(looking_back)
            with ahead_column:
                with st.container(key="looking_ahead"):
                    st.subheader("Looking ahead")
                    st.markdown(looking_ahead)

if st.session_state.collaboration_completed:
    completed_record = st.session_state.completed_session_record
    download_file(
        "Download complete session (ZIP)",
        data=st.session_state.export_bytes,
        filename=f"{_file_stem(completed_record)}_data.zip",
        mime="application/zip",
        primary=True,
    )

if model_changed:
    st.button("Start a new conversation", on_click=_return_to_id_form)

if st.session_state.pop("scroll_to_feedback", False):
    st.html(
        '<script>requestAnimationFrame(() => {'
        'document.querySelector(".st-key-reflection_result")?.scrollIntoView({block:"start"});'
        '});</script>',
        unsafe_allow_javascript=True,
    )
