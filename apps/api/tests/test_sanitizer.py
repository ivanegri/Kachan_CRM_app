import io
import pandas as pd

from app.services.sanitizer import (
    normalize_br_mobile,
    read_tabular_file,
    sanitize_dataframe,
)


def test_normalize_br_mobile_formats_and_ninth_digit():
    # Celular já completo com DDI 55 e formatação suja
    assert normalize_br_mobile("+55 (11) 98765-4321") == ("5511987654321", None)
    # Celular sem DDI 55
    assert normalize_br_mobile("(11) 99123-4567") == ("5511991234567", None)
    # Celular antigo de 8 dígitos começando com 9/8/7/6 -> insere o 9
    assert normalize_br_mobile("(11) 8765-4321") == ("5511987654321", None)
    assert normalize_br_mobile("551171234567") == ("5511971234567", None)
    # Float vindo do Excel
    assert normalize_br_mobile("11999887766.0") == ("5511999887766", None)


def test_normalize_br_mobile_rejects_landlines_and_invalid():
    # Telefone fixo (começa com 2-5) deve ser descartado
    assert normalize_br_mobile("(11) 4521-1234") == (None, "telefone_fixo")
    assert normalize_br_mobile("1133445566") == (None, "telefone_fixo")
    assert normalize_br_mobile("551122334455") == (None, "telefone_fixo")
    # DDD inválido
    assert normalize_br_mobile("00999887766") == (None, "ddd_invalido")
    # Curto demais
    assert normalize_br_mobile("119999") == (None, "tamanho_invalido")
    # Repetido
    assert normalize_br_mobile("11999999999") == (None, "numero_repetido")


def test_sanitize_dataframe_deduplicates_and_reads_csv_xlsx():
    csv_text = (
        "Nome;Telefone;Bairro;Tags\n"
        "Ana Silva;(11) 98888-1111;Centro;saude, esporte\n"
        "Ana Duplicada;5511988881111;Centro;saude\n"
        "Fixo Casa;(11) 4521-0000;Vila Arens;saude\n"
        "Sem Nono;(11) 8765-1234;Eloy Chaves;educacao\n"
    )
    df = read_tabular_file(csv_text.encode("utf-8"), "contatos.csv")
    res = sanitize_dataframe(
        df,
        mapping={"phone": "Telefone", "full_name": "Nome", "bairro": "Bairro", "tags": "Tags"},
        default_opt_in_source="evento",
        default_tags=["jundiai"],
    )
    assert res.total_rows == 4
    assert len(res.valid_records) == 2
    assert res.duplicates_in_file == 1
    assert res.invalid_count == 1
    assert res.valid_records[0].phone_e164 == "5511988881111"
    assert res.valid_records[1].phone_e164 == "5511987651234"
    assert "jundiai" in res.valid_records[0].tags

    # Verifica leitura XLSX também
    buf = io.BytesIO()
    pd.DataFrame([{"Nome": "João", "Telefone": "11991112222"}]).to_excel(buf, index=False)
    df_xlsx = read_tabular_file(buf.getvalue(), "contatos.xlsx")
    assert len(df_xlsx) == 1
    assert df_xlsx.iloc[0]["Telefone"] == "11991112222"
