import json
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status

from app.core.auth import CurrentUser, require_admin, require_user
from app.schemas import ContactCreate, ContactUpdate, SegmentFilter, SegmentPreviewRequest
from app.services.campaigns import build_segment_where, estimate_segment
from app.services.sanitizer import (
    build_errors_csv,
    bulk_upsert_contacts,
    normalize_br_mobile,
    preview_file,
    read_tabular_file,
    sanitize_dataframe,
    store_error_report,
)

router = APIRouter(prefix="/contacts", tags=["Contatos"])


def _get_pool(request: Request) -> asyncpg.Pool:
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Banco de dados indisponível.",
        )
    return pool


@router.get("/filter-options")
async def get_filter_options(
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        raw = await conn.fetchval("SELECT public.get_contact_filter_options()")
    if isinstance(raw, str):
        return json.loads(raw)
    return raw or {"bairros": [], "regioes": [], "liderancas": [], "tags": []}


@router.get("")
async def list_contacts(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    bairros: list[str] = Query(default=[]),
    regioes: list[str] = Query(default=[]),
    liderancas: list[str] = Query(default=[]),
    tags: list[str] = Query(default=[]),
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    seg = SegmentFilter(
        bairros=bairros,
        regioes=regioes,
        liderancas=liderancas,
        tags=tags,
        status=status_filter,
        search=search,
    )
    where_sql, params = build_segment_where(seg, force_active_only=False)
    offset = (page - 1) * page_size
    limit_idx = len(params) + 1
    offset_idx = len(params) + 2

    count_sql = f"SELECT COUNT(*) FROM contacts {where_sql}"
    data_sql = f"""
        SELECT id::text, phone_e164, full_name, bairro, regiao, lideranca,
               tags, status, opt_in_source, opt_out_at, notes, created_at, updated_at
        FROM contacts
        {where_sql}
        ORDER BY created_at DESC
        LIMIT ${limit_idx} OFFSET ${offset_idx}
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


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_contact(
    payload: ContactCreate,
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    phone_e164, err = normalize_br_mobile(payload.phone)
    if not phone_e164:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Telefone inválido para o padrão brasileiro E.164 ({err}).",
        )

    sql = """
    INSERT INTO contacts (phone_e164, full_name, bairro, regiao, lideranca, tags, status, opt_in_source, notes)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
    RETURNING id::text, phone_e164, full_name, bairro, regiao, lideranca,
              tags, status, opt_in_source, opt_out_at, notes, created_at, updated_at
    """
    async with pool.acquire() as conn:
        try:
            row = await conn.fetchrow(
                sql,
                phone_e164,
                payload.full_name,
                payload.bairro,
                payload.regiao,
                payload.lideranca,
                payload.tags,
                payload.status,
                payload.opt_in_source,
                payload.notes,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Já existe um contato cadastrado com este telefone.",
            ) from exc

    return dict(row)


@router.patch("/{contact_id}")
async def update_contact(
    contact_id: UUID,
    payload: ContactUpdate,
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    updates: list[str] = []
    params: list[Any] = []

    if payload.phone is not None:
        phone_e164, err = normalize_br_mobile(payload.phone)
        if not phone_e164:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Telefone inválido ({err}).",
            )
        params.append(phone_e164)
        updates.append(f"phone_e164 = ${len(params)}")

    for field in ("full_name", "bairro", "regiao", "lideranca", "tags", "status", "opt_in_source", "notes"):
        val = getattr(payload, field)
        if val is not None:
            params.append(val)
            updates.append(f"{field} = ${len(params)}")
            if field == "status" and val == "opted_out":
                updates.append("opt_out_at = COALESCE(opt_out_at, NOW())")

    if not updates:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar.")

    params.append(str(contact_id))
    sql = f"""
    UPDATE contacts
    SET {", ".join(updates)}, updated_at = NOW()
    WHERE id = ${len(params)}::uuid
    RETURNING id::text, phone_e164, full_name, bairro, regiao, lideranca,
              tags, status, opt_in_source, opt_out_at, notes, created_at, updated_at
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(sql, *params)
    if not row:
        raise HTTPException(status_code=404, detail="Contato não encontrado.")
    return dict(row)


@router.delete("/{contact_id}")
async def delete_contact(
    contact_id: UUID,
    request: Request,
    _: CurrentUser = Depends(require_admin),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        res = await conn.execute("DELETE FROM contacts WHERE id = $1::uuid", str(contact_id))
    if res.endswith("0"):
        raise HTTPException(status_code=404, detail="Contato não encontrado.")
    return {"deleted": True, "id": str(contact_id)}


@router.get("/{contact_id}/interactions")
async def get_contact_interactions(
    contact_id: UUID,
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT ci.id::text, ci.contact_id::text, ci.campaign_id::text,
                   c.name AS campaign_name,
                   ci.direction, ci.interaction_type, ci.content, ci.created_at
            FROM contact_interactions ci
            LEFT JOIN campaigns c ON c.id = ci.campaign_id
            WHERE ci.contact_id = $1::uuid
            ORDER BY ci.created_at DESC
            LIMIT 100
            """,
            str(contact_id),
        )
    return {"items": [dict(r) for r in rows]}


@router.post("/segment-preview")
async def segment_preview(
    payload: SegmentPreviewRequest,
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    return await estimate_segment(pool, payload.segment_filter, payload.category_meta)


@router.post("/import/preview")
async def import_preview(
    file: UploadFile = File(...),
    _: CurrentUser = Depends(require_user),
):
    content = await file.read()
    try:
        return preview_file(content, file.filename or "planilha.csv")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Erro ao ler arquivo: {exc}") from exc


@router.post("/import")
async def import_contacts(
    request: Request,
    file: UploadFile = File(...),
    mapping_json: str = Form(...),
    opt_in_source: str | None = Form(default=None),
    default_tags: str | None = Form(default=None),
    _: CurrentUser = Depends(require_user),
):
    pool = _get_pool(request)
    redis_client = getattr(request.app.state, "redis_client", None)

    try:
        mapping = json.loads(mapping_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="mapping_json inválido.") from exc

    tags_list = [t.strip() for t in (default_tags or "").split(",") if t.strip()]
    content = await file.read()

    try:
        df = read_tabular_file(content, file.filename or "planilha.csv")
        sanitized = sanitize_dataframe(
            df=df,
            mapping=mapping,
            default_opt_in_source=opt_in_source,
            default_tags=tags_list,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    upsert_stats = await bulk_upsert_contacts(pool, sanitized.valid_records, batch_size=1000)

    error_report_id: str | None = None
    if sanitized.errors:
        csv_bytes = build_errors_csv(sanitized.errors)
        error_report_id = await store_error_report(redis_client, csv_bytes)

    return {
        "total_rows": sanitized.total_rows,
        "valid_unique_rows": len(sanitized.valid_records),
        "inserted": upsert_stats["inserted"],
        "updated": upsert_stats["updated"],
        "opted_out_preserved": upsert_stats["opted_out_preserved"],
        "duplicates_in_file": sanitized.duplicates_in_file,
        "invalid_count": sanitized.invalid_count,
        "error_report_id": error_report_id,
        "sample_errors": sanitized.errors[:20],
    }


@router.get("/import/errors/{report_id}")
async def download_import_errors(
    report_id: str,
    request: Request,
    _: CurrentUser = Depends(require_user),
):
    redis_client = getattr(request.app.state, "redis_client", None)
    if redis_client is None:
        raise HTTPException(status_code=503, detail="Redis indisponível.")
    csv_bytes = await redis_client.get(f"import:errors:{report_id}")
    if not csv_bytes:
        raise HTTPException(status_code=404, detail="Relatório expirado ou não encontrado.")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="erros_importacao_{report_id[:8]}.csv"'
        },
    )
