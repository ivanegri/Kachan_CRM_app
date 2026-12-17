from typing import Any
from uuid import UUID

import asyncpg

from app.schemas import SegmentFilter

# Estimativa referencial por categoria Meta (BRL aproximado por conversa iniciada)
CATEGORY_ESTIMATED_COST_BRL: dict[str, float] = {
    "MARKETING": 0.35,
    "UTILITY": 0.05,
    "AUTHENTICATION": 0.18,
}


def build_segment_where(
    segment_filter: SegmentFilter,
    force_active_only: bool = False,
) -> tuple[str, list[Any]]:
    """Constrói cláusula WHERE parametrizada segura para PostgreSQL."""
    clauses: list[str] = []
    params: list[Any] = []

    if force_active_only:
        clauses.append("status = 'active'")
    elif segment_filter.status:
        params.append(segment_filter.status)
        clauses.append(f"status = ${len(params)}")

    if segment_filter.bairros:
        params.append(segment_filter.bairros)
        clauses.append(f"bairro = ANY(${len(params)}::text[])")

    if segment_filter.regioes:
        params.append(segment_filter.regioes)
        clauses.append(f"regiao = ANY(${len(params)}::text[])")

    if segment_filter.liderancas:
        params.append(segment_filter.liderancas)
        clauses.append(f"lideranca = ANY(${len(params)}::text[])")

    if segment_filter.tags:
        params.append(segment_filter.tags)
        clauses.append(f"tags && ${len(params)}::text[]")

    if segment_filter.search and segment_filter.search.strip():
        q = f"%{segment_filter.search.strip()}%"
        params.append(q)
        clauses.append(f"(full_name ILIKE ${len(params)} OR phone_e164 ILIKE ${len(params)})")

    where_sql = "WHERE " + " AND ".join(clauses) if clauses else ""
    return where_sql, params


async def estimate_segment(
    pool: asyncpg.Pool,
    segment_filter: SegmentFilter,
    category_meta: str = "UTILITY",
) -> dict[str, Any]:
    where_sql, params = build_segment_where(segment_filter, force_active_only=True)
    sql = f"SELECT COUNT(*) FROM contacts {where_sql}"
    async with pool.acquire() as conn:
        eligible = int(await conn.fetchval(sql, *params) or 0)

    cat = (category_meta or "UTILITY").upper()
    unit_cost = CATEGORY_ESTIMATED_COST_BRL.get(cat, 0.05)
    return {
        "eligible_count": eligible,
        "category_meta": cat,
        "estimated_unit_cost_brl": unit_cost,
        "estimated_total_brl": round(eligible * unit_cost, 2),
    }


async def materialize_campaign_messages(
    pool: asyncpg.Pool,
    campaign_id: UUID,
    segment_filter: SegmentFilter,
) -> int:
    """
    Popula campaign_messages exclusivamente para contatos com status = 'active'.
    Impede duplicados via ON CONFLICT (campaign_id, contact_id) DO NOTHING.
    """
    where_sql, params = build_segment_where(segment_filter, force_active_only=True)
    camp_param_idx = len(params) + 1
    sql = f"""
    WITH inserted AS (
      INSERT INTO campaign_messages (campaign_id, contact_id, status)
      SELECT ${camp_param_idx}::uuid, id, 'queued'
      FROM contacts
      {where_sql}
      ON CONFLICT (campaign_id, contact_id) DO NOTHING
      RETURNING id
    )
    UPDATE campaigns
    SET total_targeted = (
      (SELECT COUNT(*) FROM campaign_messages WHERE campaign_id = ${camp_param_idx}::uuid)
      + (SELECT COUNT(*) FROM inserted)
    ),
    updated_at = NOW()
    WHERE id = ${camp_param_idx}::uuid
    RETURNING total_targeted;
    """
    async with pool.acquire() as conn:
        total = await conn.fetchval(sql, *params, str(campaign_id))
    return int(total or 0)
