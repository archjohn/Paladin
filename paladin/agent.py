#!/usr/bin/env python3
"""
Paladin Agent — core LangChain agent using Ollama + static tool definitions.
"""

import os
import re
import signal
import logging
from contextlib import contextmanager
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, AIMessage
from langchain.agents import create_agent

from .tools import get_all_tools

load_dotenv()
logger = logging.getLogger(__name__)

DEFAULT_MODEL = os.getenv("PALADIN_MODEL", "qwen3-coder:latest")
DEFAULT_BASE_URL = os.getenv("OLLAMA_HOST", "http://localhost:11434")


class OllamaToolAgent:
    """Minimal tool-calling agent: Ollama LLM + static tools, no memory."""

    def __init__(self, model_name: str = DEFAULT_MODEL, base_url: str = DEFAULT_BASE_URL):
        self.tools = get_all_tools()
        self._project_instructions = self._load_project_instructions()

        self.llm = ChatOllama(
            model=model_name,
            base_url=base_url,
            temperature=0.2,
            num_predict=1024,
        )

        self.agent = self._build_agent()
        self.model_name = model_name
        self.history: list = []      # rolling [HumanMessage, AIMessage, ...] for this session
        self._max_history: int = 20  # 10 turns

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------

    def _load_project_instructions(self) -> str:
        try:
            p = os.path.join(os.getcwd(), "PALADIN_INSTRUCTIONS.md")
            if os.path.exists(p):
                content = open(p, encoding="utf-8").read().strip()
                if content:
                    return f"\nPROJECT INSTRUCTIONS:\n{content}\n"
        except Exception:
            pass
        return ""

    def _build_agent(self):
        system_prompt = (
            "You are Paladin, a helpful AI assistant with access to tools. "
            "Use available tools to complete the user's task. "
            "IMPORTANT: Always call tools using the native tool-calling API. "
            "Never output raw XML tags like <function=...>, <parameter=...>, or <tool_call>."
            + self._project_instructions
        )
        return create_agent(self.llm, self.tools, system_prompt=system_prompt)

    def _get_cwd_context(self) -> str:
        try:
            cwd = os.getcwd()
            visible = [f for f in os.listdir(cwd) if not f.startswith('.')]
            if len(visible) > 20:
                file_list = ", ".join(visible[:20]) + f" (+{len(visible)-20} more)"
            else:
                file_list = ", ".join(visible) or "(empty)"
            return f"CWD: {cwd} | Files: {file_list}"
        except Exception as e:
            return f"CWD error: {e}"

    # ------------------------------------------------------------------
    # XML fallback (qwen3-coder sometimes outputs raw XML instead of tool calls)
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_think(content: str) -> str:
        return re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()

    @staticmethod
    def _parse_xml_tool_calls(content: str) -> List[Dict[str, Any]]:
        """Parse <function=name><parameter=p>v</parameter></function> blocks."""
        fn_pat = re.compile(r'<function=(\w+)>(.*?)</function>', re.DOTALL)
        param_pat = re.compile(r'<parameter=(\w+)>(.*?)</parameter>', re.DOTALL)
        calls = []
        for fn_m in fn_pat.finditer(content):
            params = {m.group(1): m.group(2).strip() for m in param_pat.finditer(fn_m.group(2))}
            calls.append({'tool': fn_m.group(1), 'params': params})
        return calls

    def _execute_xml_tool_calls(self, content: str) -> str:
        calls = self._parse_xml_tool_calls(content)
        if not calls:
            return content
        results = []
        for call in calls:
            tool = next((t for t in self.tools if t.name == call['tool']), None)
            if not tool:
                results.append(f"[XML fallback] Tool '{call['tool']}' not found.")
                continue
            try:
                result = tool.invoke(call['params'])
                results.append(str(result))
            except Exception as e:
                results.append(f"[XML fallback] Error in {call['tool']}: {e}")
        return "\n".join(results)

    # ------------------------------------------------------------------
    # Chat
    # ------------------------------------------------------------------

    @contextmanager
    def _timeout(self, seconds: int):
        def _handler(sig, frame):
            raise TimeoutError(f"Agent timed out after {seconds}s")
        old = signal.signal(signal.SIGALRM, _handler)
        signal.alarm(seconds)
        try:
            yield
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)

    def clear_history(self):
        """Reset in-session conversation history."""
        self.history.clear()

    def _push_history(self, human: str, ai: str):
        """Append a turn and trim to the rolling window."""
        self.history.append(HumanMessage(content=human))
        self.history.append(AIMessage(content=ai))
        if len(self.history) > self._max_history:
            self.history = self.history[-self._max_history:]

    def chat(self, message: str) -> str:
        """Run a message through the agent. Returns the response string."""

        # // prefix → direct LLM, bypass agent (history-aware)
        if message.startswith("//"):
            prompt = message[2:].strip()
            try:
                raw = self.llm.invoke(self.history + [HumanMessage(content=prompt)]).content
                response = self._strip_think(raw)
                self._push_history(prompt, response)
                return response
            except Exception as e:
                return f"LLM error: {e}"

        # \\ prefix → force-tool hint
        if message.startswith("\\\\"):
            message = message[2:].strip() + (
                "\n\nCONSTRAINT: You MUST use a tool to handle this request."
            )

        # Current turn: history carries clean messages; CWD only in the live message
        augmented = HumanMessage(content=f"{message}\n\n[{self._get_cwd_context()}]")

        try:
            with self._timeout(330):
                result = self.agent.invoke(
                    {"messages": self.history + [augmented]},
                    config={"recursion_limit": 20},
                )
                raw = result["messages"][-1].content or ""
                response = self._strip_think(raw) or raw

            if '<function=' in response:
                response = self._execute_xml_tool_calls(response)

            self._push_history(message, response)
            return response or "No response."

        except TimeoutError as e:
            return f"Timeout: {e}"
        except Exception as e:
            logger.exception("Agent error")
            return f"Error: {e}"

    def list_tools(self) -> List[str]:
        return [t.name for t in self.tools]
