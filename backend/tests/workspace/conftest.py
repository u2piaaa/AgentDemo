import os
from types import SimpleNamespace
from uuid import uuid4

import httpx2 as httpx
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.auth import get_current_user
from app.core.config import get_settings
from app.db.database import get_session
from app.main import create_app
from app.models import User


@pytest.fixture
async def ws(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    ids = [uuid4(), uuid4()]
    async with sessions() as session:
        for uid in ids:
            name = "workspace_" + uid.hex[:24]
            session.add(User(id=uid, username=name, username_normalized=name, password_hash="test"))
        await session.commit()

    async def connection():
        async with sessions() as session:
            yield session

    ctx = SimpleNamespace(uid=ids[0], owner=ids[0], other=ids[1], sessions=sessions)
    settings = get_settings()
    for key in ("agent_access_token", "llm_api_key", "openai_api_key", "deepseek_api_key"):
        monkeypatch.setattr(settings, key, "")
    for name in ("secondary_llm_base_url", "embedding_base_url", "rag_rerank_url"):
        monkeypatch.setattr(settings, name, "")
    app = create_app()
    app.dependency_overrides[get_session] = connection
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=ctx.uid)
    app.state.tool_registry = None
    ctx.app = app
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://fixture/api/workspace/"
        ) as client:
            ctx.client = client
            yield ctx
    finally:
        async with sessions() as session:
            await session.execute(delete(User).where(User.id.in_(ids)))
            await session.commit()
        await engine.dispose()
