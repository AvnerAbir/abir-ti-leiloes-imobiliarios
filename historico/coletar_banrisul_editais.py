#!/usr/bin/env python3
"""Coleta o arquivo público de editais imobiliários do Banrisul.

Não classifica resultado de leilão. Gera inventário separado para revisão,
pois edital prova oferta e condições, não arrematação/deserção.
"""
from __future__ import annotations

import csv
import io
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber
import requests
from bs4 import BeautifulSoup

BASE = "https://www.banrisul.com.br/bob/site/data/licitacoes/"
PAGES = [urljoin(BASE, f"bmxz00bt_AndamentoVendasImoveis_pag{i}.html") for i in range(1, 4)]
OUT = Path("historico/banrisul_editais_imoveis.csv")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ABIRTI-Research/1.0; public-data-contact)"
}
FIELDS = [
    "ID_Edital", "Ano_Codigo", "Modalidade", "Situacao_Portal",
    "Data_Publicacao", "Data_Primeira_Praca", "Data_Segunda_Praca",
    "Leiloeiro", "Objeto_Resumo", "URL_Edital_Banrisul", "URL_PDF_Edital",
    "Texto_Edital", "Resultado", "Data_Coleta"
]

def get(url: str) -> requests.Response:
    r = requests.get(url, headers=HEADERS, timeout=35)
    r.raise_for_status()
    return r

def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()

def date_from(text: str, label: str) -> str:
    m = re.search(label + r".{0,80}?(\d{2}/\d{2}/\d{4})", text, re.I | re.S)
    return m.group(1) if m else ""

def main() -> None:
    session = requests.Session()
    session.headers.update(HEADERS)
    rows = {}
    collected = datetime.now().astimezone().isoformat(timespec="seconds")

    for page_url in PAGES:
        response = session.get(page_url, timeout=35)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        for a in soup.find_all("a", href=True):
            href = urljoin(page_url, a["href"])
            m = re.search(r"bmxz00bt_aviso_(\d+)_(20\d{2})\.html", href, re.I)
            if not m:
                continue
            number, year = m.group(1), m.group(2)
            auction_id = f"{number}/{year}"
            if auction_id in rows:
                continue
            try:
                detail = session.get(href, timeout=35)
                detail.raise_for_status()
                dsoup = BeautifulSoup(detail.content, "html.parser")
                detail_text = clean(dsoup.get_text(" ", strip=True))
                pdf_url = ""
                for link in dsoup.find_all("a", href=True):
                    candidate = urljoin(href, link["href"])
                    if ".pdf" in candidate.lower():
                        pdf_url = candidate
                        break
                pdf_text = ""
                if pdf_url:
                    try:
                        pdf_resp = session.get(pdf_url, timeout=50)
                        pdf_resp.raise_for_status()
                        with pdfplumber.open(io.BytesIO(pdf_resp.content)) as pdf:
                            pdf_text = clean(" ".join(p.extract_text() or "" for p in pdf.pages))
                    except Exception as exc:
                        pdf_text = f"[FALHA_EXTRAIR_PDF: {type(exc).__name__}: {exc}]"
                combined = clean(pdf_text or detail_text)
                if not re.search(r"im[oó]ve|im[oó]vel|matr[ií]cula|terreno|apartamento|casa", combined, re.I):
                    continue
                mode = ""
                mm = re.search(r"Modalidade:\s*(.{2,80}?)(?:Tipo:|Objeto:)", detail_text, re.I)
                if mm:
                    mode = clean(mm.group(1))
                pub = date_from(detail_text, r"Publicada em")
                first = date_from(combined, r"(?:Primeiro|1º|1o)\s+(?:P[uú]blico\s+)?Leil[aã]o")
                second = date_from(combined, r"(?:Segundo|2º|2o)\s+(?:P[uú]blico\s+)?Leil[aã]o")
                auctioneer = ""
                am = re.search(r"(?:LEILOEIR[AO] OFICIAL)\s+(.{3,130}?)(?:, autorizado|, matr[ií]cula| torna p[uú]blico)", combined, re.I)
                if am:
                    auctioneer = clean(am.group(1))
                summary = detail_text[:1600]
                rows[auction_id] = {
                    "ID_Edital": auction_id,
                    "Ano_Codigo": year,
                    "Modalidade": mode or ("Leilão" if "leil" in detail_text.lower() else ""),
                    "Situacao_Portal": "Julgamento" if "Julgamento" in detail_text else "",
                    "Data_Publicacao": pub,
                    "Data_Primeira_Praca": first,
                    "Data_Segunda_Praca": second,
                    "Leiloeiro": auctioneer,
                    "Objeto_Resumo": summary,
                    "URL_Edital_Banrisul": href,
                    "URL_PDF_Edital": pdf_url,
                    "Texto_Edital": combined[:30000],
                    "Resultado": "Resultado não verificado — edital comprova oferta, não arrematação",
                    "Data_Coleta": collected,
                }
            except Exception as exc:
                rows[auction_id] = {
                    "ID_Edital": auction_id, "Ano_Codigo": year,
                    "Resultado": f"Falha de coleta: {type(exc).__name__}: {exc}",
                    "URL_Edital_Banrisul": href, "Data_Coleta": collected
                }
            time.sleep(0.25)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows.values())
    years = {}
    for row in rows.values():
        y = row.get("Ano_Codigo", "")
        years[y] = years.get(y, 0) + 1
    print(f"Editais Banrisul inventariados: {len(rows)}")
    print("Distribuição por ano do código:", years)
    print(f"Arquivo: {OUT}")
    print("ATENÇÃO: inventário de editais, não base de arrematações confirmadas.")

if __name__ == "__main__":
    main()
