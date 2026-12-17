import json
import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.auth import CurrentUser, require_admin, require_user
from app.services.meta_client import MetaCloudClient

router = APIRouter(prefix="/templates", tags=["Templates"])


def _get_pool(request: Request) -> asyncpg.Pool:
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Banco de dados indisponível.",
        )
    return pool


@router.get("")
async def list_templates(
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id::text, meta_template_id, name, language, category_meta,
                   status, components, last_synced_at
            FROM templates
            ORDER BY last_synced_at DESC, name ASC
            """
        )
    items = []
    for r in rows:
        d = dict(r)
        if isinstance(d.get("components"), str):
            d["components"] = json.loads(d["components"])
        items.append(d)
    return {"items": items}


@router.post("/sync")
async def sync_templates(
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    meta_client: MetaCloudClient | None = getattr(request.app.state, "meta_client", None)
    if meta_client is None:
        raise HTTPException(status_code=503, detail="MetaCloudClient não inicializado.")

    try:
        raw_templates, is_dry_run_fallback = await meta_client.sync_templates()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    sql = """
    INSERT INTO templates (meta_template_id, name, language, category_meta, status, components, last_synced_at)
    VALUES ($1, $2, $3, $4, $5, $6::jsonb, NOW())
    ON CONFLICT (meta_template_id) DO UPDATE SET
      name = EXCLUDED.name,
      language = EXCLUDED.language,
      category_meta = EXCLUDED.category_meta,
      status = EXCLUDED.status,
      components = EXCLUDED.components,
      last_synced_at = NOW()
    RETURNING id::text, meta_template_id, name, language, category_meta, status, components, last_synced_at
    """

    synced = []
    async with pool.acquire() as conn:
        async with conn.transaction():
            for tpl in raw_templates:
                meta_id = str(tpl.get("id") or f"{tpl.get('name')}_{tpl.get('language')}")
                row = await conn.fetchrow(
                    sql,
                    meta_id,
                    tpl.get("name", "sem_nome"),
                    tpl.get("language", "pt_BR"),
                    (tpl.get("category") or "UTILITY").upper(),
                    (tpl.get("status") or "PENDING").upper(),
                    json.dumps(tpl.get("components") or []),
                )
                d = dict(row)
                if isinstance(d.get("components"), str):
                    d["components"] = json.loads(d["components"])
                synced.append(d)

    return {
        "synced_count": len(synced),
        "dry_run_fallback": is_dry_run_fallback,
        "items": synced,
    }
