#!/usr/bin/env python3
"""Consolida histórico de leilões e integra resultados comprovados das fontes.

Datas vencidas da base ativa NÃO comprovam arrematação. Resultados da fonte
complementar só são importados com a classificação e evidência fornecidas
pelo coletor (por exemplo, cartão público "Arrematado por" da Hasta).
"""
from __future__ import annotations

from pathlib import Path
import re
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE_ATIVA = ROOT / "coleta" / "base_consolidada_com_caixa.csv"
BASE_HISTORICA = ROOT / "historico" / "base_leiloes_encerrados.csv"
BASE_COMPLEMENTAR = ROOT / "historico" / "base_leiloes_encerrados_complementar.csv"

COLUNAS = [
    "ID_Registro", "Codigo_Imovel", "Codigo_Leilao", "Numero_Lote",
    "Site_Origem", "Leiloeiro", "Modalidade", "Tipo_Imovel",
    "Estado", "Municipio", "Bairro", "Endereco", "Data_Encerramento",
    "Resultado", "Valor_Avaliacao", "Valor_Primeira_Praca",
    "Valor_Segunda_Praca", "Valor_Arrematacao",
    "Desconto_Avaliacao_Percentual", "Link_Anuncio", "Link_Resultado",
    "Fonte_Verificacao", "Data_Verificacao", "Observacoes",
]
DATE_FIELDS = ("Data_Primeira_Praca", "Data_Segunda_Praca", "Data_Lance_Inicial")


def parse_date(value):
    value = "" if pd.isna(value) else str(value).strip()
    if not value:
        return pd.NaT
    if re.match(r"^\d{4}-\d{2}-\d{2}", value):
        return pd.to_datetime(value[:10], format="%Y-%m-%d", errors="coerce")
    match = re.search(r"(\d{1,2}/\d{1,2}/\d{2,4})", value)
    if match:
        return pd.to_datetime(match.group(1), dayfirst=True, errors="coerce")
    return pd.to_datetime(value, dayfirst=True, errors="coerce")


def read_csv(path):
    if not path.exists():
        return pd.DataFrame(columns=COLUNAS)
    try:
        df = pd.read_csv(path, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=COLUNAS)
    for column in COLUNAS:
        if column not in df.columns:
            df[column] = ""
    return df[COLUNAS].copy()


def key_for(row):
    # O BB informa várias matrículas sob o mesmo código bancário e leilão.
    # Para o coletor RIC 624/2023, preserve o identificador composto de origem
    # (código + matrícula + leilão + data), sem fundir matrículas distintas.
    source_id = str(row.get("ID_Registro", "")).strip()
    if (
        (
            str(row.get("Site_Origem", "")).strip().casefold() == "banco do brasil"
            and source_id.startswith("bb_ric624_")
        )
        or (
            str(row.get("Site_Origem", "")).strip().casefold() == "buscai leilões"
            and source_id.startswith("buscai_")
        )
    ):
        # Preserva IDs de origem quando o provedor não publica código de imóvel
        # nem URL individual. Sem isso, toda a amostra BuscAI colapsa para a
        # mesma chave (mesma página geral de catálogo).
        return source_id

    parts = [
        str(row.get("Site_Origem", "")).strip().casefold(),
        str(row.get("Codigo_Imovel", "")).strip(),
        str(row.get("Codigo_Leilao", "")).strip(),
        str(row.get("Numero_Lote", "")).strip(),
        str(row.get("Link_Resultado", "") or row.get("Link_Anuncio", "")).strip().casefold(),
    ]
    key = "|".join(parts)
    return key if key != "||||" else str(row.get("ID_Registro", "")).strip()


def derive_expired_from_active(today):
    if not BASE_ATIVA.exists():
        print(f"Base ativa não encontrada; mantendo histórico existente: {BASE_ATIVA}")
        return pd.DataFrame(columns=COLUNAS)

    active = pd.read_csv(BASE_ATIVA, dtype=str, encoding="utf-8-sig").fillna("")
    if active.empty:
        print("Base ativa vazia; nenhum derivado criado.")
        return pd.DataFrame(columns=COLUNAS)

    available = [field for field in DATE_FIELDS if field in active.columns]
    if not available:
        print("Base ativa sem campos de data de praça; nenhum derivado criado.")
        return pd.DataFrame(columns=COLUNAS)

    dates = pd.DataFrame({field: active[field].map(parse_date) for field in available}, index=active.index)
    last_event = dates.max(axis=1)
    start = today - pd.DateOffset(years=5)
    mask = last_event.notna() & (last_event.dt.normalize() < today) & (last_event.dt.normalize() >= start)
    expired = active.loc[mask].copy()
    event_dates = last_event.loc[expired.index]

    mapping = {
        "Codigo_Imovel": "Codigo_Imovel", "Codigo_Leilao": "Codigo_Leilao",
        "Numero_Lote": "Numero_Lote", "Site_Origem": "Site_Origem",
        "Modalidade": "Modalidade", "Tipo_Imovel": "Tipo_Imovel",
        "Estado": "Estado", "Municipio": "Municipio", "Bairro": "Bairro",
        "Endereco": "Endereco", "Valor_Avaliacao": "Valor_Avaliacao",
        "Valor_Primeira_Praca": "Valor_Primeira_Praca",
        "Valor_Segunda_Praca": "Valor_Segunda_Praca", "Link": "Link_Anuncio",
    }
    rows = []
    for idx, source in expired.iterrows():
        row = {column: "" for column in COLUNAS}
        for origin, destination in mapping.items():
            row[destination] = str(source.get(origin, "")).strip()
        row["Data_Encerramento"] = event_dates.loc[idx].strftime("%d/%m/%Y")
        row["Resultado"] = "Encerrado — resultado não verificado"
        row["Fonte_Verificacao"] = "Datas de praça na base ativa ABIR TI"
        row["Data_Verificacao"] = today.strftime("%d/%m/%Y")
        row["Observacoes"] = (
            "Data de praça vencida. Não comprova arrematação, cancelamento ou suspensão; "
            "consultar o portal de origem. Registro derivado da base ativa, não de arquivo "
            "histórico completo de resultados."
        )
        row["ID_Registro"] = key_for(row)
        rows.append(row)
    print(f"Base ativa analisada: {len(active):,}")
    print(f"Registros derivados com datas vencidas nos últimos cinco anos: {len(rows):,}")
    return pd.DataFrame(rows, columns=COLUNAS)


def main():
    today = pd.Timestamp.now().normalize()
    old = read_csv(BASE_HISTORICA)
    complementary = read_csv(BASE_COMPLEMENTAR)
    derived = derive_expired_from_active(today)

    # Recalcula somente os derivados da base ativa; preserva resultados de fontes.
    if not old.empty:
        is_derived = old["Fonte_Verificacao"].astype(str).eq("Datas de praça na base ativa ABIR TI")
        old = old.loc[~is_derived].copy()

    frames = [frame for frame in (old, complementary, derived) if not frame.empty]
    combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUNAS)
    combined = combined[COLUNAS].fillna("")
    combined["_key"] = combined.apply(key_for, axis=1)
    combined = combined.drop_duplicates(subset=["_key"], keep="first").drop(columns=["_key"])

    # Normaliza datas e mantém apenas a janela histórica solicitada.
    parsed = combined["Data_Encerramento"].map(parse_date)
    start = pd.Timestamp(year=2021, month=1, day=1)
    end = today
    dated_in_period = parsed.notna() & (parsed >= start) & (parsed <= end)

    # Alguns atos oficiais estaduais identificam o ano do certame no código
    # (ex.: 002/2024), mas não informam a data da sessão no extrato publicado.
    # Preservar esses registros com Data_Encerramento vazia, sem inventar dia.
    auction_year = combined["Codigo_Leilao"].astype(str).str.extract(r"(20\d{2})", expand=False)
    official_undated = (
        combined["Site_Origem"].astype(str).str.strip().eq("Fazenda do Estado de São Paulo")
        & parsed.isna()
        & auction_year.isin([str(year) for year in range(2021, today.year + 1)])
    )
    valid_period = dated_in_period | official_undated
    outside = int((~valid_period).sum())
    combined = combined.loc[valid_period].copy()
    combined.to_csv(BASE_HISTORICA, index=False, sep=";", encoding="utf-8-sig")

    report_year = parsed.loc[valid_period].dt.year.astype("Int64")
    undated_mask = official_undated.loc[valid_period]
    if undated_mask.any():
        report_year.loc[undated_mask] = auction_year.loc[valid_period].loc[undated_mask].astype("Int64")
    years = report_year.value_counts().sort_index()
    print(f"Histórico anterior preservado: {len(old):,}")
    print(f"Registros da base complementar integrados: {len(complementary):,}")
    print(f"Registros derivados (resultado não verificado): {len(derived):,}")
    print(f"Registros sem data válida ou fora do período ignorados: {outside:,}")
    print(f"TOTAL consolidado 2021–{today.year}: {len(combined):,}")
    print("Distribuição por ano:")
    for year in range(2021, today.year + 1):
        print(f"{year}: {int(years.get(year, 0)):,}")
    if not complementary.empty:
        print("Distribuição de resultados da fonte complementar:")
        print(complementary["Resultado"].value_counts(dropna=False).to_string())
    print(f"Arquivo consolidado gravado: {BASE_HISTORICA}")


if __name__ == "__main__":
    main()
