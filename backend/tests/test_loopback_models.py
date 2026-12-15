import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.model_gateway import ModelGateway
from app.services.workspace_turn import targets


@pytest.mark.parametrize(
    "value",
    [
        "https://external.example.com/v1",
        "http://127.0.0.1.example.com",
        "http://username:password@localhost:8080/",
        "https://localhost:80000",
        "http://127.0.0.1:0",
        "http://localhost/?token=private",
        "file:///etc/config",
        "http://[::1]/../private",
    ],
)
def test_nonlocal_or_credentialed_urls_are_refused(value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, local_llm_base_url=value)


async def test_loopback_model_sends_no_authorization_and_uses_openai_compatible_path():
    config = Settings(
        _env_file=None,
        llm_api_key="not-for-local",
        openai_api_key="not-for-local",
        deepseek_api_key="not-for-local",
        local_llm_base_url="http://[::1]:9000/v1/",
        local_llm_models=["sample"],
    )
    route = next(t for t in targets(config).values() if t.provider == "loopback")

    async def handler(request):
        assert str(request.url) == "http://[::1]:9000/v1/chat/completions"
        assert "authorization" not in request.headers
        assert b"not-for-local" not in request.content
        return httpx.Response(
            200, text='data: {"choices":[{"delta":{"content":"ack"}}]}\n\ndata: [DONE]\n\n'
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gateway = ModelGateway(route.settings, client=client)
        assert [t async for t in gateway.stream_reply("sample", "hello", [])] == ["ack"]
