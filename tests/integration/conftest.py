import pytest

from tests.integration.helpers import make_env


@pytest.fixture
async def env(tmp_path, monkeypatch):
    e = await make_env(tmp_path, monkeypatch)
    yield e
    await e.engine.dispose()
