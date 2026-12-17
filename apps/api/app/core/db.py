import logging
import asyncpg

logger = logging.getLogger(__name__)


async def create_db_pool(database_url: str) -> asyncpg.Pool | None:
    """Cria pool asyncpg compatível com PgBouncer do Supabase (statement_cache_size=0)."""
    if not database_url:
        return None
    try:
        pool = await asyncpg.create_pool(
            dsn=database_url,
            min_size=2,
            max_size=20,
            statement_cache_size=0,
            command_timeout=30,
        )
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return pool
    except Exception as exc:
        logger.warning("Banco de dados indisponível no startup: %s", exc)
        return None
