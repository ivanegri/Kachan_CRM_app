"""
Teste de carga Sprint 6: dispara N webhooks (padrão 5.000) simultaneamente contra
POST /webhooks/meta com assinatura X-Hub-Signature-256 válida e mede latência e perda.
"""
import argparse
import asyncio
import hashlib
import hmac
import json
import os
import statistics
import time

import asyncpg
import httpx


def sign_payload(body: bytes, secret: str) -> str:
    sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={sig}"


async def prepare_test_messages(pool: asyncpg.Pool, count: int) -> tuple[str, list[str], str]:
    async with pool.acquire() as conn:
        tpl_id = await conn.fetchval("SELECT id FROM templates LIMIT 1")
        if not tpl_id:
            tpl_id = await conn.fetchval(
                """
                INSERT INTO templates (meta_template_id, name, language, category_meta, status, components)
                VALUES ('sim_tpl_1', 'sim_template', 'pt_BR', 'UTILITY', 'APPROVED', '[]'::jsonb)
                RETURNING id
                """
            )

        camp_id = await conn.fetchval(
            """
            INSERT INTO campaigns (name, template_id, status, total_targeted)
            VALUES ('Simulação Carga Webhooks', $1, 'running', $2)
            RETURNING id::text
            """,
            tpl_id,
            count,
        )

        # Garante contatos suficientes
        existing = await conn.fetch(
            "SELECT id, phone_e164 FROM contacts WHERE status = 'active' LIMIT $1",
            count,
        )
        if len(existing) < count:
            missing = count - len(existing)
            phones = [f"551197{1000000 + i:07d}" for i in range(missing)]
            names = [f"Load Contact {i}" for i in range(missing)]
            await conn.execute(
                """
                INSERT INTO contacts (phone_e164, full_name, bairro, regiao, status)
                SELECT p, n, 'Centro', 'Centro', 'active'
                FROM UNNEST($1::text[], $2::text[]) AS u(p, n)
                ON CONFLICT (phone_e164) DO NOTHING
                """,
                phones,
                names,
            )
            existing = await conn.fetch(
                "SELECT id, phone_e164 FROM contacts WHERE status = 'active' LIMIT $1",
                count,
            )

        contact_ids = [r["id"] for r in existing[:count]]
        wamids = [f"wamid.LOAD.{camp_id[:8]}.{i}" for i in range(len(contact_ids))]
        await conn.execute(
            """
            INSERT INTO campaign_messages (campaign_id, contact_id, meta_message_id, status, sent_at)
            SELECT $1::uuid, u.cid, u.wamid, 'sent', NOW()
            FROM UNNEST($2::uuid[], $3::text[]) AS u(cid, wamid)
            ON CONFLICT (campaign_id, contact_id) DO NOTHING
            """,
            camp_id,
            contact_ids,
            wamids,
        )
        opt_out_phone = existing[0]["phone_e164"]
        return camp_id, wamids, opt_out_phone


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--api-url", type=str, default=os.getenv("API_URL", "http://localhost:8000"))
    parser.add_argument("--secret", type=str, default=os.getenv("META_APP_SECRET", "dev-webhook-secret"))
    parser.add_argument("--db-url", type=str, default=os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:54322/postgres"))
    args = parser.parse_args()

    pool = await asyncpg.create_pool(dsn=args.db_url, statement_cache_size=0)
    camp_id, wamids, opt_out_phone = await prepare_test_messages(pool, args.count)
    print(f"Campanha {camp_id} preparada com {len(wamids)} mensagens.")

    sem = asyncio.Semaphore(args.concurrency)
    latencies_ms: list[float] = []
    ok_count = 0
    fail_count = 0

    async with httpx.AsyncClient(base_url=args.api_url, timeout=15.0) as client:
        async def send_one(idx: int, wamid: str):
            nonlocal ok_count, fail_count
            # Metade delivered, outra metade read (e último envia opt-out)
            if idx == len(wamids) - 1:
                payload = {
                    "object": "whatsapp_business_account",
                    "entry": [{
                        "changes": [{
                            "value": {
                                "messages": [{
                                    "from": opt_out_phone,
                                    "type": "text",
                                    "timestamp": str(int(time.time())),
                                    "text": {"body": "SAIR"},
                                }]
                            }
                        }]
                    }],
                }
            else:
                st_name = "read" if idx % 2 == 0 else "delivered"
                payload = {
                    "object": "whatsapp_business_account",
                    "entry": [{
                        "changes": [{
                            "value": {
                                "statuses": [{
                                    "id": wamid,
                                    "status": st_name,
                                    "timestamp": str(int(time.time())),
                                }]
                            }
                        }]
                    }],
                }

            raw = json.dumps(payload).encode("utf-8")
            sig = sign_payload(raw, args.secret)
            async with sem:
                t0 = time.perf_counter()
                resp = await client.post(
                    "/webhooks/meta",
                    content=raw,
                    headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
                )
                elapsed = (time.perf_counter() - t0) * 1000
                latencies_ms.append(elapsed)
                if resp.status_code == 200:
                    ok_count += 1
                else:
                    fail_count += 1

        t_start = time.perf_counter()
        await asyncio.gather(*[send_one(i, w) for i, w in enumerate(wamids)])
        total_sec = time.perf_counter() - t_start

    p95 = statistics.quantiles(latencies_ms, n=20)[18] if len(latencies_ms) >= 20 else max(latencies_ms)
    print(
        f"Enviados {len(wamids)} webhooks em {total_sec:.2f}s | 200 OK={ok_count}, Falhas={fail_count} | "
        f"Latência média={statistics.mean(latencies_ms):.1f}ms, p95={p95:.1f}ms"
    )

    # Aguarda worker drenar a fila até estabilizar
    expected_updated = len(wamids) - 1
    deadline = time.time() + 60
    processed = 0
    async with pool.acquire() as conn:
        while time.time() < deadline:
            processed = int(
                await conn.fetchval(
                    """
                    SELECT COUNT(*) FROM campaign_messages
                    WHERE campaign_id = $1::uuid AND status IN ('delivered', 'read', 'replied')
                    """,
                    camp_id,
                )
                or 0
            )
            if processed >= expected_updated:
                break
            await asyncio.sleep(1.0)

        opt_out_status = await conn.fetchval(
            "SELECT status FROM contacts WHERE phone_e164 = $1", opt_out_phone
        )

    print(
        f"Processados pelo worker: {processed}/{expected_updated} | "
        f"Status do contato opt-out ({opt_out_phone}): {opt_out_status}"
    )
    await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
