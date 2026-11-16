import json
import unittest
from copy import deepcopy
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from football_rules.answer_envelope import build_answer_envelope
from football_rules.whole_answer_judge import (
    MODEL,
    SYSTEM_PROMPT,
    WholeAnswerJudgments,
    evaluate_whole_answer,
)


class WholeAnswerJudgeTests(unittest.TestCase):
    def setUp(self):
        self.example = {
            "decision_correct": {"verdict": "yes", "rationale": "Supported."},
            "required_consequences_complete": {
                "verdict": "unknown",
                "rationale": "Insufficient rules.",
            },
            "claims_grounded": {"verdict": "no", "rationale": "Not supported."},
        }
        self.client = MagicMock()
        self.client.api_key = "super-secret-api-key"
        self.response = self.client.models.generate_content.return_value
        self.response.text = json.dumps(self.example)
        self.response.model_version = "provider-version"
        self.response.usage_metadata.model_dump.return_value = {"total_token_count": 42}
        self.response.model_dump.return_value = {
            "model_version": "provider-version",
            "usage_metadata": {"total_token_count": 42},
            "candidates": [{"content": self.response.text}],
        }
        self.patcher = patch("football_rules.whole_answer_judge.mlflow.start_span")
        self.start = self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def call(self):
        return evaluate_whole_answer(
            self.client,
            "Что случилось?\nAn incident.",
            "  No goal.\r\nЕсли мяч вышел — угловой. 😀 ",
            [
                {"source": "Rule 1", "text": "First"},
                {"source": "Rule 2", "text": "Second"},
            ],
            {"reference": "An imperfect reference", "notes": "orientation only"},
            snapshot_id="snap-123",
        )

    def test_request_result_and_safe_span(self):
        result = self.call()
        span = self.start.return_value.__enter__.return_value
        self.start.assert_called_once_with(name="whole_answer_judge", span_type="LLM")
        self.client.models.generate_content.assert_called_once()
        kwargs = self.client.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], MODEL)
        self.assertEqual(MODEL, "gemini-2.5-flash-lite")
        config = kwargs["config"]
        self.assertEqual(config.temperature, 0)
        self.assertEqual(config.max_output_tokens, 2048)
        self.assertEqual(config.response_mime_type, "application/json")
        self.assertIs(config.response_schema, WholeAnswerJudgments)
        self.assertEqual(config.system_instruction, SYSTEM_PROMPT)
        request = {
            "question": "Что случилось?\nAn incident.",
            "answer_envelope": build_answer_envelope(
                "  No goal.\r\nЕсли мяч вышел — угловой. 😀 ", "snap-123"
            ),
            "contexts": [
                {"source": "Rule 1", "text": "First"},
                {"source": "Rule 2", "text": "Second"},
            ],
            "reference_rubric": {
                "reference": "An imperfect reference",
                "notes": "orientation only",
            },
        }
        self.assertEqual(
            kwargs["contents"], json.dumps(request, ensure_ascii=False, allow_nan=False)
        )
        span.set_inputs.assert_called_once_with({**request, "model": MODEL})
        span.set_outputs.assert_called_once_with(self.example)
        self.assertNotIn("super-secret-api-key", repr(span.method_calls))
        self.assertEqual(
            result,
            {
                "judgments": self.example,
                "model_version": "provider-version",
                "usage": {"total_token_count": 42},
                "raw_response": self.response.model_dump.return_value,
            },
        )
        self.assertEqual(
            result["judgments"]["required_consequences_complete"]["verdict"], "unknown"
        )

    def test_prompt_separates_inputs_and_criteria(self):
        for phrase in (
            "QUESTION only for the facts",
            "CONTEXT only for football",
            "not ground truth",
            "Do not treat its labels as truth",
            "Do not invent",
            "not an answer generator",
            "decision_correct",
            "required_consequences_complete",
            "claims_grounded",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, SYSTEM_PROMPT)

    def test_invalid_rationales_and_verdicts(self):
        for field, values in (
            ("rationale", (None, "", " ", 1, True, [], {})),
            ("verdict", (None, True, "pass", "YES", 1)),
        ):
            for value in values:
                with self.subTest(field=field, value=value):
                    data = deepcopy(self.example)
                    data["claims_grounded"][field] = value
                    self.response.text = json.dumps(data)
                    with self.assertRaises(ValidationError):
                        self.call()

    def test_schema_and_provider_failures(self):
        missing = deepcopy(self.example)
        del missing["claims_grounded"]
        extra = deepcopy(self.example)
        extra["score"] = 1
        nested_extra = deepcopy(self.example)
        nested_extra["decision_correct"]["citation"] = "invented"
        malformed = ["not json", "null", "{}"] + [
            json.dumps(value) for value in (missing, extra, nested_extra)
        ]
        for value in malformed:
            with self.subTest(value=value):
                self.response.text = value
                with self.assertRaises(ValidationError):
                    self.call()
        self.response.text = None
        with self.assertRaisesRegex(ValueError, "no text or usage"):
            self.call()
        self.response.text = json.dumps(self.example)
        self.response.usage_metadata = None
        with self.assertRaisesRegex(ValueError, "no text or usage"):
            self.call()

    def test_envelope_validation_precedes_provider_call(self):
        with patch(
            "football_rules.whole_answer_judge.validate_answer_envelope",
            side_effect=ValueError("invalid"),
        ) as validate:
            with self.assertRaisesRegex(ValueError, "invalid"):
                self.call()
        self.assertEqual(validate.call_args.args[1], "snap-123")
        self.client.models.generate_content.assert_not_called()


if __name__ == "__main__":
    unittest.main()
