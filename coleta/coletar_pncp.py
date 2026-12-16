#!/usr/bin/env python3
"""Coletor PNCP — leilões de imóveis de órgãos públicos (API pública).

Fonte: API pública de consulta do Portal Nacional de Contratações
Públicas (https://pncp.gov.br/api/consulta/v1), sem chave e sem login,
dado aberto oficial da Lei 14.133/2021. Busca as contratações
publicadas nos últimos N dias nas modalidades 1 (leilão eletrônico) e
13 (leilão presencial) e mantém só as cujo objeto indica imóvel
(termos fortes: imóvel, terreno, gleba, apartamento, prédio, galpão,
sala comercial, área urbana/rural, casa). Um registro por contratação
(o edital pode conter vários lotes — detalhe fica no link do PNCP).

Regras de segurança (política de coleta/fontes.json):
- 1 requisição por vez, pausa variável de 3–7s entre páginas;
- para na hora em HTTP 403/429, sem insistir e sem tocar a base;
- backup da base antes de gravar; escrita atômica via arquivo .tmp;
- substitui somente as linhas Site_Origem=PNCP, deduplicando pelo
  número de controle PNCP; as demais fontes ficam intactas;
- contratações com encerramento já passado são arquivadas em
  historico/base_leiloes_encerrados.csv (deduplicadas por ID) e saem
  da base ativa;
- sanidade: aborta se a nova contagem PNCP ativa passar de 10x a
  atual (quando já houver PNCP na base) — protege contra filtro
  quebrado inundando a base;
- nenhum dado pessoal: só órgão, objeto, valor estimado e datas
  públicas da contratação. Sem CPF/nome de devedor (não há na API).

Uso: python coleta/coletar_pncp.py [--dias 60] [--dry-run]
     [--base caminho] [--historico caminho] [--relatorio caminho]
"""
import argparse
import csv
import json
import random
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

PASTA = Path(__file__).resolve().parent
BASE_PADRAO = PASTA / "base_consolidada_com_caixa.csv"
HIST_PADRAO = PASTA.parent / "historico" / "base_leiloes_encerrados.csv"
REL_PADRAO = PASTA / "relatorio_pncp.json"
API = "https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao"
MODALIDADES = {1: "Leilão eletrônico (PNCP)", 13: "Leilão presencial (PNCP)"}
PAUSA_MIN_S, PAUSA_MAX_S = 3.0, 7.0
TAMANHO_PAGINA = 50
MAX_PAGINAS = 40  # teto de segurança por modalidade (~2.000 registros)

# Termos fortes de imóvel no objeto (sem acento, minúsculo).
TERMOS = [
    ("imovel", "Imóvel"), ("imoveis", "Imóvel"), ("terreno", "Terreno"),
    ("gleba", "Gleba"), ("apartamento", "Apartamento"),
    ("predio", "Prédio"), ("galpao", "Galpão"),
    ("sala comercial", "Sala comercial"), ("area urbana", "Área urbana"),
    ("area rural", "Área rural"), ("casa residencial", "Casa"),
    ("lote urbano", "Lote urbano"), ("lotes urbanos", "Lote urbano"),
]


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").strip().lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def tipo_do_objeto(objeto_norm):
    for termo, tipo in TERMOS:
        if re.search(r"\b" + re.escape(termo) + r"\b", objeto_norm):
            return tipo
    return None


def buscar_pagina(modalidade, ini, fim, pagina):
    url = (f"{API}?dataInicial={ini:%Y%m%d}&dataFinal={fim:%Y%m%d}"
           f"&codigoModalidadeContratacao={modalidade}"
           f"&pagina={pagina}&tamanhoPagina={TAMANHO_PAGINA}")
    req = urllib.request.Request(url, headers={
        "User-Agent": "ABIR-TI-coleta/1.0 (contato: avnerabir@protonmail.com)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=90) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        return json.load(r)


def coletar(dias):
    hoje = date.today()
    ini = hoje - timedelta(days=dias)
    registros, vistos = [], set()
    stats = {}
    for modalidade, nome in MODALIDADES.items():
        pagina, total_paginas, lidos = 1, 1, 0
        while pagina <= min(total_paginas, MAX_PAGINAS):
            try:
                resp = buscar_pagina(modalidade, ini, hoje, pagina)
            except urllib.error.HTTPError as e:
                # 403/429: parar na hora, sem insistir (política fontes.json)
                raise RuntimeError(
                    f"PNCP modalidade {modalidade} pagina {pagina}: "
                    f"HTTP {e.code} — coleta interrompida, base nao alterada")
            total_paginas = int(resp.get("totalPaginas") or 1)
            for item in resp.get("data") or []:
                lidos += 1
                controle = (item.get("numeroControlePNCP") or "").strip()
                if not controle or controle in vistos:
                    continue
                objeto = (item.get("objetoCompra") or "").strip()
                tipo = tipo_do_objeto(norm(objeto))
                if not tipo:
                    continue
                vistos.add(controle)
                registros.append(converter(item, nome, tipo))
            pagina += 1
            if pagina <= min(total_paginas, MAX_PAGINAS):
                time.sleep(random.uniform(PAUSA_MIN_S, PAUSA_MAX_S))
        stats[nome] = {"lidos": lidos, "paginas": total_paginas}
        time.sleep(random.uniform(PAUSA_MIN_S, PAUSA_MAX_S))
    return registros, stats


def converter(item, modalidade_nome, tipo):
    orgao = item.get("orgaoEntidade") or {}
    unidade = item.get("unidadeOrgao") or {}
    cnpj = re.sub(r"\D", "", orgao.get("cnpj") or "")
    ano = item.get("anoCompra") or ""
    seq = item.get("sequencialCompra") or ""
    link = (f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}"
            if cnpj and ano and seq else "")
    encerramento = (item.get("dataEncerramentoProposta") or "")[:10]
    valor = item.get("valorTotalEstimado")
    objeto = re.sub(r"\s+", " ", item.get("objetoCompra") or "").strip()
    return {
        "Site_Origem": "PNCP",
        "Modalidade": modalidade_nome,
        "Codigo_Imovel": (item.get("numeroControlePNCP") or "").strip(),
        "Codigo_Leilao": str(item.get("numeroCompra") or ""),
        "Tipo_Imovel": tipo,
        "Estado": (unidade.get("ufSigla") or "").strip(),
        "Municipio": (unidade.get("municipioNome") or "").strip().title(),
        "Endereco": objeto[:250],
        "Valor_Avaliacao": "" if valor is None else str(valor),
        "Data_Primeira_Praca": encerramento,
        "Lance_Inicial": "" if valor is None else str(valor),
        "Data_Lance_Inicial": encerramento,
        "Link": link,
        "Link_Relacao_Leilao": (item.get("linkSistemaOrigem") or "").strip(),
        "Situacao_Extracao": (
            f"PNCP API publica | {orgao.get('razaoSocial', '').strip()} | "
            f"{item.get('situacaoCompraNome', '').strip()}"),
        "Classificacao": "Valido",
        "Preco_Oferta": "" if valor is None else str(valor),
        "Data_Captura": date.today().isoformat(),
        "_encerramento": encerramento,
    }


def arquivar_encerrados(encerrados, caminho_hist):
    """Acrescenta encerrados ao histórico (dedup por ID_Registro)."""
    if not encerrados or not caminho_hist.exists():
        return 0
    with caminho_hist.open(newline="", encoding="utf-8-sig") as f:
        leitor = csv.DictReader(f, delimiter=";")
        colunas = leitor.fieldnames
        existentes = {r.get("ID_Registro") for r in leitor}
    novos = []
    for r in encerrados:
        id_reg = "PNCP-" + r["Codigo_Imovel"]
        if id_reg in existentes:
            continue
        novos.append({
            "ID_Registro": id_reg,
            "Codigo_Imovel": r["Codigo_Imovel"],
            "Codigo_Leilao": r["Codigo_Leilao"],
            "Site_Origem": "PNCP",
            "Modalidade": r["Modalidade"],
            "Tipo_Imovel": r["Tipo_Imovel"],
            "Estado": r["Estado"],
            "Municipio": r["Municipio"],
            "Endereco": r["Endereco"],
            "Data_Encerramento": r["_encerramento"],
            "Resultado": "Encerrado (prazo PNCP vencido; resultado nao confirmado)",
            "Valor_Avaliacao": r["Valor_Avaliacao"],
            "Link_Anuncio": r["Link"],
            "Fonte_Verificacao": "API publica PNCP",
            "Data_Verificacao": date.today().isoformat(),
            "Observacoes": r["Situacao_Extracao"],
        })
    if novos:
        with caminho_hist.open("a", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=colunas, delimiter=";")
            for r in novos:
                w.writerow({c: r.get(c, "") for c in colunas})
    return len(novos)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=60)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--base", default=str(BASE_PADRAO))
    ap.add_argument("--historico", default=str(HIST_PADRAO))
    ap.add_argument("--relatorio", default=str(REL_PADRAO))
    args = ap.parse_args()
    base, hist, rel = Path(args.base), Path(args.historico), Path(args.relatorio)

    try:
        coletados, stats = coletar(args.dias)
    except Exception as e:
        print(f"ABORTADO: {e}. Base nao alterada.")
        return 1

    hoje = date.today().isoformat()
    ativos = [r for r in coletados
              if not r["_encerramento"] or r["_encerramento"] >= hoje]
    encerrados = [r for r in coletados
                  if r["_encerramento"] and r["_encerramento"] < hoje]
    print(f"PNCP: {len(coletados)} imoveis no periodo | "
          f"{len(ativos)} ativos | {len(encerrados)} encerrados p/ arquivo")

    with base.open(newline="", encoding="utf-8-sig") as f:
        leitor = csv.DictReader(f)
        colunas = leitor.fieldnames
        atuais = list(leitor)
    pncp_atual = sum(1 for r in atuais if r.get("Site_Origem") == "PNCP")
    print(f"Base atual: {len(atuais)} (PNCP: {pncp_atual})")
    if pncp_atual and len(ativos) > 10 * pncp_atual:
        print("ABORTADO: variacao fora da faixa de sanidade. Base nao alterada.")
        return 1
    if args.dry_run:
        for r in ativos[:10]:
            print(" -", r["Codigo_Imovel"], r["Estado"], r["Municipio"],
                  r["Tipo_Imovel"], r["Valor_Avaliacao"], r["_encerramento"])
        print("dry-run: nada gravado.")
        return 0

    shutil.copy2(base, base.with_suffix(".csv.bak_antes_pncp"))
    arquivados = arquivar_encerrados(encerrados, hist)
    restantes = [r for r in atuais if r.get("Site_Origem") != "PNCP"]
    tmp = base.with_name(base.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=colunas)
        w.writeheader()
        for r in restantes:
            w.writerow({c: r.get(c, "") for c in colunas})
        for r in ativos:
            w.writerow({c: r.get(c, "") for c in colunas})
    tmp.replace(base)
    relatorio = {
        "fonte": "PNCP (API publica)",
        "data_coleta": hoje,
        "janela_dias": args.dias,
        "modalidades": stats,
        "imoveis_no_periodo": len(coletados),
        "ativos_na_base": len(ativos),
        "encerrados_arquivados_novos": arquivados,
        "base_antes": len(atuais),
        "base_depois": len(restantes) + len(ativos),
        "pncp_antes": pncp_atual,
    }
    rel.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"Base atualizada: {relatorio['base_depois']} imoveis "
          f"({len(ativos)} PNCP ativos, {arquivados} encerrados arquivados).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
