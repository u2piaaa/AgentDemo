"""The packaged host, web build, public API and MCP must identify the same release."""

import json
from pathlib import Path
import tomllib

from defusedxml import ElementTree

from app import __version__
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]


def test_product_versions_match():
    versions = {"http": create_app().version}
    for project in ("backend", "mcp/fetch"):
        metadata = tomllib.loads((ROOT / project / "pyproject.toml").read_text("utf-8"))
        versions[project] = metadata["project"]["version"]
    for filename in ("package.json", "package-lock.json"):
        metadata = json.loads((ROOT / "frontend" / filename).read_text("utf-8"))
        versions[filename] = metadata["version"]
        if "packages" in metadata:
            versions["web lock root"] = metadata["packages"][""]["version"]
    for name in ("AgentDemo", "Setup"):
        project_file = ROOT / "desktop" / name / f"{name}.csproj"
        versions[name] = ElementTree.parse(project_file).findtext("./PropertyGroup/Version")
    assert set(versions.values()) == {__version__}, versions
