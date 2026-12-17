import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from arq import cron

from app.core.config import get_settings
from app.core.db import create_db_pool
from app.core.redis_client import create_redis_client, parse_arq_redis_settings
from app.services.meta_client import MetaCloudClient
from app.services.webhook_processor import process_webhook_batch

logger = logging.getLogger(__name__)

WEBHOOK_QUEUE_KEY = "meta:webhooks:queue"
WEBHOOK_BATCH_SIZE = 500


async def drain_webhook_queue(ctx: dict[str, Any]) -> dict[str, int]:
    """Drena a fila Redis de webhooks da Meta em lotes de até 500 eventos."""
    import json

    redis = ctx.get("redis_raw")
    pool = ctx.get("db_pool")
    meta_client = ctx.get("meta_client")
    if redis is None or pool is None:
        return {"drained": 0}

    total_drained = 0
    total_statuses = 0
    total_opt_outs = 0

    while True:
        pipe = redis.pipeline()
        pipe.lrange(WEBHOOK_QUEUE_KEY, 0, WEBHOOK_BATCH_SIZE - 1)
        pipe.ltrim(WEBHOOK_QUEUE_KEY, WEBHOOK_BATCH_SIZE, -1)
        raw_items, _ = await pipe.execute()

        if not raw_items:
            break

        payloads: list[dict[str, Any]] = []
        for item in raw_items:
            try:
                decoded = item.decode("utf-8") if isinstance(item, bytes) else str(item)
                payloads.append(json.loads(decoded))
            except Exception as exc:
                logger.warning("Payload inválido na fila de webhooks: %s", exc)

        if payloads:
            stats = await process_webhook_batch(pool, meta_client, payloads)
            total_drained += len(payloads)
            total_statuses += stats["statuses_updated"]
            total_opt_outs += stats["opt_outs_processed"]

        if len(raw_items) < WEBHOOK_BATCH_SIZE:
            break

    return {
        "drained": total_drained,
        "statuses_updated": total_statuses,
        "opt_outs_processed": total_opt_outs,
    }


async def process_running_campaigns(ctx: dict[str, Any]) -> dict[str, int]:
    """
    Job periódico que promove campanhas agendadas e dispara lotes respeitando:
    - interval_minutes
    - daily_limit da campanha
    - current_tier_limit em whatsapp_settings
    - apenas contatos com status = 'active'
    """
    pool = ctx.get("db_pool")
    meta_client: MetaCloudClient | None = ctx.get("meta_client")
    if pool is None or meta_client is None:
        return {"dispatched": 0}

    now = datetime.now(timezone.utc)
    total_dispatched = 0

    async with pool.acquire() as conn:
        # 1. Promove campanhas agendadas cujo horário já chegou
        await conn.execute(
            """
            UPDATE campaigns
            SET status = 'running', updated_at = NOW()
            WHERE status = 'scheduled'
              AND scheduled_at IS NOT NULL
              AND scheduled_at <= $1
            """,
            now,
        )

        # 2. Lê limite global de tier
        tier_limit = int(
            await conn.fetchval(
                "SELECT current_tier_limit FROM whatsapp_settings WHERE id = 1"
            )
            or 250
        )

        # Mensagens já enviadas hoje globalmente (todas campanhas)
        global_sent_today = int(
            await conn.fetchval(
                """
                SELECT COUNT(*) FROM campaign_messages
                WHERE sent_at >= date_trunc('day', NOW())
                  AND status IN ('sent', 'delivered', 'read', 'replied')
                """
            )
            or 0
        )

        remaining_global = max(0, tier_limit - global_sent_today)
        if remaining_global <= 0:
            return {"dispatched": 0, "tier_exhausted": 1}

        running_campaigns = await conn.fetch(
            """
            SELECT c.id, c.batch_size, c.interval_minutes, c.daily_limit, c.last_batch_at,
                   t.name AS template_name, t.language AS template_language
            FROM campaigns c
            JOIN templates t ON t.id = c.template_id
            WHERE c.status = 'running'
            ORDER BY c.created_at ASC
            """
        )

        for camp in running_campaigns:
            if remaining_global <= 0:
                break

            # Respeita intervalo entre lotes
            if camp["last_batch_at"] is not None:
                elapsed_min = (now - camp["last_batch_at"]).total_seconds() / 60.0
                if elapsed_min < camp["interval_minutes"]:
                    continue

            camp_sent_today = int(
                await conn.fetchval(
                    """
                    SELECT COUNT(*) FROM campaign_messages
                    WHERE campaign_id = $1
                      AND sent_at >= date_trunc('day', NOW())
                      AND status IN ('sent', 'delivered', 'read', 'replied')
                    """,
                    camp["id"],
                )
                or 0
            )
            remaining_camp = max(0, camp["daily_limit"] - camp_sent_today)
            batch_limit = min(camp["batch_size"], remaining_camp, remaining_global)

            if batch_limit <= 0:
                continue

            # Cancela eventuais queued de contatos que não estão mais ativos (ex.: opted_out)
            await conn.execute(
                """
                UPDATE campaign_messages cm
                SET status = 'failed',
                    error_code = 'CONTACT_NOT_ACTIVE',
                    error_message = 'Contato não está ativo no momento do disparo',
                    updated_at = NOW()
                FROM contacts ct
                WHERE cm.contact_id = ct.id
                  AND cm.campaign_id = $1
                  AND cm.status = 'queued'
                  AND ct.status <> 'active'
                """,
                camp["id"],
            )

            # Seleciona próximo lote elegível
            rows = await conn.fetch(
                """
                SELECT cm.id AS cm_id, ct.id AS contact_id, ct.phone_e164
                FROM campaign_messages cm
                JOIN contacts ct ON ct.id = cm.contact_id
                WHERE cm.campaign_id = $1
                  AND cm.status = 'queued'
                  AND ct.status = 'active'
                ORDER BY cm.id
                LIMIT $2
                FOR UPDATE OF cm SKIP LOCKED
                """,
                camp["id"],
                batch_limit,
            )

            if not rows:
                queued_left = int(
                    await conn.fetchval(
                        "SELECT COUNT(*) FROM campaign_messages WHERE campaign_id = $1 AND status = 'queued'",
                        camp["id"],
                    )
                    or 0
                )
                if queued_left == 0:
                    await conn.execute(
                        "UPDATE campaigns SET status = 'completed', updated_at = NOW() WHERE id = $1",
                        camp["id"],
                    )
                continue

            await conn.execute(
                "UPDATE campaigns SET last_batch_at = NOW(), updated_at = NOW() WHERE id = $1",
                camp["id"],
            )

            sem = asyncio.Semaphore(10)

            async def _send_one(row):
                async with sem:
                    res = await meta_client.send_template_message(
                        phone_e164=row["phone_e164"],
                        template_name=camp["template_name"],
                        language=camp["template_language"],
                    )
                    return row, res

            results = await asyncio.gather(*[_send_one(r) for r in rows])

            sent_ids = []
            sent_wamids = []
            failed_ids = []
            failed_codes = []
            failed_msgs = []
            invalid_contact_ids = []

            for row, res in results:
                if res.success:
                    sent_ids.append(row["cm_id"])
                    sent_wamids.append(res.meta_message_id)
                else:
                    failed_ids.append(row["cm_id"])
                    failed_codes.append(res.error_code or "SEND_ERROR")
                    failed_msgs.append(res.error_message or "Falha no envio")
                    if res.error_code == "131026":
                        invalid_contact_ids.append(row["contact_id"])

            if sent_ids:
                await conn.execute(
                    """
                    UPDATE campaign_messages cm
                    SET status = 'sent',
                        meta_message_id = u.wamid,
                        sent_at = NOW(),
                        updated_at = NOW()
                    FROM UNNEST($1::uuid[], $2::text[]) AS u(cm_id, wamid)
                    WHERE cm.id = u.cm_id
                    """,
                    sent_ids,
                    sent_wamids,
                )
                total_dispatched += len(sent_ids)
                remaining_global -= len(sent_ids)

            if failed_ids:
                await conn.execute(
                    """
                    UPDATE campaign_messages cm
                    SET status = 'failed',
                        error_code = u.code,
                        error_message = u.msg,
                        updated_at = NOW()
                    FROM UNNEST($1::uuid[], $2::text[], $3::text[]) AS u(cm_id, code, msg)
                    WHERE cm.id = u.cm_id
                    """,
                    failed_ids,
                    failed_codes,
                    failed_msgs,
                )

            if invalid_contact_ids:
                await conn.execute(
                    """
                    UPDATE contacts
                    SET status = 'invalid_number', updated_at = NOW()
                    WHERE id = ANY($1::uuid[])
                    """,
                    invalid_contact_ids,
                )

            # Verifica se concluiu após este lote
            queued_left = int(
                await conn.fetchval(
                    "SELECT COUNT(*) FROM campaign_messages WHERE campaign_id = $1 AND status = 'queued'",
                    camp["id"],
                )
                or 0
            )
            if queued_left == 0:
                await conn.execute(
                    "UPDATE campaigns SET status = 'completed', updated_at = NOW() WHERE id = $1",
                    camp["id"],
                )

    return {"dispatched": total_dispatched}


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    ctx["settings"] = settings
    ctx["db_pool"] = await create_db_pool(settings.database_url)
    ctx["redis_raw"] = await create_redis_client(settings.redis_url)
    ctx["meta_client"] = MetaCloudClient(settings)


async def shutdown(ctx: dict[str, Any]) -> None:
    if ctx.get("meta_client"):
        await ctx["meta_client"].close()
    if ctx.get("redis_raw"):
        await ctx["redis_raw"].aclose()
    if ctx.get("db_pool"):
        await ctx["db_pool"].close()


def _cron_seconds(step: int) -> set[int]:
    return set(range(0, 60, step))


class WorkerSettings:
    functions = [drain_webhook_queue, process_running_campaigns]
    cron_jobs = [
        # Drena webhooks continuamente a cada 5 segundos como rede de segurança
        cron(drain_webhook_queue, second=_cron_seconds(5), unique=True),
        # Processa campanhas em execução a cada 30 segundos
        cron(process_running_campaigns, second=_cron_seconds(30), unique=True),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = parse_arq_redis_settings(get_settings().redis_url)
    max_jobs = 20
    job_timeout = 300
