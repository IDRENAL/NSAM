from redis.asyncio import ConnectionPool, Redis

from app.config import settings

pool: ConnectionPool = ConnectionPool.from_url(
    settings.redis_url,
    decode_responses=True,
)

redis_client: Redis = Redis(connection_pool=pool)


async def get_redis() -> Redis:
    return redis_client


async def close_redis() -> None:
    await redis_client.aclose()
    await pool.aclose()
