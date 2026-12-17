from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.core.auth import CurrentUser, require_admin, require_user
from app.core.config import Settings, get_settings
from app.schemas import UserRoleUpdate, WhatsAppSettingsUpdate

router = APIRouter(tags=["Dashboard & Configurações"])


def _get_pool(request: Request) -> asyncpg.Pool:
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Banco de dados indisponível.",
        )
    return pool


@router.get("/dashboard/metrics")
async def get_dashboard_metrics(
    request: Request,
    campaign_id: UUID | None = Query(default=None),
    _: CurrentUser = Depends(require_user),
    settings: Settings = Depends(get_settings),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        contact_health = await conn.fetchrow(
            """
            SELECT
              COUNT(*) AS total,
              COUNT(*) FILTER (WHERE status = 'active') AS active,
              COUNT(*) FILTER (WHERE status = 'opted_out') AS opted_out,
              COUNT(*) FILTER (WHERE status = 'invalid_number') AS invalid_number,
              COUNT(*) FILTER (WHERE status = 'blocked') AS blocked
            FROM contacts
            """
        )

        ws = await conn.fetchrow(
            "SELECT current_tier_limit, quality_rating, auto_reply_enabled FROM whatsapp_settings WHERE id = 1"
        )
        sent_today = int(
            await conn.fetchval(
                """
                SELECT COUNT(*) FROM campaign_messages
                WHERE sent_at >= date_trunc('day', NOW())
                  AND status IN ('sent', 'delivered', 'read', 'replied')
                """
            )
            or 0
        )

        # Funil da campanha selecionada ou agregado geral
        if campaign_id:
            funnel_row = await conn.fetchrow(
                """
                SELECT
                  COUNT(*) AS targeted,
                  COUNT(*) FILTER (WHERE status IN ('sent', 'delivered', 'read', 'replied')) AS sent,
                  COUNT(*) FILTER (WHERE status IN ('delivered', 'read', 'replied')) AS delivered,
                  COUNT(*) FILTER (WHERE status IN ('read', 'replied')) AS read,
                  COUNT(*) FILTER (WHERE status = 'replied') AS replied,
                  COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                  COUNT(*) FILTER (WHERE status = 'queued') AS queued
                FROM campaign_messages
                WHERE campaign_id = $1::uuid
                """,
                str(campaign_id),
            )
        else:
            funnel_row = await conn.fetchrow(
                """
                SELECT
                  COUNT(*) AS targeted,
                  COUNT(*) FILTER (WHERE status IN ('sent', 'delivered', 'read', 'replied')) AS sent,
                  COUNT(*) FILTER (WHERE status IN ('delivered', 'read', 'replied')) AS delivered,
                  COUNT(*) FILTER (WHERE status IN ('read', 'replied')) AS read,
                  COUNT(*) FILTER (WHERE status = 'replied') AS replied,
                  COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                  COUNT(*) FILTER (WHERE status = 'queued') AS queued
                FROM campaign_messages
                """
            )

        by_regiao = await conn.fetch(
            """
            SELECT COALESCE(NULLIF(regiao, ''), 'Não informado') AS name, COUNT(*) AS count
            FROM contacts
            WHERE status = 'active'
            GROUP BY 1
            ORDER BY count DESC
            LIMIT 10
            """
        )

        by_bairro = await conn.fetch(
            """
            SELECT COALESCE(NULLIF(bairro, ''), 'Não informado') AS name, COUNT(*) AS count
            FROM contacts
            WHERE status = 'active'
            GROUP BY 1
            ORDER BY count DESC
            LIMIT 10
            """
        )

        recent_campaigns = await conn.fetch(
            """
            SELECT id::text, name, status, total_targeted, created_at
            FROM campaigns
            ORDER BY created_at DESC
            LIMIT 20
            """
        )

    tier_limit = int(ws["current_tier_limit"]) if ws else 250
    return {
        "dry_run_mode": settings.dry_run_mode,
        "contacts": dict(contact_health),
        "warmup": {
            "current_tier_limit": tier_limit,
            "quality_rating": ws["quality_rating"] if ws else "GREEN",
            "sent_today": sent_today,
            "remaining_today": max(0, tier_limit - sent_today),
            "usage_pct": round(min(100.0, (sent_today / max(1, tier_limit)) * 100.0), 1),
        },
        "funnel": dict(funnel_row),
        "distribution": {
            "by_regiao": [dict(r) for r in by_regiao],
            "by_bairro": [dict(r) for r in by_bairro],
        },
        "campaigns": [dict(r) for r in recent_campaigns],
    }


@router.get("/settings")
async def get_whatsapp_settings(
    request: Request,
    user: CurrentUser = Depends(require_user),
    settings: Settings = Depends(get_settings),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, current_tier_limit, quality_rating, auto_reply_enabled,
                   auto_reply_text, updated_at
            FROM whatsapp_settings WHERE id = 1
            """
        )
    data = dict(row) if row else {
        "id": 1,
        "current_tier_limit": 250,
        "quality_rating": "GREEN",
        "auto_reply_enabled": True,
        "auto_reply_text": "",
    }
    data["dry_run_mode"] = settings.dry_run_mode
    data["meta_configured"] = bool(settings.meta_access_token and settings.meta_phone_number_id)
    data["current_user_role"] = user.role
    return data


@router.patch("/settings")
async def update_whatsapp_settings(
    payload: WhatsAppSettingsUpdate,
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    updates = []
    params = []
    for field in ("current_tier_limit", "quality_rating", "auto_reply_enabled", "auto_reply_text"):
        val = getattr(payload, field)
        if val is not None:
            params.append(val)
            updates.append(f"{field} = ${len(params)}")
    if not updates:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar.")

    sql = f"""
    UPDATE whatsapp_settings
    SET {", ".join(updates)}, updated_at = NOW()
    WHERE id = 1
    RETURNING id, current_tier_limit, quality_rating, auto_reply_enabled, auto_reply_text, updated_at
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(sql, *params)
    return dict(row)


@router.get("/users")
async def list_users(
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id::text, full_name, role, created_at FROM profiles ORDER BY created_at DESC"
        )
    return {"items": [dict(r) for r in rows]}


@router.patch("/users/{user_id}/role")
async def update_user_role(
    user_id: UUID,
    payload: UserRoleUpdate,
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE profiles SET role = $1 WHERE id = $2::uuid RETURNING id::text, full_name, role, created_at",
            payload.role,
            str(user_id),
        )
    if not row:
        raise HTTPException(status_code=404, detail="Perfil não encontrado.")
    return dict(row)
