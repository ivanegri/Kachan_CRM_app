from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.core.config import Settings, get_settings
from app.services.webhook_processor import verify_meta_signature
from app.worker import WEBHOOK_QUEUE_KEY

router = APIRouter(prefix="/webhooks", tags=["Webhooks Meta"])


@router.get("/meta")
async def verify_meta_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
    settings: Settings = Depends(get_settings),
):
    if hub_mode == "subscribe" and hub_verify_token == settings.meta_webhook_verify_token:
        return Response(content=hub_challenge or "", media_type="text/plain")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verify token inválido.")


@router.post("/meta")
async def receive_meta_webhook(
    request: Request,
    settings: Settings = Depends(get_settings),
):
    """
    Regra 4 do SPEC.md:
    Valida X-Hub-Signature-256, coloca o payload bruto na fila Redis e responde 200 OK em <500ms.
    """
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")

    if not verify_meta_signature(raw_body, signature, settings.meta_app_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Assinatura X-Hub-Signature-256 inválida.",
        )

    redis_client = getattr(request.app.state, "redis_client", None)
    if redis_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Redis indisponível para enfileiramento.",
        )

    await redis_client.rpush(WEBHOOK_QUEUE_KEY, raw_body)

    # Dispara drenagem de forma coalescida para não enfileirar milhares de jobs redundantes
    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is not None:
        should_enqueue = await redis_client.set("meta:webhooks:drain_scheduled", b"1", nx=True, ex=2)
        if should_enqueue:
            await arq_pool.enqueue_job("drain_webhook_queue")

    return {"received": True}
