"""Standalone legacy Fetch MCP environment, launched with Python -I -S."""

from pathlib import Path
import runpy
import site

site.addsitedir(str(Path(__file__).resolve().parent / "fetch"))
runpy.run_module("mcp_server_fetch", run_name="__main__")
