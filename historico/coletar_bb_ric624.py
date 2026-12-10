#!/usr/bin/env python3
"""Importa o anexo oficial BB (RIC 624/2023) com resultados de leilões 2019–2023.

Fonte: Câmara dos Deputados, documento público que contém a relação individualizada
de imóveis e leilões do Banco do Brasil. O importador seleciona apenas eventos
realizados de 01/01/2021 a 31/12/2023 e preserva a classificação de venda do BB.
"""
from __future__ import annotations

import re
from pathlib import Path
from datetime import datetime
import requests
import pdfplumber
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "historico" / "base_leiloes_encerrados_complementar.csv"
SOURCE_URL = "https://www.camara.leg.br/proposicoesWeb/prop_mostrarintegra?codteor=2283443"
SOURCE_NAME = "Banco do Brasil — RIC 624/2023 — Relação de Imóveis e Leilões BB (2019–2023)"
COLS = [
    "ID_Registro", "Codigo_Imovel", "Codigo_Leilao", "Numero_Lote",
    "Site_Origem", "Leiloeiro", "Modalidade", "Tipo_Imovel", "Estado",
    "Municipio", "Bairro", "Endereco", "Data_Encerramento", "Resultado",
    "Valor_Avaliacao", "Valor_Primeira_Praca", "Valor_Segunda_Praca",
    "Valor_Arrematacao", "Desconto_Avaliacao_Percentual", "Link_Anuncio",
    "Link_Resultado", "Fonte_Verificacao", "Data_Verificacao", "Observacoes",
]

def clean(value):
    return re.sub(r"\\s+", " ", str(value or "")).strip()

def money(value):
    value = clean(value)
    if not value or "nao houve" in value.casefold() or "não houve" in value.casefold():
        return ""
    return value

def parse_date(value):
    value = clean(value)
    try:
        return datetime.strptime(value, "%d/%m/%Y")
    except ValueError:
        return None

def extract_rows(pdf_path):
    found = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            tables = page.extract_tables()
            for table in tables or []:
                for raw in table:
                    if not raw or len(raw) < 13:
                        continue
                    row = [clean(v) for v in raw[:13]]
                    if not re.fullmatch(r"\\d{5,}", row[0]):
                        continue
                    if row[2].upper() not in {
                        "AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT",
                        "MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO",
                        "RR","SC","SP","SE","TO"
                    }:
                        continue
                    found.append((row, page_no))
    return found

def main():
    print(f"Baixando fonte pública: {SOURCE_URL}")
    response = requests.get(
        SOURCE_URL,
        headers={"User-Agent": "ABIR-TI/1.0 (public historical data; contact: public research)"},
        timeout=(20, 90),
    )
    response.raise_for_status()
    if not response.content.startswith(b"%PDF"):
        raise RuntimeError(
            f"A Câmara não retornou PDF (content-type={response.headers.get('content-type')})."
        )
    temp_pdf = ROOT / "historico" / "_bb_ric_624_2023_temp.pdf"
    temp_pdf.write_bytes(response.content)
    try:
        extracted = extract_rows(temp_pdf)
    finally:
        temp_pdf.unlink(missing_ok=True)

    if not extracted:
        raise RuntimeError(
            "Nenhuma linha tabular foi extraída do PDF; não alterei a base complementar."
        )

    today = datetime.now().strftime("%d/%m/%Y")
    imported = []
    for cells, page_no in extracted:
        bank_id, city, uf, address, matricula, sold, auction_no, date_text, min_bid, sale_value, auctioneer, fee, failed = cells
        event_date = parse_date(date_text)
        if not event_date or not (2021 <= event_date.year <= 2023):
            continue

        sold_flag = sold.strip().upper()
        sold_amount = money(sale_value)
        if sold_flag == "S" and sold_amount:
            result = "Arrematado"
            arrematacao = sold_amount
        elif sold_flag == "N" or "não houve" in sale_value.casefold() or "nao houve" in sale_value.casefold():
            result = "Encerrado sem arrematação confirmada"
            arrematacao = ""
        else:
            result = "Resultado não verificado"
            arrematacao = ""

        key = f"bb_ric624_{bank_id}_{matricula}_{auction_no}_{event_date:%Y%m%d}"
        imported.append({
            "ID_Registro": key,
            "Codigo_Imovel": bank_id,
            "Codigo_Leilao": auction_no,
            "Numero_Lote": "",
            "Site_Origem": "Banco do Brasil",
            "Leiloeiro": auctioneer,
            "Modalidade": "Leilão oficial",
            "Tipo_Imovel": "",
            "Estado": uf.upper(),
            "Municipio": city.title(),
            "Bairro": "",
            "Endereco": address,
            "Data_Encerramento": event_date.strftime("%d/%m/%Y"),
            "Resultado": result,
            "Valor_Avaliacao": "",
            "Valor_Primeira_Praca": min_bid,
            "Valor_Segunda_Praca": "",
            "Valor_Arrematacao": arrematacao,
            "Desconto_Avaliacao_Percentual": "",
            "Link_Anuncio": "",
            "Link_Resultado": SOURCE_URL,
            "Fonte_Verificacao": SOURCE_NAME,
            "Data_Verificacao": today,
            "Observacoes": (
                f"ID bancário: {bank_id}; matrícula/CRI: {matricula}; "
                f"vendido informado pelo BB: {sold_flag}; leiloeiro: {auctioneer}; "
                f"comissão informada: {fee}; leilões fracassados/desertos anteriores: {failed}; "
                f"página {page_no} do documento. Fonte não informa URL individual do anúncio."
            ),
        })

    if not imported:
        raise RuntimeError(
            "O PDF foi lido, mas não há linhas de 2021–2023. Base complementar preservada."
        )

    new = pd.DataFrame(imported, columns=COLS)
    if OUT.exists():
        try:
            old = pd.read_csv(OUT, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
        except pd.errors.EmptyDataError:
            old = pd.DataFrame(columns=COLS)
    else:
        old = pd.DataFrame(columns=COLS)
    for col in COLS:
        if col not in old.columns:
            old[col] = ""
    old = old[COLS]
    # Substitui apenas a carga desta fonte; preserva outras fontes complementares.
    old = old.loc[old["Fonte_Verificacao"] != SOURCE_NAME]
    combined = pd.concat([old, new], ignore_index=True)
    combined = combined.drop_duplicates(subset=["ID_Registro"], keep="last")
    combined.to_csv(OUT, index=False, sep=";", encoding="utf-8-sig")

    years = pd.to_datetime(new["Data_Encerramento"], dayfirst=True).dt.year.value_counts().sort_index()
    print(f"Linhas tabulares identificadas no documento: {len(extracted)}")
    print(f"Registros BB importados (2021–2023): {len(new)}")
    print(f"Arrematados: {(new['Resultado'] == 'Arrematado').sum()}")
    print(f"Sem arrematação confirmada: {(new['Resultado'] == 'Encerrado sem arrematação confirmada').sum()}")
    print("Distribuição por ano:")
    for year in (2021, 2022, 2023):
        print(f"{year}: {int(years.get(year, 0))}")
    print(f"CSV complementar atualizado: {OUT}")

if __name__ == "__main__":
    main()
