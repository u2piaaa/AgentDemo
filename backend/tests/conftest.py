"""Keep deterministic checks independent of a contributor's service credentials."""

import os

import pytest


def pytest_configure(config):
    if config.getoption("markexpr").strip() == "live":
        return

    from app.core.config import Settings, get_settings

    # Some modules resolve the settings while tests are being collected. A
    # function-scoped fixture would already be too late. Explicit _env_file
    # fixtures (e.g. tests of the public template) remain available.
    patch = pytest.MonkeyPatch()
    config.add_cleanup(patch.undo)
    config.add_cleanup(get_settings.cache_clear)
    patch.setitem(Settings.model_config, "env_file", None)
    patch.delenv("AGENTDEMO_SERVER_CONFIG", raising=False)
    for name in tuple(os.environ):
        if name.lower() in Settings.model_fields:
            patch.delenv(name)
    patch.setenv(
        "DATABASE_URL",
        os.environ.get("TEST_DATABASE_URL") or "postgresql+asyncpg://127.0.0.1:1/agent_test",
    )
    get_settings.cache_clear()
