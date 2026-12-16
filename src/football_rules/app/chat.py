"""Interactive terminal chat over an open AskSession."""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from football_rules.app.formatter import format_answer, format_sources, save_report
from football_rules.app.service import AskSession, generation_options
from football_rules.config import (
    DEFAULT_GENERATION_MODEL,
    DEFAULT_SAVE_PATH,
    LANGUAGE_CHOICES,
    SUPPORTED_MODELS,
)

CHAT_HELP = """Commands:
  /sources, /s        Context excerpts behind the last answer ([cited] = used in the answer)
  /save [note]        Append the last question, answer and sources to the save file
  /model [name|N]     Show or switch the Gemini model (by name or number)
  /lang [auto|ru|en]  Show or switch the question language (auto detects ru/en)
  /rerank [on|off]    Toggle the Qwen3 reranker (loaded on first use)
  /settings           Show the current settings
  /help, /?           Show this help
  /exit, /q           Quit (Ctrl+D also works)

Ctrl+C while an answer is being generated cancels that question only."""

# Russian aliases, so the keyboard layout does not have to be switched.
_ALIASES = {
    "/q": "/exit",
    "/quit": "/exit",
    "/выход": "/exit",
    "/?": "/help",
    "/помощь": "/help",
    "/s": "/sources",
    "/источники": "/sources",
    "/сохранить": "/save",
    "/модель": "/model",
    "/язык": "/lang",
    "/language": "/lang",
}


@dataclass
class _ChatState:
    session: AskSession
    language: str
    model: str
    save_path: Path
    stream: TextIO
    last_report: dict[str, Any] | None = None

    def say(self, text: str = "") -> None:
        print(text, file=self.stream, flush=True)

    def settings(self) -> str:
        rerank = "on" if self.session.rerank else "off"
        return (
            f"model={self.model}  language={self.language}  "
            f"rerank={rerank}  save={self.save_path}"
        )


def _choose(value: str, choices: tuple[str, ...]) -> str | None:
    """Accept a choice by exact name or 1-based number."""
    if value in choices:
        return value
    if value.isdigit() and 1 <= int(value) <= len(choices):
        return choices[int(value) - 1]
    return None


def _switch(
    state: _ChatState, field: str, argument: str, choices: tuple[str, ...]
) -> None:
    current = getattr(state, field)

    if not argument:
        listing = "  ".join(
            f"{number}) {name}{' *' if name == current else ''}"
            for number, name in enumerate(choices, start=1)
        )
        state.say(f"{field.capitalize()}: {listing}")
        return

    selected = _choose(argument, choices)
    if selected is None:
        state.say(f"Unknown {field} '{argument}'. Choices: {', '.join(choices)}")
        return

    setattr(state, field, selected)
    state.say(f"{field.capitalize()} switched to {selected}")


def _toggle_rerank(state: _ChatState, argument: str) -> None:
    value = argument.lower()
    if value not in {"", "on", "off"}:
        state.say("Use /rerank, /rerank on or /rerank off")
        return

    enabled = not state.session.rerank if not value else value == "on"
    if enabled and not state.session.rerank:
        state.say("Loading the reranker...")
    try:
        state.session.set_rerank(enabled)
    except Exception as exc:  # noqa: BLE001 - a missing model must not end the chat
        state.say(f"Error: {exc}")
        return
    state.say(f"Rerank {'on' if enabled else 'off'}")


def _handle_command(line: str, state: _ChatState) -> bool:
    """Run one slash command. Return False to leave the chat."""
    name, _, argument = line.partition(" ")
    name = _ALIASES.get(name.lower(), name.lower())
    argument = argument.strip()

    if name == "/exit":
        return False

    if name == "/help":
        state.say(CHAT_HELP)
    elif name == "/settings":
        state.say(state.settings())
    elif name == "/sources":
        if state.last_report is None:
            state.say("No answer yet. Ask a question first.")
        else:
            state.say(format_sources(state.last_report))
    elif name == "/save":
        if state.last_report is None:
            state.say("No answer to save yet. Ask a question first.")
        else:
            save_report(state.last_report, state.save_path, note=argument or None)
            state.say(f"Saved last answer to {state.save_path}")
    elif name == "/model":
        _switch(state, "model", argument, SUPPORTED_MODELS)
    elif name == "/lang":
        _switch(state, "language", argument, LANGUAGE_CHOICES)
    elif name == "/rerank":
        _toggle_rerank(state, argument)
    else:
        state.say(f"Unknown command '{name}'. Type /help for commands.")

    return True


def _enable_line_editing(history_path: Path | None) -> None:
    """Arrow keys and persistent history where GNU readline exists (not on Windows)."""
    try:
        import atexit
        import readline
    except ImportError:
        return

    if history_path is None:
        return

    history_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        readline.read_history_file(history_path)
    except OSError:
        pass
    readline.set_history_length(1000)
    atexit.register(readline.write_history_file, history_path)


def _ask(state: _ChatState, question: str) -> None:
    interactive = state.stream.isatty()
    if interactive:
        print(
            "Searching the Laws of the Game...", end="\r", file=state.stream, flush=True
        )

    try:
        report = state.session.ask(question, state.language, state.model)
    except KeyboardInterrupt:
        state.say("\nCancelled.")
        return
    except Exception as exc:  # noqa: BLE001 - keep the chat alive on transient errors
        state.say(f"Error: {exc}")
        return
    finally:
        if interactive:
            print(" " * 40, end="\r", file=state.stream, flush=True)

    state.last_report = report
    header = "Ответ:" if report["language"] == "ru" else "Answer:"
    state.say(f"{header}\n{format_answer(report, state.model)}")


def chat_loop(
    session: AskSession,
    *,
    language: str = "auto",
    model: str = DEFAULT_GENERATION_MODEL,
    save_path: Path = DEFAULT_SAVE_PATH,
    history_path: Path | None = None,
    input_fn: Callable[[str], str] | None = None,
    output: TextIO | None = None,
) -> None:
    """Run an interactive question-answering loop against an open AskSession."""
    if language not in LANGUAGE_CHOICES:
        raise ValueError(f"Language must be one of {', '.join(LANGUAGE_CHOICES)}")

    generation_options(model)

    reader = input if input_fn is None else input_fn
    if input_fn is None:
        _enable_line_editing(history_path)

    state = _ChatState(
        session=session,
        language=language,
        model=model,
        save_path=save_path,
        stream=sys.stdout if output is None else output,
    )
    state.say(
        "Football Rules RAG: ask about the IFAB Laws of the Game in Russian or English."
    )
    state.say(f"{state.settings()}\nType /help for commands, /exit to quit.")

    while True:
        try:
            line = reader("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            state.say()
            break

        if not line:
            continue

        if line.lower() in {"exit", "quit", "выход"}:
            break

        if line.startswith("/"):
            if not _handle_command(line, state):
                break
            continue

        _ask(state, line)
