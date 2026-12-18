"""Browser assertions alone cannot vouch for the server's shutdown."""

import asyncio
import logging
from pathlib import Path

import pytest


@pytest.fixture
def check_background_errors(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from check_workspace import check_background_errors

    return check_background_errors


async def test_browser_check_fails_on_a_late_loop_error_and_preserves_diagnostics(check_background_errors):
    loop = asyncio.get_running_loop()
    prior = loop.get_exception_handler()
    observed = []

    def report(_loop, context):
        observed.append(context["exception"])

    loop.set_exception_handler(report)
    error = ConnectionResetError(10054, "Synthetic closing socket")
    try:
        with pytest.raises(RuntimeError, match="1 event loop error"):
            with check_background_errors():
                loop.call_soon(loop.call_exception_handler, {"exception": error, "message": "shutdown"})
                await asyncio.sleep(0)
        assert observed == [error]
        assert loop.get_exception_handler() is report
    finally:
        loop.set_exception_handler(prior)


async def test_browser_check_detects_server_shutdown_timeout_without_masking_primary_failure(check_background_errors):
    logger = logging.getLogger("uvicorn.error")
    previous = logger.handlers.copy()
    with pytest.raises(RuntimeError, match="1 server error"):
        with check_background_errors():
            logger.error("Synthetic graceful shutdown timeout")
    with pytest.raises(AssertionError, match="browser failed"):
        with check_background_errors():
            logger.error("Secondary failure")
            raise AssertionError("browser failed")
    assert logger.handlers == previous
    with check_background_errors():
        logger.warning("Synthetic informational warning")
