"""Standalone legacy Fetch MCP environment, launched with Python -I -S."""

import runpy
import site
from pathlib import Path

site.addsitedir(str(Path(__file__).resolve().parent / "fetch"))
runpy.run_module("mcp_server_fetch", run_name="__main__")
