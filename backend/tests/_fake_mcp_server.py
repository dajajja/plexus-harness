# -*- coding: utf-8 -*-
"""测试用的最小 MCP server（stdio）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("probe-server")


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers."""
    return a + b


@mcp.tool()
def echo(text: str) -> str:
    """Echo the input text."""
    return f"echo:{text}"


if __name__ == "__main__":
    mcp.run()
