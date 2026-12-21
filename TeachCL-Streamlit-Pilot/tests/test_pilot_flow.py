"""Verify the adaptive reflection rules, chart, participant UI and data export."""

import base64
import json
import os
from io import BytesIO
from math import radians, sin
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from feedback_generator import P0_FEEDBACK, generate_feedback
from browser_media import _callout_groups, show_chart, download_file
from interaction_tracker import CODING_OUTPUT_FORMAT
from llm_client import call_openai, model_profile, stream_openai
from pattern_detector import detect_interaction_pattern
from social_modes import CODE_LABELS, DISPLAY_CATEGORIES, doughnut_start_angle
from visualization.percentage_chart import build_percentage_chart_data, render_percentage_doughnut_chart


def coding_from_counts(**counts):
    return {"turns": [{"turn": 1, "segments": [
        {"text": "Test contribution", "code": code}
        for code, count in counts.items()
        for _ in range(count)
    ]}]}


def model_turn(turn, *segments):
    return {
        "turn": turn,
        "segments": [
            {"text": text, "code": code, "exclusion_reason": None if code else "greeting"}
            for text, code in segments
        ],
    }


class DecisionTests(unittest.TestCase):
    def test_patterns_and_exact_boundaries(self):
        examples = [
            ({}, "P0", None),
            ({"S1": 5}, "P0", None),
            ({"S5": 3, "S1": 3}, "P1", None),
            ({"S4": 4, "S1": 6}, "P2", None),
            ({"S4": 3, "S5": 1, "S1": 6}, "P3", None),
            ({"S4": 1, "S5": 4, "S1": 5}, "P3", None),
            ({"S5": 3, "S2b": 4, "S1": 3}, "P4", None),
            ({"S2a": 4, "S1": 3, "S3": 1, "S4": 1, "S5": 1}, "P5", None),
            ({"S1": 4, "S2a": 3, "S3": 1, "S4": 1, "S5": 1}, "P6", None),
            ({"S1": 3, "S2a": 3, "S3": 3, "S4": 1}, "P7", "G3"),
            ({"S1": 2, "S2a": 3, "S3": 2, "S4": 2, "S5": 1}, "P7", "G2"),
            ({"S1": 3, "S2a": 2, "S3": 2, "S4": 2, "S5": 1}, "P7", "G1"),
        ]
        for counts, expected, group in examples:
            with self.subTest(counts=counts):
                result = detect_interaction_pattern([], coding_from_counts(**counts))
                log = result["research_log"]
                self.assertEqual(result["pattern"], expected)
                self.assertEqual(log["p7_group"], group)
                self.assertEqual(log["N"], sum(counts.values()))
                self.assertEqual(set(log["counts"]), set(CODE_LABELS))
                self.assertEqual(log["rules_checked"][0], f"N > 5: {str(log['N'] > 5).lower()}")

    def test_chart_and_p0(self):
        data = build_percentage_chart_data(coding_from_counts(S1=7, S2a=9, S2b=2, S2c=2, S3=5, S4=2, S5=18))
        self.assertEqual(data["total"], 45)
        self.assertEqual(list(data["counts"]), list(DISPLAY_CATEGORIES))
        self.assertEqual(data["counts"]["Asking for feedback or explanations"], 4)
        self.assertEqual(data["percentages"]["Asking for feedback or explanations"], 8.9)
        self.assertEqual(data["connecting_and_questioning"], 44.4)
        self.assertEqual(data["questioning"], 40.0)
        self.assertTrue(all(not label.startswith("S") or label.startswith("Sharing") for label in data["counts"]))
        self.assertEqual(render_percentage_doughnut_chart(data)[:8], b"\x89PNG\r\n\x1a\n")
        for n in (0, 5):
            coding = coding_from_counts(S1=n)
            self.assertIsNone(render_percentage_doughnut_chart(build_percentage_chart_data(coding)))
            pattern = detect_interaction_pattern([], coding)
            with patch("feedback_generator.call_openai") as call:
                self.assertEqual(generate_feedback([], pattern, coding)["feedback"], P0_FEEDBACK)
                call.assert_not_called()

    def test_compact_callouts_match_actual_sectors(self):
        examples = [
            {"S1": 7, "S2a": 9, "S2b": 2, "S2c": 2, "S3": 5, "S4": 2, "S5": 18},
            {"S1": 9, "S2a": 1},
            {"S1": 12},
        ]
        for codes in examples:
            data = build_percentage_chart_data(coding_from_counts(**codes))
            names = list(DISPLAY_CATEGORIES)
            largest = max(range(len(names)), key=lambda index: data["counts"][names[index]])
            before = sum(data["counts"][name] for name in names[:largest])
            midpoint = (doughnut_start_angle(data["counts"]) + 360 * (before + data["counts"][names[largest]] / 2) / data["total"]) % 360
            self.assertAlmostEqual(midpoint, 180)
            groups = _callout_groups(data["counts"], data["total"])
            entries = [entry for group in groups.values() for entry in group]
            self.assertCountEqual([entry["label"] for entry in entries], [label for label, count in data["counts"].items() if count])
            for side, group in groups.items():
                for entry in group:
                    if data["counts"][entry["label"]]:
                        self.assertLess(entry["start"], entry["anchor"])
                        self.assertLess(entry["anchor"], entry["end"])
                        self.assertGreaterEqual(side * sin(radians(entry["anchor"])), -0.12)
            with patch("browser_media.st.html") as html_call:
                show_chart(b"chart", data)
                markup = html_call.call_args.args[0]
                self.assertEqual(markup.count('class="has-slice"'), sum(bool(n) for n in data["counts"].values()))
                self.assertIn('class="compact-callout-canvas"', markup)
                self.assertEqual('class="chart-zero-categories"' in markup, any(not n for n in data["counts"].values()))
                self.assertTrue(html_call.call_args.kwargs["unsafe_allow_javascript"])


class ModelProfileTests(unittest.TestCase):
    def test_shared_model_and_output_config(self):
        response = Mock(output_text="Result")
        event = Mock(type="response.output_text.delta", delta="Result")
        with patch("llm_client._client") as client:
            create = client.return_value.responses.create
            create.side_effect = [response, response, [event]]
            call_openai("Coding", "Input", structured_output=CODING_OUTPUT_FORMAT)
            call_openai("Feedback", "Input")
            self.assertEqual(list(stream_openai("Chat", "Input")), ["Result"])
            requests = [item.kwargs for item in create.call_args_list]
        for request in requests:
            self.assertEqual(request["model"], "gpt-6.2-sol")
            self.assertEqual(request["reasoning"], {"effort": "low"})
            self.assertNotIn("temperature", request)
        self.assertEqual(requests[0]["text"]["format"]["type"], "json_schema")
        self.assertTrue(requests[0]["text"]["format"]["strict"])
        self.assertEqual(requests[1]["text"], {"verbosity": "medium"})
        self.assertEqual(requests[2]["text"], {"verbosity": "medium"})


class BrowserMediaTests(unittest.TestCase):
    def test_chart_and_file_are_embedded_in_browser_payload(self):
        chart = render_percentage_doughnut_chart(build_percentage_chart_data(coding_from_counts(S1=6)))
        with patch("browser_media.st.html") as html_call, patch("browser_media.st.iframe") as iframe_call:
            show_chart(chart)
            download_file("Download complete session (ZIP)", b"PK\x03\x04test", "123_data.zip", "application/zip", primary=True)
            image_markup = html_call.call_args.args[0]
            self.assertIn("data:image/png;base64," + base64.b64encode(chart).decode("ascii"), image_markup)
            download_markup = iframe_call.call_args.args[0]
            self.assertIn('atob("' + base64.b64encode(b"PK\x03\x04test").decode("ascii") + '")', download_markup)
            self.assertIn('link.download = "123_data.zip"', download_markup)
            self.assertIn("URL.createObjectURL", download_markup)


class PilotFlowTests(unittest.TestCase):
    settings = {
        "OPENAI_API_KEY": "test-key-not-used",
        "TEACHCL_PILOT_ACCESS_CODE": "",
        "TEACHCL_LOCAL_DEV": "true",
        "TEACHCL_MAX_TURNS": "50",
    }

    def start_conversation(self, participant_code="000123"):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        self.assertFalse(app.chat_input)
        next(button for button in app.button if button.label == "Start conversation").click().run()
        self.assertFalse(app.chat_input)
        self.assertTrue(app.error)
        app.text_input[0].set_value(participant_code)
        next(button for button in app.button if button.label == "Start conversation").click().run()
        self.assertFalse(app.exception, str(app.exception))
        self.assertEqual(app.session_state["participant_id"], participant_code)
        return app

    def test_participant_message_keeps_line_breaks_and_plain_text(self):
        message = "Content goal: understand <past tense>\n\nActivity flow:\n  1. Pair work\n  2. Diary writing"
        with patch.dict(os.environ, self.settings), \
                patch("llm_client.stream_openai", return_value=iter(["Test reply"])):
            app = self.start_conversation()
            app.chat_input[0].set_value(message).run()
            self.assertFalse(app.exception, str(app.exception))
            self.assertEqual(app.session_state["conversation_history"][0]["content"], message)
            payloads = [element.proto.body for element in app.get("html")]
            expected = 'Content goal: understand &lt;past tense&gt;\n\nActivity flow:\n  1. Pair work\n  2. Diary writing'
            self.assertTrue(any(f'<div class="participant-message-text">{expected}</div>' in body for body in payloads))

    def test_chat_reflection_and_export(self):
        first = "Hi! My students are 11. Please design a lesson. Can you review my draft?"
        second = "Why did you suggest groups? I can combine your idea with paper strips. Large groups may hide misconceptions."
        coding = {"turns": [
            model_turn(1, ("Hi!", None), ("My students are 11.", "S1"),
                       ("Please design a lesson.", "S2a"), ("Can you review my draft?", "S2b")),
            model_turn(2, ("Why did you suggest groups?", "S2c"),
                       ("I can combine your idea with paper strips.", "S4"),
                       ("Large groups may hide misconceptions.", "S5")),
        ]}
        feedback = ("You worked on a fractions lesson. You asked Aiden to explain its group suggestion.\n\n"
                    "Next time, discuss how its suggestions connect to your own design ideas. "
                    "What would you examine further in the next phase?")
        with patch.dict(os.environ, self.settings), \
                patch("llm_client.stream_openai", side_effect=lambda **kwargs: iter(["Test reply"])), \
                patch("interaction_tracker.call_openai", return_value=json.dumps(coding)) as coding_call, \
                patch("feedback_generator.call_openai", return_value=feedback) as feedback_call:
            app = self.start_conversation()
            self.assertFalse(app.exception, str(app.exception))
            for message in (first, second):
                app.chat_input[0].set_value(message).run()
                self.assertFalse(app.exception, str(app.exception))
            session_id = app.session_state["research_session_id"]
            next(button for button in app.button if button.label == "Finish and view feedback").click().run()
            self.assertFalse(app.exception, str(app.exception))
            self.assertTrue(app.session_state["collaboration_completed"])
            app.run()
            self.assertFalse(app.chat_input)
            self.assertFalse(app.chat_message)
            self.assertFalse(app.success)
            self.assertIn("Your Interaction with the Chatbot", [item.value for item in app.header])
            self.assertIn("Looking back", [item.value for item in app.subheader])
            self.assertIn("Looking ahead", [item.value for item in app.subheader])
            self.assertIn(feedback.split("\n\n")[0], [item.value for item in app.markdown])
            self.assertIn(feedback.split("\n\n")[1], [item.value for item in app.markdown])
            self.assertEqual(app.session_state["chart_bytes"][:8], b"\x89PNG\r\n\x1a\n")
            model_input = json.loads(coding_call.call_args.kwargs["user_input"])
            self.assertEqual([msg["turn"] for msg in model_input if msg["role"] == "user"], [1, 2])

            with ZipFile(BytesIO(app.session_state["export_bytes"])) as archive:
                record = json.loads(archive.read(next(n for n in archive.namelist() if n.endswith(".json"))))
                workbook = load_workbook(BytesIO(archive.read(next(n for n in archive.namelist() if n.endswith(".xlsx")))))
                transcript = archive.read(next(n for n in archive.namelist() if n.endswith(".txt"))).decode()
            self.assertEqual(record["session_id"], session_id)
            self.assertEqual(record["participant_id"], "000123")
            self.assertEqual(workbook["实验记录"]["A2"].value, "000123")
            self.assertIn("ID: 000123", transcript)
            self.assertEqual(record["model_profile"], model_profile())
            self.assertEqual(len(record["messages"]), 4)
            self.assertEqual(record["feedback"], feedback)
            self.assertEqual(record["research_log"]["pattern"], "P4")
            self.assertEqual(record["research_log"]["counts"]["S2b"], 1)
            self.assertEqual(record["research_log"]["counts"]["S2c"], 1)
            self.assertEqual(record["percentage_chart"]["total"], 6)
            self.assertEqual(record["percentage_chart"]["categories"]["Asking for feedback or explanations"]["percentage"], 33.3)
            self.assertEqual(workbook["实验记录"]["I2"].value, "S1, S2a, S2b")
            self.assertEqual(workbook["贡献片段编码"]["E2"].value, "greeting")
            self.assertEqual(workbook["贡献片段编码"]["D5"].value, "S2b")
            self.assertEqual(workbook["贡献片段编码"]["D6"].value, "S2c")
            self.assertEqual(workbook["实验记录"]["F2"].value, session_id)
            self.assertIn("Research log", transcript)

            self.assertFalse(any(button.label.startswith("Regenerate") for button in app.button))
            self.assertFalse(any(button.label == "Start a new conversation" for button in app.button))
            self.assertFalse(any(expander.label == "Local development tools" for expander in app.expander))
            app.run()
            self.assertEqual(coding_call.call_count, 1)
            self.assertEqual(feedback_call.call_count, 1)
            self.assertEqual(app.session_state["research_session_id"], session_id)

    def test_shared_access_code_and_independent_sessions(self):
        settings = {**self.settings, "TEACHCL_PILOT_ACCESS_CODE": "test-internal-code"}
        with patch.dict(os.environ, settings):
            sessions = []
            for _ in range(2):
                app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
                self.assertFalse(app.chat_input)
                app.text_input[0].set_value("wrong")
                app.button[0].click().run()
                self.assertTrue(app.error)
                app.text_input[0].set_value("test-internal-code")
                app.button[0].click().run()
                self.assertFalse(app.chat_input)
                app.text_input[0].set_value("000123")
                app.button[0].click().run()
                self.assertFalse(app.exception, str(app.exception))
                self.assertTrue(app.chat_input)
                self.assertEqual(app.session_state["participant_id"], "000123")
                sessions.append(app.session_state["research_session_id"])
            self.assertNotEqual(*sessions)

    def test_p0_shows_only_fixed_feedback(self):
        coding = {"turns": [model_turn(1, ("I teach maths.", "S1"))]}
        with patch.dict(os.environ, self.settings), \
                patch("llm_client.stream_openai", return_value=iter(["Test reply"])), \
                patch("interaction_tracker.call_openai", return_value=json.dumps(coding)), \
                patch("feedback_generator.call_openai") as feedback_call:
            app = self.start_conversation()
            app.chat_input[0].set_value("I teach maths.").run()
            next(button for button in app.button if button.label == "Finish and view feedback").click().run()
            self.assertFalse(app.exception, str(app.exception))
            self.assertTrue(app.session_state["collaboration_completed"])
            self.assertIsNone(app.session_state["chart_bytes"])
            self.assertEqual(app.session_state["completed_session_record"]["research_log"]["pattern"], "P0")
            self.assertEqual(app.session_state["completed_session_record"]["feedback"], P0_FEEDBACK)
            self.assertIn(P0_FEEDBACK, [item.value for item in app.markdown])
            self.assertNotIn("Looking back", [item.value for item in app.subheader])
            self.assertNotIn("Thank you for co-designing with Aiden.", [item.value for item in app.markdown])
            feedback_call.assert_not_called()

    def test_baseline_change_preserves_existing_conversation(self):
        with patch.dict(os.environ, self.settings), \
                patch("llm_client.stream_openai", return_value=iter(["Test reply"])):
            app = self.start_conversation()
            app.chat_input[0].set_value("My class has 24 students.").run()
            session_id = app.session_state["research_session_id"]
            original_profile = app.session_state["model_profile"]
            changed_profile = {**original_profile, "base_prompt_sha256": "changed"}
            with patch("llm_client.model_profile", return_value=changed_profile):
                app.run()
                self.assertFalse(app.exception, str(app.exception))
                self.assertTrue(app.chat_input[0].disabled)
                self.assertEqual(app.session_state["research_session_id"], session_id)
                self.assertEqual(len(app.session_state["conversation_history"]), 2)
                self.assertEqual(app.session_state["model_profile"], original_profile)


if __name__ == "__main__":
    unittest.main()
