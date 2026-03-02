#!/usr/bin/env python3
"""
Paladin CLI — prompt_toolkit REPL interface.
"""

import os
import sys
from prompt_toolkit import PromptSession, print_formatted_text
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import FileHistory

from .agent import OllamaToolAgent, DEFAULT_MODEL, DEFAULT_BASE_URL


HELP_TEXT = """\
<b>Paladin — Commands</b>
  <ansigreen>/tools</ansigreen>       List available tools
  <ansigreen>/reset</ansigreen>       Clear session history
  <ansigreen>/help</ansigreen>        Show this message
  <ansigreen>/quit</ansigreen>        Exit
  <ansigreen>//&lt;text&gt;</ansigreen>     Chat directly with the LLM (bypass agent)
  <ansigreen>\\\\&lt;text&gt;</ansigreen>    Force tool use for this request
"""

BANNER = """\
<b><ansigreen>Paladin</ansigreen></b>  model=<ansicyan>{model}</ansicyan>  tools=<ansicyan>{tools}</ansicyan>
Type <ansigreen>/help</ansigreen> for commands, <ansigreen>/quit</ansigreen> to exit.\
"""


def _print(html: str):
    print_formatted_text(HTML(html))


def run_cli():
    model = os.getenv("PALADIN_MODEL", DEFAULT_MODEL)
    base_url = os.getenv("OLLAMA_HOST", DEFAULT_BASE_URL)

    print_formatted_text(HTML("<ansiyellow>Loading Paladin…</ansiyellow>"))
    try:
        agent = OllamaToolAgent(model_name=model, base_url=base_url)
    except Exception as e:
        print_formatted_text(HTML(f"<ansired>Failed to initialise agent: {e}</ansired>"))
        sys.exit(1)

    _print(BANNER.format(model=model, tools=len(agent.tools)))

    history_file = os.path.expanduser("~/.paladin_history")
    session: PromptSession = PromptSession(
        history=FileHistory(history_file),
        auto_suggest=AutoSuggestFromHistory(),
    )

    while True:
        try:
            turns = len(agent.history) // 2
        ctx = f" <ansiblue>[{turns}]</ansiblue>" if turns else ""
        text = session.prompt(
                HTML(f"<ansigreen><b>paladin</b></ansigreen>{ctx} <b>›</b> ")
            )
        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            _print("\n<ansiyellow>Goodbye.</ansiyellow>")
            break

        text = text.strip()
        if not text:
            continue

        # Built-in commands
        if text in ("/quit", "/exit", "quit", "exit"):
            _print("<ansiyellow>Goodbye.</ansiyellow>")
            break

        if text == "/help":
            _print(HELP_TEXT)
            continue

        if text == "/tools":
            tools = agent.list_tools()
            lines = "\n".join(f"  <ansigreen>•</ansigreen> {t}" for t in tools)
            _print(f"<b>Available tools ({len(tools)}):</b>\n{lines}")
            continue

        if text == "/reset":
            agent.clear_history()
            _print("<ansiyellow>Session history cleared.</ansiyellow>")
            continue

        # Agent call
        try:
            response = agent.chat(text)
        except Exception as e:
            _print(f"<ansired>Error: {e}</ansired>")
            continue

        # Print response — escape HTML special chars for safety
        safe = response.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        _print(f"\n{safe}\n")
