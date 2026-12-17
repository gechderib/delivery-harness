import pytest

from harness.config import get_settings
from harness.db.deps import check_postgres, check_redis

pytestmark = pytest.mark.integration


async def test_backing_services_reachable():
    s = get_settings()
    assert await check_postgres(s.database_url)
    assert await check_redis(s.redis_url)
