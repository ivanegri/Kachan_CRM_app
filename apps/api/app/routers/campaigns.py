import json
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.core.auth import CurrentUser, require_admin, require_user
from app.schemas import CampaignCreate, SegmentFilter
from app.services.campaigns import materialize_campaign_messages

router = APIRouter(prefix="/campaigns", tags=["Campanhas"])


def _get_pool(request: Request) -> asyncpg.Pool:
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Banco de dados indisponível.",
        )
    return pool


@router.get("")
async def list_campaigns(
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    sql = """
    SELECT
      c.id::text, c.name, c.template_id::text,
      t.name AS template_name, t.category_meta, t.language AS template_language,
      c.segment_filter, c.batch_size, c.interval_minutes, c.daily_limit,
      c.status, c.scheduled_at, c.last_batch_at, c.total_targeted,
      c.created_at, c.updated_at,
      COUNT(cm.id) FILTER (WHERE cm.status = 'queued') AS queued_count,
      COUNT(cm.id) FILTER (WHERE cm.status IN ('sent', 'delivered', 'read', 'replied')) AS sent_count,
      COUNT(cm.id) FILTER (WHERE cm.status IN ('delivered', 'read', 'replied')) AS delivered_count,
      COUNT(cm.id) FILTER (WHERE cm.status IN ('read', 'replied')) AS read_count,
      COUNT(cm.id) FILTER (WHERE cm.status = 'replied') AS replied_count,
      COUNT(cm.id) FILTER (WHERE cm.status = 'failed') AS failed_count
    FROM campaigns c
    JOIN templates t ON t.id = c.template_id
    LEFT JOIN campaign_messages cm ON cm.campaign_id = c.id
    GROUP BY c.id, t.name, t.category_meta, t.language
    ORDER BY c.created_at DESC
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql)

    items = []
    for r in rows:
        d = dict(r)
        if isinstance(d.get("segment_filter"), str):
            d["segment_filter"] = json.loads(d["segment_filter"])
        items.append(d)
    return {"items": items}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: CampaignCreate,
    request: Request,
    user: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)

    async with pool.acquire() as conn:
        tpl = await conn.fetchrow(
            "SELECT id, status FROM templates WHERE id = $1::uuid",
            str(payload.template_id),
        )
        if not tpl:
            raise HTTPException(status_code=404, detail="Template não encontrado.")
        if tpl["status"] != "APPROVED":
            raise HTTPException(
                status_code=400,
                detail=f"Apenas templates APPROVED podem ser usados (atual: {tpl['status']}).",
            )

        # RBAC (Regra 6): operator só cria rascunho
        if user.role == "operator":
            initial_status = "draft"
            scheduled_at = None
        else:
            if payload.start_immediately:
                initial_status = "running"
                scheduled_at = None
            elif payload.scheduled_at is not None:
                initial_status = "scheduled"
                scheduled_at = payload.scheduled_at
            else:
                initial_status = "draft"
                scheduled_at = None

        created_by = None
        if user.id:
            exists_profile = await conn.fetchval(
                "SELECT 1 FROM profiles WHERE id = $1::uuid", user.id
            )
            if exists_profile:
                created_by = user.id

        row = await conn.fetchrow(
            """
            INSERT INTO campaigns (
              name, template_id, segment_filter, batch_size, interval_minutes,
              daily_limit, status, scheduled_at, created_by
            )
            VALUES ($1, $2::uuid, $3::jsonb, $4, $5, $6, $7, $8, $9::uuid)
            RETURNING id::text, name, template_id::text, segment_filter,
                      batch_size, interval_minutes, daily_limit, status,
                      scheduled_at, total_targeted, created_at
            """,
            payload.name,
            str(payload.template_id),
            json.dumps(payload.segment_filter.model_dump()),
            payload.batch_size,
            payload.interval_minutes,
            payload.daily_limit,
            initial_status,
            scheduled_at,
            created_by,
        )

    campaign_id = UUID(row["id"])
    total_targeted = await materialize_campaign_messages(
        pool, campaign_id, payload.segment_filter
    )

    result = dict(row)
    result["total_targeted"] = total_targeted
    if isinstance(result.get("segment_filter"), str):
        result["segment_filter"] = json.loads(result["segment_filter"])

    # Se iniciou imediatamente e ARQ pool disponível, dispara processamento já
    if initial_status == "running":
        arq_pool = getattr(request.app.state, "arq_pool", None)
        if arq_pool is not None:
            await arq_pool.enqueue_job("process_running_campaigns")

    return result


@router.get("/{campaign_id}")
async def get_campaign(
    campaign_id: UUID,
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    sql = """
    SELECT
      c.id::text, c.name, c.template_id::text,
      t.name AS template_name, t.category_meta, t.language AS template_language, t.components AS template_components,
      c.segment_filter, c.batch_size, c.interval_minutes, c.daily_limit,
      c.status, c.scheduled_at, c.last_batch_at, c.total_targeted,
      c.created_at, c.updated_at,
      COUNT(cm.id) FILTER (WHERE cm.status = 'queued') AS queued_count,
      COUNT(cm.id) FILTER (WHERE cm.status IN ('sent', 'delivered', 'read', 'replied')) AS sent_count,
      COUNT(cm.id) FILTER (WHERE cm.status IN ('delivered', 'read', 'replied')) AS delivered_count,
      COUNT(cm.id) FILTER (WHERE cm.status IN ('read', 'replied')) AS read_count,
      COUNT(cm.id) FILTER (WHERE cm.status = 'replied') AS replied_count,
      COUNT(cm.id) FILTER (WHERE cm.status = 'failed') AS failed_count
    FROM campaigns c
    JOIN templates t ON t.id = c.template_id
    LEFT JOIN campaign_messages cm ON cm.campaign_id = c.id
    WHERE c.id = $1::uuid
    GROUP BY c.id, t.name, t.category_meta, t.language, t.components
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(sql, str(campaign_id))
    if not row:
        raise HTTPException(status_code=404, detail="Campanha não encontrada.")

    d = dict(row)
    for k in ("segment_filter", "template_components"):
        if isinstance(d.get(k), str):
            d[k] = json.loads(d[k])
    return d


@router.get("/{campaign_id}/messages")
async def list_campaign_messages(
    campaign_id: UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    status_filter: str | None = Query(default=None, alias="status"),
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    offset = (page - 1) * page_size
    params: list = [str(campaign_id)]
    status_clause = ""
    if status_filter:
        params.append(status_filter)
        status_clause = f"AND cm.status = ${len(params)}"

    count_sql = f"SELECT COUNT(*) FROM campaign_messages cm WHERE cm.campaign_id = $1::uuid {status_clause}"
    data_sql = f"""
        SELECT cm.id::text, cm.campaign_id::text, cm.contact_id::text,
               ct.full_name, ct.phone_e164, ct.bairro, ct.status AS contact_status,
               cm.meta_message_id, cm.status, cm.error_code, cm.error_message,
               cm.sent_at, cm.delivered_at, cm.read_at, cm.replied_at, cm.updated_at
        FROM campaign_messages cm
        JOIN contacts ct ON ct.id = cm.contact_id
        WHERE cm.campaign_id = $1::uuid {status_clause}
        ORDER BY cm.updated_at DESC
        LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
    """

    async with pool.acquire() as conn:
        total = int(await conn.fetchval(count_sql, *params) or 0)
        rows = await conn.fetch(data_sql, *params, page_size, offset)

    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.post("/{campaign_id}/start")
async def start_campaign(
    campaign_id: UUID,
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        camp = await conn.fetchrow(
            "SELECT id, segment_filter, status FROM campaigns WHERE id = $1::uuid",
            str(campaign_id),
        )
        if not camp:
            raise HTTPException(status_code=404, detail="Campanha não encontrada.")
        if camp["status"] in ("completed", "cancelled"):
            raise HTTPException(status_code=400, detail="Campanha já encerrada.")

        seg_raw = camp["segment_filter"]
        if isinstance(seg_raw, str):
            seg_raw = json.loads(seg_raw)
        seg = SegmentFilter.model_validate(seg_raw or {})

        await materialize_campaign_messages(pool, campaign_id, seg)
        await conn.execute(
            "UPDATE campaigns SET status = 'running', updated_at = NOW() WHERE id = $1::uuid",
            str(campaign_id),
        )

    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is not None:
        await arq_pool.enqueue_job("process_running_campaigns")

    return {"id": str(campaign_id), "status": "running"}


@router.post("/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: UUID,
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE campaigns SET status = 'paused', updated_at = NOW()
            WHERE id = $1::uuid AND status IN ('running', 'scheduled')
            RETURNING id::text, status
            """,
            str(campaign_id),
        )
    if not row:
        raise HTTPException(status_code=400, detail="Campanha não pode ser pausada no estado atual.")
    return dict(row)


@router.post("/{campaign_id}/cancel")
async def cancel_campaign(
    campaign_id: UUID,
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE campaigns SET status = 'cancelled', updated_at = NOW()
            WHERE id = $1::uuid AND status NOT IN ('completed', 'cancelled')
            RETURNING id::text, status
            """,
            str(campaign_id),
        )
        if not row:
            raise HTTPException(status_code=400, detail="Campanha não pode ser cancelada.")
        await conn.execute(
            """
            UPDATE campaign_messages
            SET status = 'failed', error_code = 'CAMPAIGN_CANCELLED',
                error_message = 'Campanha cancelada pelo administrador', updated_at = NOW()
            WHERE campaign_id = $1::uuid AND status = 'queued'
            """,
            str(campaign_id),
        )
    return dict(row)
