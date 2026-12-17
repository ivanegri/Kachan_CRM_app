"""
Gera um arquivo CSV ou XLSX de teste com 50.000 linhas misturando:
- celulares válidos
- celulares sem o 9º dígito (que o sanitizer deve corrigir)
- telefones fixos (descartados)
- formatos sujos e inválidos (descartados)
- duplicados (contabilizados)
"""
import argparse
import csv
import random
from pathlib import Path


def generate_rows(total_rows: int = 50_000, include_opted_out_phone: str | None = None):
    rng = random.Random(2026)
    bairros = ["Centro", "Eloy Chaves", "Ponte São João", "Vila Arens", "Retiro", "Alvorada"]
    regioes = ["Centro", "Eloy Chaves", "Ponte São João", "Vila Rami", "Retiro", "Vetor Oeste"]
    tags = ["saude", "esporte", "educacao", "seguranca", "evento_2026"]

    rows = []
    for i in range(total_rows):
        if include_opted_out_phone and i == 10:
            phone = include_opted_out_phone
        elif i % 25 == 0:
            # Telefone fixo (começa com 4) -> deve ser descartado
            phone = f"(11) 4521-{1000 + (i % 8999):04d}"
        elif i % 33 == 0:
            # Inválido curto
            phone = f"11999{i % 1000}"
        elif i % 20 == 0 and i > 0:
            # Duplicado proposital de um índice anterior válido
            base = 91000000 + (i - 1)
            phone = f"11{base}"
        elif i % 7 == 0:
            # Celular de 8 dígitos sem o 9º dígito -> sanitizer insere o 9
            phone = f"(11) {7000 + (i % 2999)}-{1000 + (i % 8999):04d}"
        else:
            # Celular formatado com sujeira variada
            num = 91000000 + i
            if i % 3 == 0:
                phone = f"+55 (11) {str(num)[:5]}-{str(num)[5:]}"
            else:
                phone = f"11 {num}"

        rows.append(
            {
                "Nome Completo": f"Cidadão Teste {i}",
                "WhatsApp": phone,
                "Bairro": bairros[i % len(bairros)],
                "Região": regioes[i % len(regioes)],
                "Liderança": f"Líder {(i % 15) + 1}",
                "Tags": f"{tags[i % len(tags)]}, {tags[(i + 1) % len(tags)]}",
                "Origem": "planilha_50k_homologacao",
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=50_000)
    parser.add_argument("--out", type=str, default="/tmp/teste_50k.csv")
    parser.add_argument("--opted-out-phone", type=str, default=None)
    args = parser.parse_args()

    rows = generate_rows(args.rows, args.opted_out_phone)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)

    print(f"Gerado {out_path} com {len(rows)} linhas.")


if __name__ == "__main__":
    main()
