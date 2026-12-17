"""
Popula 10.000 contatos fictícios realistas de Jundiaí/SP e valida o critério de aceite
do Sprint 2: filtros combinados respondendo em < 300ms.
"""
import asyncio
import os
import random
import time

import asyncpg

BAIRROS_POR_REGIAO = {
    "Centro": ["Centro", "Vila Arens", "Anhangabaú", "Chácara Urbana"],
    "Eloy Chaves": ["Eloy Chaves", "Parque Residencial Jundiaí", "Fazenda Grande", "Tulipas"],
    "Ponte São João": ["Ponte São João", "Vila Nambi", "Jardim Tamoio", "Colônia"],
    "Vetor Oeste": ["Alvorada", "Novo Horizonte", "Jardim Novo Horizonte", "Medeiros"],
    "Vila Rami": ["Vila Rami", "Agapeama", "Vila Maringá", "Jardim Guanabara"],
    "Retiro": ["Retiro", "Jardim Paulista", "Vila Hortolândia", "Caxambu"],
}

TAGS_POOL = ["saude", "esporte", "educacao", "seguranca", "infraestrutura", "evento_2026", "cultura"]
LIDERANCAS = ["Núcleo Central", "Associação Eloy", "Liderança Ponte", "Coletivo Oeste", "Gabinete Direto"]
NOMES = ["Ana", "Carlos", "Mariana", "João", "Fernanda", "Lucas", "Patrícia", "Rafael", "Juliana", "Marcos"]
SOBRENOMES = ["Silva", "Santos", "Oliveira", "Souza", "Pereira", "Costa", "Rodrigues", "Almeida", "Lima", "Ferreira"]


async def main() -> None:
    db_url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:54322/postgres")
    pool = await asyncpg.create_pool(dsn=db_url, statement_cache_size=0)

    total = 10_000
    phones = []
    names = []
    bairros = []
    regioes = []
    liderancas = []
    tags_json = []
    statuses = []

    regiao_keys = list(BAIRROS_POR_REGIAO.keys())
    rng = random.Random(42)

    import json

    for i in range(total):
        phone = f"55119{80000000 + i:08d}"
        regiao = regiao_keys[i % len(regiao_keys)]
        bairro = rng.choice(BAIRROS_POR_REGIAO[regiao])
        nome = f"{rng.choice(NOMES)} {rng.choice(SOBRENOMES)} #{i}"
        lid = rng.choice(LIDERANCAS)
        tags = rng.sample(TAGS_POOL, k=rng.randint(1, 3))
        st = "active" if i % 20 != 0 else ("opted_out" if i % 40 == 0 else "invalid_number")

        phones.append(phone)
        names.append(nome)
        bairros.append(bairro)
        regioes.append(regiao)
        liderancas.append(lid)
        tags_json.append(json.dumps(tags))
        statuses.append(st)

    t0 = time.perf_counter()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO contacts (phone_e164, full_name, bairro, regiao, lideranca, tags, status, opt_in_source)
            SELECT u.phone, u.nome, u.bairro, u.regiao, u.lid,
                   COALESCE(ARRAY(SELECT jsonb_array_elements_text(u.tags_j)), '{}'::text[]),
                   u.st, 'seed_10k'
            FROM UNNEST(
              $1::text[], $2::text[], $3::text[], $4::text[], $5::text[], $6::jsonb[], $7::text[]
            ) AS u(phone, nome, bairro, regiao, lid, tags_j, st)
            ON CONFLICT (phone_e164) DO NOTHING
            """,
            phones, names, bairros, regioes, liderancas, tags_json, statuses,
        )
    insert_ms = (time.perf_counter() - t0) * 1000
    print(f"Seed de {total} contatos concluído em {insert_ms:.1f} ms")

    # Benchmark de filtros combinados (Sprint 2: < 300ms)
    async with pool.acquire() as conn:
        t1 = time.perf_counter()
        cnt = await conn.fetchval(
            """
            SELECT COUNT(*) FROM contacts
            WHERE status = 'active'
              AND bairro = 'Eloy Chaves'
              AND tags && ARRAY['saude']::text[]
            """
        )
        rows = await conn.fetch(
            """
            SELECT id, phone_e164, full_name, bairro, regiao, tags
            FROM contacts
            WHERE status = 'active'
              AND bairro = 'Eloy Chaves'
              AND tags && ARRAY['saude']::text[]
            ORDER BY created_at DESC
            LIMIT 50 OFFSET 0
            """
        )
        query_ms = (time.perf_counter() - t1) * 1000
        print(f"Query filtrada combinada retornou {cnt} registros ({len(rows)} na página) em {query_ms:.2f} ms")

    await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
