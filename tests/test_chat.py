import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from football_rules import main
from football_rules.app.chat import chat_loop
from football_rules.app.service import detect_language, resolve_language


def report(question, language, model):
    return {
        "question": question,
        "language": language,
        "requested_model": model,
        "answer": f"answer to {question}",
        "status": "answered",
        "citations": ["ifab-en:10"],
        "citations_valid": True,
        "documents": [
            {
                "chunk_id": "a",
                "document_id": "ifab-en",
                "pdf_page": 10,
                "printed_page": 8,
                "text": "rule text",
            }
        ],
    }


class FakeSession:
    def __init__(self):
        self.rerank = False
        self.calls = []
        self.set_rerank = Mock(
            side_effect=lambda enabled: setattr(self, "rerank", enabled)
        )

    def ask(self, question, language, model):
        self.calls.append((question, language, model))
        resolved = resolve_language(language, question)
        return report(question, resolved, model)


def run_chat(lines, session=None, **kwargs):
    session = session or FakeSession()
    output = io.StringIO()
    inputs = iter(lines)

    def read(_prompt):
        value = next(inputs)
        if isinstance(value, BaseException):
            raise value
        return value

    chat_loop(session, input_fn=read, output=output, **kwargs)
    return session, output.getvalue()


class LanguageDetectionTests(unittest.TestCase):
    def test_alphabet_decides_language(self):
        self.assertEqual(detect_language("Мяч вышел за линию?"), "ru")
        self.assertEqual(detect_language("Is the ball out?"), "en")
        self.assertEqual(detect_language("VAR проверил офсайд?"), "ru")
        self.assertEqual(detect_language("12?"), "en")
        self.assertEqual(resolve_language("ru", "Is the ball out?"), "ru")
        with self.assertRaises(ValueError):
            resolve_language("de", "Ball?")


class ChatTests(unittest.TestCase):
    def test_auto_language_passes_auto_and_answer_header_follows_question(self):
        session, rendered = run_chat(["Мяч вышел?", "Is it out?", "/exit"])
        self.assertEqual([call[1] for call in session.calls], ["auto", "auto"])
        self.assertIn("Ответ:\nanswer to Мяч вышел?", rendered)
        self.assertIn("Answer:\nanswer to Is it out?", rendered)
        self.assertIn("ifab-en:10 (printed p. 8)", rendered)

    def test_model_and_language_switch_by_name_or_number(self):
        session, rendered = run_chat(
            ["/model 2", "/lang en", "/model", "Вопрос?", "/model nope", "/q"]
        )
        self.assertEqual(session.calls, [("Вопрос?", "en", "gemini-3.8-flash")])
        self.assertIn("2) gemini-3.8-flash *", rendered)
        self.assertIn("Unknown model 'nope'", rendered)

    def test_rerank_toggle_is_lazy_and_reported(self):
        session, rendered = run_chat(["/rerank", "/settings", "/rerank off", "/exit"])
        self.assertEqual(
            [call.args for call in session.set_rerank.call_args_list],
            [(True,), (False,)],
        )
        self.assertIn("Loading the reranker...", rendered)
        self.assertIn("rerank=on", rendered)
        self.assertIn("Rerank off", rendered)

    def test_rerank_failure_keeps_chat_alive(self):
        session = FakeSession()
        session.set_rerank.side_effect = ValueError("Download the pinned reranker")
        _, rendered = run_chat(["/rerank on", "Вопрос?", "/exit"], session)
        self.assertIn("Error: Download the pinned reranker", rendered)
        self.assertEqual(len(session.calls), 1)

    def test_ctrl_c_during_answer_cancels_only_that_question(self):
        session = FakeSession()
        session.ask = Mock(side_effect=[KeyboardInterrupt, report("B?", "en", "m")])
        _, rendered = run_chat(["A?", "B?", "/exit"], session)
        self.assertIn("Cancelled.", rendered)
        self.assertIn("answer to B?", rendered)

    def test_ctrl_d_exits_and_russian_aliases_work(self):
        _, rendered = run_chat(["/помощь", "/источники", EOFError()])
        self.assertIn("/rerank [on|off]", rendered)
        self.assertIn("No answer yet", rendered)

    def test_save_with_note_and_unknown_command(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "saved.jsonl"
            _, rendered = run_chat(
                ["/save", "Вопрос?", "/save wrong ruling", "/what", "exit"],
                save_path=path,
            )
            self.assertIn("No answer to save yet", rendered)
            self.assertIn('"note": "wrong ruling"', path.read_text(encoding="utf-8"))
            self.assertIn("Unknown command '/what'", rendered)


class DefaultCommandTests(unittest.TestCase):
    def test_no_command_starts_chat(self):
        with patch("football_rules.cli._run_chat") as run_chat_command:
            main([])
        args = run_chat_command.call_args.args[0]
        self.assertEqual((args.command, args.language), ("chat", "auto"))

    def test_setup_errors_exit_with_message_instead_of_traceback(self):
        error = io.StringIO()
        with (
            patch(
                "football_rules.cli._run_chat",
                side_effect=ValueError("Configure GEMINI_API_KEY"),
            ),
            patch("sys.stderr", error),
            self.assertRaises(SystemExit) as raised,
        ):
            main(["chat"])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Error: Configure GEMINI_API_KEY", error.getvalue())


if __name__ == "__main__":
    unittest.main()
