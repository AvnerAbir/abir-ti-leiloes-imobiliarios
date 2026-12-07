#!/usr/bin/env python3
"""Consolida registros de leilões com datas de praça vencidas.

Importante: data vencida não comprova arrematação, cancelamento ou resultado.
Esses registros são gravados como "não verificados", sem inventar resultados.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE_ATIVA = ROOT / "coleta" / "base_consolidada_com_caixa.csv"
BASE_HISTORICA = ROOT / "historico" / "base_leiloes_encerrados.csv"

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


def key_for(row):
    parts = [
        str(row.get("Site_Origem", "")).strip(),
        str(row.get("Codigo_Imovel", "")).strip(),
        str(row.get("Codigo_Leilao", "")).strip(),
        str(row.get("Numero_Lote", "")).strip(),
        str(row.get("Link_Anuncio", "")).strip(),
    ]
    return "|".join(parts)


def main():
    if not BASE_ATIVA.exists():
        raise SystemExit(f"Base ativa não encontrada: {BASE_ATIVA}")

    active = pd.read_csv(BASE_ATIVA, dtype=str, encoding="utf-8-sig").fillna("")
    if active.empty:
        raise SystemExit("A base ativa está vazia; histórico não foi alterado.")

    dates = pd.DataFrame(index=active.index)
    for field in DATE_FIELDS:
        if field in active.columns:
            dates[field] = active[field].map(parse_date)
    if dates.empty:
        raise SystemExit("A base ativa não contém campos de data de praça.")

    last_event = dates.max(axis=1)
    today = pd.Timestamp.now().normalize()
    start = today - pd.DateOffset(years=5)
    mask = last_event.notna() & (last_event.dt.normalize() < today) & (last_event.dt.normalize() >= start)
    expired = active.loc[mask].copy()
    event_dates = last_event.loc[expired.index]

    rows = []
    mapping = {
        "Codigo_Imovel": "Codigo_Imovel",
        "Codigo_Leilao": "Codigo_Leilao",
        "Numero_Lote": "Numero_Lote",
        "Site_Origem": "Site_Origem",
        "Modalidade": "Modalidade",
        "Tipo_Imovel": "Tipo_Imovel",
        "Estado": "Estado",
        "Municipio": "Municipio",
        "Bairro": "Bairro",
        "Endereco": "Endereco",
        "Valor_Avaliacao": "Valor_Avaliacao",
        "Valor_Primeira_Praca": "Valor_Primeira_Praca",
        "Valor_Segunda_Praca": "Valor_Segunda_Praca",
        "Link": "Link_Anuncio",
    }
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

    derived = pd.DataFrame(rows, columns=COLUNAS)
    if BASE_HISTORICA.exists():
        old = pd.read_csv(BASE_HISTORICA, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
        for column in COLUNAS:
            if column not in old.columns:
                old[column] = ""
        old = old[COLUNAS]
    else:
        old = pd.DataFrame(columns=COLUNAS)

    # Preserva registros históricos previamente comprovados; substitui apenas
    # linhas derivadas da base ativa pela versão recalculada.
    if not old.empty:
        derived_ids = set(derived["ID_Registro"].astype(str))
        is_derived = old["Fonte_Verificacao"].astype(str).eq("Datas de praça na base ativa ABIR TI")
        old = old.loc[~(is_derived & old["ID_Registro"].astype(str).isin(derived_ids))]

    combined = pd.concat([old, derived], ignore_index=True)
    combined["_key"] = combined.apply(key_for, axis=1)
    combined.loc[combined["_key"].eq("||||"), "_key"] = combined.loc[combined["_key"].eq("||||"), "ID_Registro"]
    combined = combined.drop_duplicates(subset=["_key"], keep="first").drop(columns=["_key"])
    combined = combined[COLUNAS]
    combined.to_csv(BASE_HISTORICA, index=False, sep=";", encoding="utf-8-sig")

    print(f"Base ativa analisada: {len(active):,}")
    print(f"Registros com datas de praça vencidas nos últimos cinco anos: {len(derived):,}")
    print(f"Total gravado na base histórica (inclui registros anteriores): {len(combined):,}")
    print("Todos os registros derivados foram classificados como resultado não verificado.")


if __name__ == "__main__":
    main()
