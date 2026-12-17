import logging
from urllib.parse import urlparse

import redis.asyncio as aioredis
from arq import create_pool
from arq.connections import RedisSettings

logger = logging.getLogger(__name__)


def parse_arq_redis_settings(redis_url: str) -> RedisSettings:
    parsed = urlparse(redis_url)
    db = 0
    if parsed.path and parsed.path.lstrip("/").isdigit():
        db = int(parsed.path.lstrip("/"))
    return RedisSettings(
        host=parsed.hostname or "localhost",
        port=parsed.port or 6379,
        database=db,
        password=parsed.password,
        username=parsed.username,
    )


async def create_redis_client(redis_url: str) -> aioredis.Redis | None:
    try:
        client = aioredis.from_url(redis_url, decode_responses=False)
        await client.ping()
        return client
    except Exception as exc:
        logger.warning("Redis indisponível no startup: %s", exc)
        return None


async def create_arq_pool(redis_url: str):
    try:
        return await create_pool(parse_arq_redis_settings(redis_url))
    except Exception as exc:
        logger.warning("ARQ pool indisponível no startup: %s", exc)
        return None
