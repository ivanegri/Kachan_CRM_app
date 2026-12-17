import hashlib
import hmac
import logging
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

import asyncpg

from app.services.meta_client import MetaCloudClient

logger = logging.getLogger(__name__)

OPT_OUT_KEYWORDS: set[str] = {"SAIR", "PARAR", "CANCELAR", "DESCADASTRAR"}

STATUS_RANK: dict[str, int] = {
    "failed": 0,
    "queued": 1,
    "sent": 2,
    "delivered": 3,
    "read": 4,
    "replied": 5,
}


def verify_meta_signature(
    raw_body: bytes, signature_header: str | None, app_secret: str
) -> bool:
    """Valida X-Hub-Signature-256 (sha256=<hex>) com comparação em tempo constante."""
    if not app_secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    provided_sig = signature_header.split("=", 1)[1].strip()
    expected_sig = hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected_sig, provided_sig)


def normalize_keyword(text: str | None) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", ascii_text.strip().upper())
    return cleaned


def _parse_meta_timestamp(ts: Any) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)


def extract_webhook_events(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Extrai eventos de atualização de status e mensagens inbound de um payload da Meta Cloud API.
    """
    status_events: list[dict[str, Any]] = []
    inbound_events: list[dict[str, Any]] = []

    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}

            # 1. Atualizações de status (sent, delivered, read, failed)
            for st in value.get("statuses") or []:
                wamid = st.get("id")
                raw_status = (st.get("status") or "").lower()
                if not wamid or raw_status not in STATUS_RANK:
                    continue
                errors = st.get("errors") or []
                err_code = None
                err_msg = None
                if errors:
                    err_code = str(errors[0].get("code") or "")
                    err_msg = errors[0].get("title") or errors[0].get("message")

                status_events.append(
                    {
                        "meta_message_id": wamid,
                        "status": raw_status,
                        "event_at": _parse_meta_timestamp(st.get("timestamp")),
                        "error_code": err_code,
                        "error_message": err_msg,
                    }
                )

            # 2. Mensagens inbound (respostas de texto, botões, opt-out)
            for msg in value.get("messages") or []:
                from_phone = re.sub(r"\D", "", str(msg.get("from") or ""))
                if not from_phone:
                    continue
                msg_type = (msg.get("type") or "").lower()
                event_at = _parse_meta_timestamp(msg.get("timestamp"))
                text_content = ""
                button_payload = ""

                if msg_type == "text":
                    text_content = ((msg.get("text") or {}).get("body") or "").strip()
                elif msg_type == "button":
                    btn = msg.get("button") or {}
                    text_content = (btn.get("text") or "").strip()
                    button_payload = (btn.get("payload") or "").strip()
                elif msg_type == "interactive":
                    inter = msg.get("interactive") or {}
                    br = inter.get("button_reply") or inter.get("list_reply") or {}
                    text_content = (br.get("title") or "").strip()
                    button_payload = (br.get("id") or "").strip()

                norm_text = normalize_keyword(text_content)
                norm_payload = normalize_keyword(button_payload)
                is_opt_out_button = norm_payload == "OPT_OUT" or norm_payload == "OPTOUT"
                is_opt_out_keyword = norm_text in OPT_OUT_KEYWORDS

                if is_opt_out_button:
                    interaction_type = "opt_out_button"
                elif is_opt_out_keyword:
                    interaction_type = "opt_out_keyword"
                else:
                    interaction_type = "reply"

                inbound_events.append(
                    {
                        "from_phone": from_phone,
                        "text": text_content or button_payload or f"[{msg_type}]",
                        "is_opt_out": is_opt_out_button or is_opt_out_keyword,
                        "interaction_type": interaction_type,
                        "event_at": event_at,
                    }
                )

    return status_events, inbound_events


async def process_webhook_batch(
    pool: asyncpg.Pool,
    meta_client: MetaCloudClient | None,
    payloads: list[dict[str, Any]],
) -> dict[str, int]:
    """
    Processa um lote de payloads de webhook no PostgreSQL de forma idempotente e monotônica.
    """
    aggregated_statuses: dict[str, dict[str, Any]] = {}
    inbound_events: list[dict[str, Any]] = []

    for payload in payloads:
        st_list, in_list = extract_webhook_events(payload)
        inbound_events.extend(in_list)
        for ev in st_list:
            wamid = ev["meta_message_id"]
            existing = aggregated_statuses.get(wamid)
            if existing is None:
                aggregated_statuses[wamid] = {
                    "meta_message_id": wamid,
                    "status": ev["status"],
                    "sent_at": ev["event_at"] if ev["status"] == "sent" else None,
                    "delivered_at": ev["event_at"] if ev["status"] == "delivered" else None,
                    "read_at": ev["event_at"] if ev["status"] == "read" else None,
                    "replied_at": ev["event_at"] if ev["status"] == "replied" else None,
                    "error_code": ev["error_code"],
                    "error_message": ev["error_message"],
                }
            else:
                if STATUS_RANK[ev["status"]] > STATUS_RANK[existing["status"]]:
                    existing["status"] = ev["status"]
                if ev["status"] == "sent" and existing["sent_at"] is None:
                    existing["sent_at"] = ev["event_at"]
                if ev["status"] == "delivered" and existing["delivered_at"] is None:
                    existing["delivered_at"] = ev["event_at"]
                if ev["status"] == "read" and existing["read_at"] is None:
                    existing["read_at"] = ev["event_at"]
                if ev["status"] == "replied" and existing["replied_at"] is None:
                    existing["replied_at"] = ev["event_at"]
                if ev["error_code"]:
                    existing["error_code"] = ev["error_code"]
                    existing["error_message"] = ev["error_message"]

    statuses_updated = 0
    invalid_marked = 0
    opt_outs_processed = 0
    replies_processed = 0
    auto_replies_sent = 0

    async with pool.acquire() as conn:
        # 1. Batch Update monotônico em campaign_messages
        if aggregated_statuses:
            rows = list(aggregated_statuses.values())
            wamids = [r["meta_message_id"] for r in rows]
            statuses = [r["status"] for r in rows]
            sent_ats = [r["sent_at"] for r in rows]
            deliv_ats = [r["delivered_at"] for r in rows]
            read_ats = [r["read_at"] for r in rows]
            rep_ats = [r["replied_at"] for r in rows]
            err_codes = [r["error_code"] for r in rows]
            err_msgs = [r["error_message"] for r in rows]

            update_sql = """
            WITH incoming AS (
              SELECT *
              FROM UNNEST(
                $1::text[],
                $2::text[],
                $3::timestamptz[],
                $4::timestamptz[],
                $5::timestamptz[],
                $6::timestamptz[],
                $7::text[],
                $8::text[]
              ) AS t(meta_message_id, new_status, sent_at, delivered_at, read_at, replied_at, error_code, error_message)
            ),
            updated AS (
              UPDATE campaign_messages cm
              SET
                status = CASE
                  WHEN i.new_status = 'failed' AND public.campaign_message_status_rank(cm.status) <= 1 THEN 'failed'
                  WHEN public.campaign_message_status_rank(i.new_status) > public.campaign_message_status_rank(cm.status) THEN i.new_status
                  ELSE cm.status
                END,
                sent_at = COALESCE(cm.sent_at, i.sent_at),
                delivered_at = COALESCE(cm.delivered_at, i.delivered_at),
                read_at = COALESCE(cm.read_at, i.read_at),
                replied_at = COALESCE(cm.replied_at, i.replied_at),
                error_code = COALESCE(i.error_code, cm.error_code),
                error_message = COALESCE(i.error_message, cm.error_message),
                updated_at = NOW()
              FROM incoming i
              WHERE cm.meta_message_id = i.meta_message_id
              RETURNING cm.id, cm.contact_id, i.error_code
            )
            SELECT COUNT(*) FROM updated;
            """
            statuses_updated = int(
                await conn.fetchval(
                    update_sql,
                    wamids,
                    statuses,
                    sent_ats,
                    deliv_ats,
                    read_ats,
                    rep_ats,
                    err_codes,
                    err_msgs,
                )
                or 0
            )

            # Regra 5: erro 131026 -> marcar contato como invalid_number
            invalid_wamids = [
                r["meta_message_id"]
                for r in rows
                if r["error_code"] == "131026"
            ]
            if invalid_wamids:
                res = await conn.execute(
                    """
                    UPDATE contacts c
                    SET status = 'invalid_number', updated_at = NOW()
                    FROM campaign_messages cm
                    WHERE cm.contact_id = c.id
                      AND cm.meta_message_id = ANY($1::text[])
                      AND c.status = 'active';
                    """,
                    invalid_wamids,
                )
                try:
                    invalid_marked = int(res.split()[-1])
                except Exception:
                    invalid_marked = 0

        # 2. Eventos inbound (Opt-outs e Respostas)
        if inbound_events:
            settings_row = await conn.fetchrow(
                "SELECT auto_reply_enabled, auto_reply_text FROM whatsapp_settings WHERE id = 1"
            )
            auto_reply_enabled = bool(settings_row["auto_reply_enabled"]) if settings_row else False
            auto_reply_text = (settings_row["auto_reply_text"] if settings_row else None) or ""

            for ev in inbound_events:
                contact = await conn.fetchrow(
                    "SELECT id, status FROM contacts WHERE phone_e164 = $1",
                    ev["from_phone"],
                )
                if not contact:
                    continue

                contact_id = contact["id"]
                last_cm = await conn.fetchrow(
                    """
                    SELECT id, campaign_id
                    FROM campaign_messages
                    WHERE contact_id = $1
                    ORDER BY COALESCE(sent_at, updated_at) DESC
                    LIMIT 1
                    """,
                    contact_id,
                )
                campaign_id = last_cm["campaign_id"] if last_cm else None

                await conn.execute(
                    """
                    INSERT INTO contact_interactions (contact_id, campaign_id, direction, interaction_type, content, created_at)
                    VALUES ($1, $2, 'inbound', $3, $4, $5)
                    """,
                    contact_id,
                    campaign_id,
                    ev["interaction_type"],
                    ev["text"],
                    ev["event_at"],
                )

                if ev["is_opt_out"]:
                    # Regra 3: Opt-out imediato + cancelamento de mensagens pendentes na fila
                    await conn.execute(
                        """
                        UPDATE contacts
                        SET status = 'opted_out',
                            opt_out_at = COALESCE(opt_out_at, NOW()),
                            updated_at = NOW()
                        WHERE id = $1
                        """,
                        contact_id,
                    )
                    await conn.execute(
                        """
                        UPDATE campaign_messages
                        SET status = 'failed',
                            error_code = 'OPTED_OUT_SKIPPED',
                            error_message = 'Contato solicitou opt-out antes do envio',
                            updated_at = NOW()
                        WHERE contact_id = $1 AND status = 'queued'
                        """,
                        contact_id,
                    )
                    opt_outs_processed += 1
                else:
                    replies_processed += 1
                    if last_cm:
                        await conn.execute(
                            """
                            UPDATE campaign_messages
                            SET status = CASE
                                  WHEN public.campaign_message_status_rank('replied') > public.campaign_message_status_rank(status)
                                  THEN 'replied'
                                  ELSE status
                                END,
                                replied_at = COALESCE(replied_at, $2),
                                updated_at = NOW()
                            WHERE id = $1
                            """,
                            last_cm["id"],
                            ev["event_at"],
                        )

                    # Auto-reply de triagem (máximo 1 a cada 24h por contato)
                    if (
                        auto_reply_enabled
                        and auto_reply_text
                        and meta_client is not None
                        and contact["status"] == "active"
                    ):
                        recent_auto = await conn.fetchval(
                            """
                            SELECT EXISTS (
                              SELECT 1 FROM contact_interactions
                              WHERE contact_id = $1
                                AND interaction_type = 'auto_reply'
                                AND created_at > NOW() - INTERVAL '24 hours'
                            )
                            """,
                            contact_id,
                        )
                        if not recent_auto:
                            send_res = await meta_client.send_text_message(
                                ev["from_phone"], auto_reply_text
                            )
                            if send_res.success:
                                await conn.execute(
                                    """
                                    INSERT INTO contact_interactions (contact_id, campaign_id, direction, interaction_type, content)
                                    VALUES ($1, $2, 'outbound', 'auto_reply', $3)
                                    """,
                                    contact_id,
                                    campaign_id,
                                    auto_reply_text,
                                )
                                auto_replies_sent += 1

    return {
        "statuses_updated": statuses_updated,
        "invalid_marked": invalid_marked,
        "opt_outs_processed": opt_outs_processed,
        "replies_processed": replies_processed,
        "auto_replies_sent": auto_replies_sent,
    }
