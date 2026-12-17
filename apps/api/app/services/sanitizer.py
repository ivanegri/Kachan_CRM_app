import csv
import io
import json
import re
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import asyncpg
import pandas as pd

# Conjunto oficial ANATEL de DDDs válidos no Brasil
VALID_BR_DDDS: set[str] = {
    "11", "12", "13", "14", "15", "16", "17", "18", "19",
    "21", "22", "24", "27", "28",
    "31", "32", "33", "34", "35", "37", "38",
    "41", "42", "43", "44", "45", "46", "47", "48", "49",
    "51", "53", "54", "55",
    "61", "62", "63", "64", "65", "66", "67", "68", "69",
    "71", "73", "74", "75", "77", "79",
    "81", "82", "83", "84", "85", "86", "87", "88", "89",
    "91", "92", "93", "94", "95", "96", "97", "98", "99",
}


@dataclass
class SanitizedContact:
    phone_e164: str
    full_name: str | None
    bairro: str | None
    regiao: str | None
    lideranca: str | None
    tags: list[str]
    opt_in_source: str | None
    notes: str | None


@dataclass
class SanitizeResult:
    valid_records: list[SanitizedContact]
    errors: list[dict[str, Any]]
    total_rows: int
    duplicates_in_file: int
    invalid_count: int


def normalize_br_mobile(raw_value: Any) -> tuple[str | None, str | None]:
    """
    Normaliza telefone celular brasileiro para E.164 (55 + DDD(2) + 9 + 8 dígitos = 13 dígitos).
    Retorna (phone_e164, None) se válido, ou (None, motivo_erro) se fixo ou inválido.
    """
    if raw_value is None:
        return None, "telefone_vazio"

    raw_str = str(raw_value).strip()
    if not raw_str or raw_str.lower() in {"nan", "none", "null", "na"}:
        return None, "telefone_vazio"

    # Trata números lidos como float pelo Excel (ex.: "11999999999.0")
    if re.fullmatch(r"\d+\.0+", raw_str):
        raw_str = raw_str.split(".", 1)[0]

    digits = re.sub(r"\D", "", raw_str)
    if not digits:
        return None, "telefone_sem_digitos"

    # Remove zeros à esquerda de discagem (ex.: 011999999999)
    if digits.startswith("0") and len(digits) in (11, 12):
        digits = digits[1:]

    # Remove DDI 55 se presente (ex.: 55 + 10 ou 11 dígitos)
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]

    if len(digits) not in (10, 11):
        return None, "tamanho_invalido"

    ddd = digits[:2]
    if ddd not in VALID_BR_DDDS:
        return None, "ddd_invalido"

    subscriber = digits[2:]

    # 8 dígitos começando com 2-5 -> telefone fixo (Regra 2 do SPEC.md)
    if len(subscriber) == 8:
        if subscriber[0] in {"2", "3", "4", "5"}:
            return None, "telefone_fixo"
        if subscriber[0] in {"6", "7", "8", "9"}:
            subscriber = "9" + subscriber
        else:
            return None, "numero_invalido"

    # 9 dígitos: precisa começar com 9 e o segundo dígito ser >= 6
    if len(subscriber) == 9:
        if subscriber[0] != "9" or subscriber[1] in {"0", "1", "2", "3", "4", "5"}:
            return None, "nao_celular"
    else:
        return None, "tamanho_invalido"

    # Rejeita sequências repetidas óbvias (ex.: 999999999)
    if len(set(subscriber)) <= 1:
        return None, "numero_repetido"

    return f"55{ddd}{subscriber}", None


def _clean_text(val: Any) -> str | None:
    if val is None:
        return None
    text = str(val).strip()
    if not text or text.lower() in {"nan", "none", "null", "nat"}:
        return None
    return re.sub(r"\s+", " ", text)


def _parse_tags(raw_tags: Any, default_tags: list[str]) -> list[str]:
    tags: list[str] = []
    cleaned = _clean_text(raw_tags)
    if cleaned:
        for part in re.split(r"[,;|]", cleaned):
            tag = part.strip().lower().replace(" ", "_")
            if tag and tag not in tags:
                tags.append(tag)
    for dt in default_tags:
        dt_norm = dt.strip().lower().replace(" ", "_")
        if dt_norm and dt_norm not in tags:
            tags.append(dt_norm)
    return tags


def read_tabular_file(content: bytes, filename: str) -> pd.DataFrame:
    """Lê CSV ou XLSX preservando todas as células como texto."""
    lower = (filename or "").lower()
    buf = io.BytesIO(content)

    if lower.endswith((".xlsx", ".xls")):
        return pd.read_excel(buf, dtype=str, keep_default_na=False)

    # CSV: tenta UTF-8 com detecção automática de separador, fallback latin-1
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(encoding)
            sample = text[:4096]
            sep = ";" if sample.count(";") > sample.count(",") else ","
            return pd.read_csv(
                io.StringIO(text),
                sep=sep,
                dtype=str,
                keep_default_na=False,
            )
        except UnicodeDecodeError:
            continue

    raise ValueError("Não foi possível decodificar o arquivo CSV.")


def suggest_column_mapping(columns: list[str]) -> dict[str, str | None]:
    lowered = {c.strip().lower(): c for c in columns}

    def match(candidates: tuple[str, ...]) -> str | None:
        for cand in candidates:
            for key, orig in lowered.items():
                if cand in key:
                    return orig
        return None

    return {
        "phone": match(("telefone", "celular", "whatsapp", "fone", "phone", "tel", "numero")),
        "full_name": match(("nome", "name", "cidadao", "contato")),
        "bairro": match(("bairro", "neighborhood", "vila", "jardim")),
        "regiao": match(("regiao", "região", "vetor", "zona", "region")),
        "lideranca": match(("lideranca", "liderança", "indicacao", "indicação", "nucleo")),
        "tags": match(("tag", "etiqueta", "tema", "grupo", "segmento")),
        "opt_in_source": match(("origem", "fonte", "opt_in", "source", "campanha_origem")),
        "notes": match(("obs", "nota", "notes", "observacao", "observação")),
    }


def preview_file(content: bytes, filename: str) -> dict[str, Any]:
    df = read_tabular_file(content, filename)
    columns = [str(c) for c in df.columns.tolist()]
    sample_rows = df.head(5).to_dict(orient="records")
    return {
        "columns": columns,
        "total_rows": int(len(df)),
        "suggested_mapping": suggest_column_mapping(columns),
        "sample_rows": sample_rows,
    }


def sanitize_dataframe(
    df: pd.DataFrame,
    mapping: dict[str, str | None],
    default_opt_in_source: str | None = None,
    default_tags: list[str] | None = None,
) -> SanitizeResult:
    phone_col = mapping.get("phone")
    if not phone_col or phone_col not in df.columns:
        raise ValueError(f"Coluna de telefone '{phone_col}' não encontrada no arquivo.")

    default_tags = default_tags or []
    total_rows = int(len(df))
    seen_phones: dict[str, int] = {}
    valid_records: list[SanitizedContact] = []
    errors: list[dict[str, Any]] = []
    duplicates_in_file = 0

    name_col = mapping.get("full_name")
    bairro_col = mapping.get("bairro")
    regiao_col = mapping.get("regiao")
    lideranca_col = mapping.get("lideranca")
    tags_col = mapping.get("tags")
    source_col = mapping.get("opt_in_source")
    notes_col = mapping.get("notes")

    def get_col(row_dict: dict[str, Any], col: str | None) -> Any:
        return row_dict.get(col) if col and col in df.columns else None

    for idx, row in enumerate(df.to_dict(orient="records"), start=2):
        raw_phone = get_col(row, phone_col)
        phone_e164, err_reason = normalize_br_mobile(raw_phone)
        if not phone_e164:
            errors.append(
                {
                    "linha": idx,
                    "telefone_bruto": str(raw_phone or ""),
                    "nome": _clean_text(get_col(row, name_col)) or "",
                    "motivo": err_reason or "invalido",
                }
            )
            continue

        if phone_e164 in seen_phones:
            duplicates_in_file += 1
            errors.append(
                {
                    "linha": idx,
                    "telefone_bruto": str(raw_phone or ""),
                    "nome": _clean_text(get_col(row, name_col)) or "",
                    "motivo": "duplicado_na_planilha",
                }
            )
            continue

        seen_phones[phone_e164] = idx
        source_val = _clean_text(get_col(row, source_col)) or _clean_text(default_opt_in_source)
        valid_records.append(
            SanitizedContact(
                phone_e164=phone_e164,
                full_name=_clean_text(get_col(row, name_col)),
                bairro=_clean_text(get_col(row, bairro_col)),
                regiao=_clean_text(get_col(row, regiao_col)),
                lideranca=_clean_text(get_col(row, lideranca_col)),
                tags=_parse_tags(get_col(row, tags_col), default_tags),
                opt_in_source=source_val,
                notes=_clean_text(get_col(row, notes_col)),
            )
        )

    invalid_count = len(errors) - duplicates_in_file
    return SanitizeResult(
        valid_records=valid_records,
        errors=errors,
        total_rows=total_rows,
        duplicates_in_file=duplicates_in_file,
        invalid_count=invalid_count,
    )


def build_errors_csv(errors: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["linha", "telefone_bruto", "nome", "motivo"],
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(errors)
    return buf.getvalue().encode("utf-8-sig")


async def bulk_upsert_contacts(
    pool: asyncpg.Pool,
    records: list[SanitizedContact],
    batch_size: int = 1000,
) -> dict[str, int]:
    """
    Faz UPSERT em lotes de 1.000 contatos no PostgreSQL.
    REGRA CRÍTICA (LGPD): NUNCA altera `status` nem `opt_out_at` no ON CONFLICT,
    garantindo preservação irreversível de contatos `opted_out`.
    """
    if not records:
        return {"inserted": 0, "updated": 0, "opted_out_preserved": 0}

    sql = """
    WITH input_rows AS (
      SELECT *
      FROM UNNEST(
        $1::text[],
        $2::text[],
        $3::text[],
        $4::text[],
        $5::text[],
        $6::jsonb[],
        $7::text[],
        $8::text[]
      ) AS t(phone_e164, full_name, bairro, regiao, lideranca, tags_json, opt_in_source, notes)
    ),
    upserted AS (
      INSERT INTO contacts (
        phone_e164, full_name, bairro, regiao, lideranca, tags, status, opt_in_source, notes
      )
      SELECT
        i.phone_e164,
        i.full_name,
        i.bairro,
        i.regiao,
        i.lideranca,
        COALESCE(ARRAY(SELECT jsonb_array_elements_text(i.tags_json)), '{}'::text[]),
        'active',
        i.opt_in_source,
        i.notes
      FROM input_rows i
      ON CONFLICT (phone_e164) DO UPDATE SET
        full_name = COALESCE(NULLIF(EXCLUDED.full_name, ''), contacts.full_name),
        bairro = COALESCE(NULLIF(EXCLUDED.bairro, ''), contacts.bairro),
        regiao = COALESCE(NULLIF(EXCLUDED.regiao, ''), contacts.regiao),
        lideranca = COALESCE(NULLIF(EXCLUDED.lideranca, ''), contacts.lideranca),
        tags = ARRAY(
          SELECT DISTINCT val
          FROM unnest(COALESCE(contacts.tags, '{}'::text[]) || COALESCE(EXCLUDED.tags, '{}'::text[])) AS val
          WHERE val IS NOT NULL AND val <> ''
        ),
        opt_in_source = COALESCE(NULLIF(EXCLUDED.opt_in_source, ''), contacts.opt_in_source),
        notes = COALESCE(NULLIF(EXCLUDED.notes, ''), contacts.notes),
        updated_at = NOW()
        -- status e opt_out_at propositalmente intocados para preservar opted_out
      RETURNING (xmax = 0) AS was_inserted, status
    )
    SELECT
      COUNT(*) FILTER (WHERE was_inserted) AS inserted,
      COUNT(*) FILTER (WHERE NOT was_inserted) AS updated,
      COUNT(*) FILTER (WHERE NOT was_inserted AND status = 'opted_out') AS opted_out_preserved
    FROM upserted;
    """

    total_inserted = 0
    total_updated = 0
    total_opted_out_preserved = 0

    async with pool.acquire() as conn:
        async with conn.transaction():
            for start in range(0, len(records), batch_size):
                chunk = records[start : start + batch_size]
                phones = [r.phone_e164 for r in chunk]
                names = [r.full_name for r in chunk]
                bairros = [r.bairro for r in chunk]
                regioes = [r.regiao for r in chunk]
                liderancas = [r.lideranca for r in chunk]
                tags_json = [json.dumps(r.tags) for r in chunk]
                sources = [r.opt_in_source for r in chunk]
                notes = [r.notes for r in chunk]

                row = await conn.fetchrow(
                    sql,
                    phones,
                    names,
                    bairros,
                    regioes,
                    liderancas,
                    tags_json,
                    sources,
                    notes,
                )
                if row:
                    total_inserted += int(row["inserted"] or 0)
                    total_updated += int(row["updated"] or 0)
                    total_opted_out_preserved += int(row["opted_out_preserved"] or 0)

    return {
        "inserted": total_inserted,
        "updated": total_updated,
        "opted_out_preserved": total_opted_out_preserved,
    }


async def store_error_report(redis_client: Any, csv_bytes: bytes) -> str:
    report_id = uuid4().hex
    if redis_client is not None:
        await redis_client.set(f"import:errors:{report_id}", csv_bytes, ex=3600)
    return report_id
