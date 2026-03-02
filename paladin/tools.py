#!/usr/bin/env python3
"""
Tool implementations for the Paladin agent.
"""

import os
import subprocess
from pathlib import Path
from typing import List
from fnmatch import fnmatch
from langchain_core.tools import StructuredTool


class FileTools:
    """File system operations."""

    @staticmethod
    def create_file(path: str, content: str = "") -> str:
        """Creates or overwrites a file with the given content."""
        try:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding='utf-8')
            return f"File created/overwritten successfully at\n{path}."
        except Exception as e:
            return f"Error creating file: {e}"

    @staticmethod
    def read_file(path: str) -> str:
        """Reads the full content of a file."""
        try:
            p = Path(path)
            if not p.is_file():
                return f"Error: File not found at {path}"
            content = p.read_text(encoding='utf-8')
            header = f"File: {path}  ({len(content)} chars, {len(content.splitlines())} lines)\n\n"
            if len(content) > 50000:
                return header + content[:50000] + f"\n\n... (truncated)"
            return header + content
        except Exception as e:
            return f"Error reading file: {e}"

    @staticmethod
    def list_files(directory: str, pattern: str = "*") -> str:
        """Lists files and directories matching a glob pattern."""
        try:
            p = Path(directory)
            if not p.is_dir():
                return f"Error: Directory not found at {directory}"
            items = [
                item.name + ('/' if item.is_dir() else '')
                for item in sorted(p.iterdir())
                if fnmatch(item.name, pattern)
            ]
            if not items:
                return f"No items matching '{pattern}' in {directory}."
            return f"Contents of {directory} (pattern='{pattern}'):\n" + "\n".join(items)
        except Exception as e:
            return f"Error listing directory: {e}"

    @staticmethod
    def recursive_file_search(directory: str, pattern: str = "*", max_results: int = 50) -> str:
        """Recursively searches for files matching a glob pattern."""
        p = Path(directory)
        if not p.is_dir():
            return f"Error: Directory not found at {directory}"
        try:
            results = [str(f.resolve()) for f in p.rglob(pattern) if f.is_file()]
            if not results:
                return f"No files matching '{pattern}' in '{directory}'."
            out = results[:max_results]
            suffix = f"\n... and {len(results) - max_results} more." if len(results) > max_results else ""
            return f"Found {len(results)} files matching '{pattern}':\n" + "\n".join(out) + suffix
        except Exception as e:
            return f"Error in recursive search: {e}"


class SystemTools:
    """System command execution and math."""

    _BLOCKED = {'rm', 'format', 'shutdown', 'reboot', 'dd', 'mkfs'}

    @staticmethod
    def run_command(command: str) -> str:
        """Executes a shell command and returns stdout/stderr. Blocks dangerous commands."""
        base = command.strip().split()[0] if command.strip() else ""
        if not base:
            return "Error: Empty command."
        if base in SystemTools._BLOCKED:
            return f"Error: '{base}' is blocked for safety."
        try:
            result = subprocess.run(
                command, shell=True, capture_output=True, text=True, timeout=30
            )
            out = ""
            if result.stdout:
                out += result.stdout
            if result.stderr:
                out += f"\nSTDERR:\n{result.stderr}"
            if result.returncode != 0:
                out += f"\nExit code: {result.returncode}"
            if len(out) > 4000:
                out = out[:4000] + f"\n... (truncated)"
            return out if out.strip() else "Command executed (no output)."
        except subprocess.TimeoutExpired:
            return "Error: Command timed out after 30s."
        except Exception as e:
            return f"Error: {e}"

    @staticmethod
    def calculate(expression: str) -> str:
        """Evaluates a safe mathematical expression (no imports or builtins)."""
        safe = {
            'abs': abs, 'round': round, 'min': min, 'max': max,
            'sum': sum, 'pow': pow, 'sqrt': lambda x: x ** 0.5,
            '__builtins__': None,
        }
        try:
            expr = expression.replace(';', '').replace('__', '')
            return f"Result: {eval(expr, {'__builtins__': None}, safe)}"
        except Exception as e:
            return f"Error: {e}"


def get_all_tools() -> List[StructuredTool]:
    """Returns all available tools as LangChain StructuredTool objects."""
    return [
        StructuredTool.from_function(
            func=FileTools.create_file,
            name="create_file",
            description="Create or overwrite a file at 'path' with 'content'.",
        ),
        StructuredTool.from_function(
            func=FileTools.read_file,
            name="read_file",
            description="Read the full text content of a file.",
        ),
        StructuredTool.from_function(
            func=FileTools.list_files,
            name="list_files",
            description="List files/dirs in 'directory', optionally filtered by 'pattern' (e.g. '*.py').",
        ),
        StructuredTool.from_function(
            func=FileTools.recursive_file_search,
            name="recursive_file_search",
            description="Recursively find files matching 'pattern' inside 'directory'.",
        ),
        StructuredTool.from_function(
            func=SystemTools.run_command,
            name="run_command",
            description="Run a shell command and return its output. Dangerous commands (rm, shutdown, dd…) are blocked.",
        ),
        StructuredTool.from_function(
            func=SystemTools.calculate,
            name="calculate",
            description="Evaluate a mathematical expression safely (e.g. '2 ** 10 + sqrt(9)').",
        ),
    ]
