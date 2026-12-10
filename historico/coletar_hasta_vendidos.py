#!/usr/bin/env python3
"""Importa resultados individualizados publicados pela Hasta em modo incremental.

A coleta é limitada ao catálogo público /vendidos. Cada registro mantém URL da
ficha Hasta e URL do leiloeiro quando disponível. O valor só é tratado como
arrematação quando aparece explicitamente no cartão de vendidos.
"""
from __future__ import annotations
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
import pandas as pd
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "historico" / "base_leiloes_encerrados_complementar.csv"
BASE = "https://hasta.com.br/vendidos"
HEADERS = {"User-Agent": "ABIR-TI historical research bot/1.0 (public catalog; respectful rate limit)"}
COLS = [
    "ID_Registro","Codigo_Imovel","Codigo_Leilao","Numero_Lote","Site_Origem",
    "Leiloeiro","Modalidade","Tipo_Imovel","Estado","Municipio","Bairro",
    "Endereco","Data_Encerramento","Resultado","Valor_Avaliacao",
    "Valor_Primeira_Praca","Valor_Segunda_Praca","Valor_Arrematacao",
    "Desconto_Avaliacao_Percentual","Link_Anuncio","Link_Resultado",
    "Fonte_Verificacao","Data_Verificacao","Observacoes"
]
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

# Dez intervalos cíclicos, alternados a cada requisição HTTP.
# Dez intervalos diferentes, todos abaixo de 10 segundos.
# Alternância cíclica: média de 7,25 segundos entre consultas.
INTERVALOS_CONSULTA = (5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0, 8.5, 9.0, 9.5)
PAUSAS_POR_LOTE = (30, 45, 60, 90)
CONTADOR_CONSULTAS = 0
CHECKPOINT_EVERY = 120  # publica o CSV a cada 120 fichas detalhadas

class PageNotFoundError(Exception):
    pass

class AccessBlockedError(Exception):
    pass

def get(url):
    """Acesso público com pausas variáveis e retentativas; nunca contorna bloqueios."""
    last_error = None
    global CONTADOR_CONSULTAS
    for attempt in range(3):
        try:
            if CONTADOR_CONSULTAS:
                delay = INTERVALOS_CONSULTA[(CONTADOR_CONSULTAS - 1) % len(INTERVALOS_CONSULTA)]
                print(f"Pausa programada antes da consulta {CONTADOR_CONSULTAS + 1}: {delay}s")
                time.sleep(delay)
            response = SESSION.get(url, timeout=(12, 30))
            CONTADOR_CONSULTAS += 1
            if response.status_code == 404:
                raise PageNotFoundError(f"Página não encontrada (404): {url}")
            if response.status_code in (403, 429):
                raise AccessBlockedError(
                    f"Bloqueio HTTP {response.status_code}; coleta interrompida sem tentar contornar."
                )
            if response.status_code >= 500:
                raise requests.exceptions.HTTPError(
                    f"Erro HTTP {response.status_code}", response=response
                )
            response.raise_for_status()
            return response.text
        except (AccessBlockedError, PageNotFoundError):
            raise
        except requests.exceptions.RequestException as exc:
            last_error = exc
            if attempt == 2:
                break
            delay = 5 * (attempt + 1)
            print(f"Falha temporária ({attempt + 1}/3) em {url}: {exc}. Nova tentativa em {delay}s.")
            time.sleep(delay)
    raise RuntimeError(f"Não foi possível acessar {url} após 3 tentativas: {last_error}")

def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()

def money(text):
    m = re.search(r"R\$\s*[\d.]+,\d{2}", text or "")
    return m.group(0) if m else ""

def find_card_text(anchor):
    node = anchor
    for _ in range(6):
        if not getattr(node, "parent", None):
            break
        node = node.parent
        txt = clean(node.get_text(" ", strip=True))
        if "Arrematado por" in txt:
            return txt
    return clean(anchor.get_text(" ", strip=True))

def persist(rows):
    """Grava o progresso sem apagar registros anteriores, permitindo retomada segura."""
    new = pd.DataFrame(rows, columns=COLS)
    if OUT.exists():
        old = pd.read_csv(OUT, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
        for col in COLS:
            if col not in old:
                old[col] = ""
        new = pd.concat([old[COLS], new], ignore_index=True)
    if not new.empty:
        new = new.drop_duplicates(subset=["ID_Registro"], keep="last")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(OUT, index=False, sep=";", encoding="utf-8-sig")
    return len(new)

def publish_progress():
    """Publica checkpoint no GitHub Actions para sobreviver ao fim do runner."""
    if os.getenv("GITHUB_ACTIONS") != "true" or not OUT.exists():
        return
    relative = OUT.relative_to(ROOT).as_posix()
    subprocess.run(["git", "add", relative], cwd=ROOT, check=True)
    changed = subprocess.run(
        ["git", "diff", "--cached", "--quiet"], cwd=ROOT
    ).returncode != 0
    if not changed:
        return
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], cwd=ROOT, check=True)
    subprocess.run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], cwd=ROOT, check=True)
    subprocess.run(["git", "commit", "-m", "Checkpoint da coleta histórica Hasta"], cwd=ROOT, check=True)
    subprocess.run(["git", "pull", "--rebase", "origin", "main"], cwd=ROOT, check=True)
    subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=ROOT, check=True)
    print("Checkpoint publicado no GitHub; a próxima execução poderá continuar sem refazer as fichas concluídas.")

def main():
    today = pd.Timestamp.now().strftime("%d/%m/%Y")
    first = get(BASE)
    soup = BeautifulSoup(first, "html.parser")
    body_text = clean(soup.get_text(" ", strip=True))
    pages = re.search(r"Página\s+1\s+de\s+(\d+)", body_text, re.I)
    if not pages:
        raise RuntimeError("Não foi possível identificar a paginação do catálogo Hasta; coleta cancelada para evitar importar apenas a primeira página.")
    total_pages = int(pages.group(1))
    if total_pages < 1 or total_pages > 1000:
        raise RuntimeError(f"Quantidade de páginas inesperada no catálogo Hasta: {total_pages}")
    print(f"Catálogo Hasta: {total_pages} páginas")
    cards = {}
    for page in range(1, total_pages + 1):
        html = first if page == 1 else get(f"{BASE}?pagina={page}")
        page_soup = BeautifulSoup(html, "html.parser")
        for a in page_soup.select('a[href*="/imovel/"]'):
            href = urljoin(BASE, a.get("href", ""))
            if not urlparse(href).netloc.endswith("hasta.com.br"):
                continue
            card = find_card_text(a)
            if "Arrematado por" not in card:
                continue
            cards[href] = card
        if page % 10 == 0:
            print(f"Páginas lidas: {page}/{total_pages}; fichas únicas: {len(cards)}")

    if not cards:
        raise RuntimeError("Nenhuma ficha de imóvel arrematado foi identificada no catálogo Hasta.")

    existing_codes = set()
    if OUT.exists():
        try:
            previous = pd.read_csv(OUT, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
            if "Codigo_Imovel" in previous.columns:
                existing_codes = set(previous["Codigo_Imovel"].astype(str).str.strip()) - {"", "nan"}
        except Exception as exc:
            print(f"Aviso: não foi possível ler base anterior para deduplicação: {exc}")
    before = len(cards)
    cards = {u: card for u, card in cards.items()
             if (re.search(r"/imovel/(\d+)", u) is None
                 or re.search(r"/imovel/(\d+)", u).group(1) not in existing_codes)}
    print(f"Fichas já coletadas ignoradas: {before - len(cards)}; novas para detalhar: {len(cards)}")
    rows = []
    consecutive_errors = 0
    not_found = 0
    missing_date = 0
    outside_period = 0
    included_by_year = {}
    for n, (url, card) in enumerate(cards.items(), 1):
        try:
            html = get(url)
        except PageNotFoundError:
            not_found += 1
            print(f"Ficha indisponível (404), ignorada: {url}")
            continue
        except AccessBlockedError:
            persist(rows)
            publish_progress()
            raise
        except RuntimeError as exc:
            consecutive_errors += 1
            print(f"Falha ao consultar ficha {n}/{len(cards)}: {exc}")
            if consecutive_errors >= 15:
                print("15 falhas consecutivas; pausa segura da coleta. Progresso parcial preservado.")
                break
            continue
        consecutive_errors = 0
        detail = BeautifulSoup(html, "html.parser")
        text = clean(detail.get_text(" ", strip=True))
        title = clean(detail.find("h1").get_text(" ", strip=True)) if detail.find("h1") else clean(detail.title.get_text(" ", strip=True) if detail.title else "")
        code = re.search(r"/imovel/(\d+)", url)
        loc = re.search(r"([^,|]+),\s*([A-Z]{2})\b", text)
        city = loc.group(1).strip() if loc else ""
        uf = loc.group(2) if loc else ""
        neighborhood = ""
        locline = re.search(r"📍\s*([^,]+),\s*([^,]+),\s*([A-Z]{2})", text)
        if locline:
            neighborhood = locline.group(1).strip()
            city = locline.group(2).strip()
            uf = locline.group(3)
        # Não usar a última data encontrada: a ficha pode listar 1ª e 2ª praça,
        # e a última data não significa que foi a data efetiva da arrematação.
        explicit_sale = re.findall(
            r"(?:arrematad[oa]\s+em|data\s+(?:da\s+)?(?:arremata[cç][aã]o|arremate|venda))"
            r"[^0-9]{0,40}(\d{2}/\d{2}/\d{4})",
            text, re.I
        )
        explicit_event = re.findall(
            r"(?:data\s+(?:do\s+)?(?:leil[aã]o|encerramento)|"
            r"(?:1º|1ª|1o|1a|2º|2ª|2o|2a)\s*(?:leil[aã]o|pra[cç]a)|"
            r"(?:leil[aã]o|pra[cç]a))[^0-9]{0,40}(\d{2}/\d{2}/\d{4})",
            text, re.I
        )
        unique_sale_dates = list(dict.fromkeys(explicit_sale))
        unique_event_dates = list(dict.fromkeys(explicit_event))
        if len(unique_sale_dates) == 1:
            event_date = unique_sale_dates[0]
        elif not unique_sale_dates and len(unique_event_dates) == 1:
            event_date = unique_event_dates[0]
        else:
            event_date = ""
        auctioneer = ""
        mm = re.search(r"Leiloeiro\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ][^|]{2,70}?)(?:\s+(?:Visão geral|Custos|Localização|Documentos)|$)", text)
        if mm:
            auctioneer = clean(mm.group(1))
        official = ""
        for a in detail.select("a[href]"):
            label = clean(a.get_text(" ", strip=True)).casefold()
            if "ver no site" in label or "site do leiloeiro" in label:
                official = urljoin(url, a.get("href", ""))
                break
        row = {c:"" for c in COLS}
        row.update({
            "ID_Registro": "HASTA|" + (code.group(1) if code else url) + "|" + event_date + "|" + money(card).replace(" ", ""),
            "Codigo_Imovel": code.group(1) if code else "",
            "Site_Origem": "Hasta",
            "Leiloeiro": auctioneer,
            "Tipo_Imovel": title.split(" - ")[0].split("#")[0],
            "Estado": uf,
            "Municipio": city,
            "Bairro": neighborhood,
            "Data_Encerramento": event_date,
            "Resultado": "Arrematado — valor informado na listagem Hasta",
            "Valor_Arrematacao": money(card),
            "Link_Anuncio": official or url,
            "Link_Resultado": url,
            "Fonte_Verificacao": "Hasta — catálogo público de imóveis vendidos",
            "Data_Verificacao": today,
            "Observacoes": "Valor de arrematação exibido explicitamente no cartão /vendidos. Conferir edital/fonte primária; data de praça extraída da ficha Hasta quando disponível. " + ("Fonte primária: " + official if official else "Link da fonte primária não identificado na ficha consultada.")
        })
        if event_date:
            parsed = pd.to_datetime(event_date, dayfirst=True, errors="coerce")
            if pd.notna(parsed) and parsed.year >= 2021 and parsed.year <= 2026:
                rows.append(row)
                included_by_year[parsed.year] = included_by_year.get(parsed.year, 0) + 1
            else:
                outside_period += 1
        else:
            missing_date += 1
        if n % 30 == 0:
            total = persist(rows)
            rows = []
            lote = (n // 30) - 1
            pausa_lote = PAUSAS_POR_LOTE[lote % len(PAUSAS_POR_LOTE)]
            print(f"Fichas detalhadas: {n}/{len(cards)}; total preservado: {total}. Pausa de lote: {pausa_lote}s.")
            if n % CHECKPOINT_EVERY == 0:
                publish_progress()
            time.sleep(pausa_lote)

    total = persist(rows)
    publish_progress()
    print(f"Fichas no catálogo: {len(cards)}")
    print(f"Fichas indisponíveis (404): {not_found}")
    print(f"Fichas sem data de praça identificável: {missing_date}")
    print(f"Fichas fora do período 2021–2026: {outside_period}")
    print(f"Novos registros incluídos por ano: {dict(sorted(included_by_year.items()))}")
    print(f"Registros Hasta históricos individualizados gravados/preservados: {total}")
    print("Distribuição por ano:")
    final = pd.read_csv(OUT, sep=";", dtype=str, encoding="utf-8-sig").fillna("") if OUT.exists() else pd.DataFrame()
    if not final.empty:
        print(pd.to_datetime(final["Data_Encerramento"], dayfirst=True, errors="coerce").dt.year.value_counts().sort_index().to_string())

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"COLETA HASTA NÃO CONCLUÍDA: {exc}")
        print("A consolidação das demais fontes seguirá sem apagar a base histórica existente.")
        raise
