#!/usr/bin/env python3
"""Coletor da Caixa via lista oficial aberta (CSV por UF).

A Caixa publica a "Lista completa de imóveis" em
https://venda-imoveis.caixa.gov.br/sistema/download-lista.asp
e o arquivo de cada UF fica em
https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_{UF}.csv
(sem login; é o download que o próprio site oferece ao público).

Este script baixa os CSVs das 27 UFs, converte para o formato da base
consolidada (35 colunas) e substitui SOMENTE as linhas Site_Origem=Caixa
da base, mantendo as demais fontes. Regras de segurança:
- backup da base antes de substituir;
- se qualquer UF falhar (403/captcha/timeout), aborta sem gravar nada
  (nunca apaga imóvel por erro temporário);
- sanidade: aborta se a nova contagem Caixa cair mais de 30% ou
  passar de 3x a atual;
- pausa entre requisições; para na hora em 403/429 (política fontes.json).

Uso: python coleta/coletar_caixa.py [--ufs AC,SP] [--dry-run]

Importacao manual assistida (quando o download automatico recebe
403, como no teste do GitHub Actions em 15/12/2026 — nao insistir
nem contornar): baixar os CSVs oficiais pelo navegador em
https://venda-imoveis.caixa.gov.br/sistema/download-lista.asp
("Lista completa de imoveis", um arquivo por UF), salvar numa pasta
e rodar:
  python coleta/coletar_caixa.py --pasta-local pasta_dos_csvs
Aceita nomes Lista_imoveis_{UF}.csv ou qualquer .csv com a UF no
nome. Exige as 27 UFs (ou as listadas em --ufs); faltando alguma,
aborta sem tocar a base. Mesma sanidade/backup do modo automatico.
"""
import argparse
import csv
import io
import random
import re
import shutil
import sys
import time
import unicodedata
import urllib.request
from datetime import date
from pathlib import Path

PASTA = Path(__file__).resolve().parent
BASE = PASTA / "base_consolidada_com_caixa.csv"
URL = "https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_{uf}.csv"
UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()
PAUSA_MIN_S, PAUSA_MAX_S = 2.0, 6.0  # intervalo variavel entre UFs


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").strip().lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def baixar(uf):
    req = urllib.request.Request(URL.format(uf=uf), headers={
        "User-Agent": "Mozilla/5.0 (ABIR TI - lista oficial Caixa)",
        "Accept": "text/csv,*/*",
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 200:
            raise RuntimeError(f"{uf}: HTTP {r.status}")
        bruto = r.read()
    texto = bruto.decode("latin-1", errors="replace")
    if "<html" in texto[:500].lower():
        raise RuntimeError(f"{uf}: resposta HTML (bloqueio/captcha), nao CSV")
    return texto


def parsear(texto, uf):
    linhas = texto.splitlines()
    cab = next((i for i, l in enumerate(linhas)
                if "imovel" in norm(l) and ";" in l and "preco" in norm(l)), None)
    if cab is None:
        raise RuntimeError(f"{uf}: cabecalho do CSV nao encontrado")
    leitor = csv.DictReader(io.StringIO("\n".join(linhas[cab:])), delimiter=";")
    campos = {norm(c): c for c in (leitor.fieldnames or [])}

    def pegar(reg, *nomes):
        for n in nomes:
            c = campos.get(norm(n))
            if c and (reg.get(c) or "").strip():
                return reg[c].strip()
        return ""

    hoje = date.today().isoformat()
    saida = []
    for reg in leitor:
        codigo = re.sub(r"\D", "", pegar(reg, "N° do imóvel", "Numero do imovel", "Nº do imóvel"))
        if not codigo:
            continue
        descricao = pegar(reg, "Descrição", "Descricao")
        tipo = descricao.split(",")[0].split(" ")[0].strip().title() if descricao else ""
        link = pegar(reg, "Link de acesso", "Link")
        if not link:
            link = ("https://venda-imoveis.caixa.gov.br/sistema/"
                    f"detalhe-imovel.asp?hdnimovel={codigo}")
        saida.append({
            "Site_Origem": "Caixa",
            "Modalidade": pegar(reg, "Modalidade de venda", "Modalidade"),
            "Codigo_Imovel": codigo,
            "Tipo_Imovel": tipo,
            "Estado": pegar(reg, "UF") or uf,
            "Municipio": pegar(reg, "Cidade", "Município").title(),
            "Bairro": pegar(reg, "Bairro").title(),
            "Endereco": pegar(reg, "Endereço", "Endereco"),
            "Valor_Avaliacao": pegar(reg, "Valor de avaliação", "Valor de avaliacao"),
            "Link": link,
            "Situacao_Extracao": "Lista oficial Caixa (CSV por UF)",
            "Classificacao": "Valido",
            "Preco_Oferta": pegar(reg, "Preço", "Preco"),
            "Desconto_Percentual": pegar(reg, "Desconto"),
            "Financiamento": pegar(reg, "Aceita financiamento", "Financiamento"),
            "Data_Captura": hoje,
        })
    return saida


def ler_local(pasta, uf):
    """Importacao assistida: le o CSV oficial ja baixado pelo navegador."""
    candidatos = sorted(Path(pasta).glob("*.csv"))
    arquivo = next((p for p in candidatos
                    if uf.lower() in p.name.lower()), None)
    if arquivo is None:
        raise RuntimeError(f"arquivo da UF {uf} nao encontrado em {pasta}")
    bruto = arquivo.read_bytes()
    for cod in ("utf-8-sig", "latin-1"):
        try:
            texto = bruto.decode(cod)
            break
        except UnicodeDecodeError:
            continue
    if "<html" in texto[:500].lower():
        raise RuntimeError(f"{arquivo.name}: conteudo HTML, nao CSV oficial")
    return texto


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ufs", default=",".join(UFS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pasta-local", default=None,
                    help="pasta com os CSVs oficiais baixados pelo "
                         "navegador (importacao manual assistida)")
    ap.add_argument("--base", default=str(BASE))
    args = ap.parse_args()
    ufs = [u.strip().upper() for u in args.ufs.split(",") if u.strip()]
    base = Path(args.base)

    novos = []
    for uf in ufs:
        try:
            texto = (ler_local(args.pasta_local, uf) if args.pasta_local
                     else baixar(uf))
            regs = parsear(texto, uf)
        except Exception as e:  # qualquer falha: aborta sem tocar a base
            print(f"ABORTADO em {uf}: {e}. Base nao alterada.")
            return 1
        print(f"{uf}: {len(regs)} imoveis")
        novos.extend(regs)
        if not args.pasta_local:
            time.sleep(random.uniform(PAUSA_MIN_S, PAUSA_MAX_S))

    with base.open(newline="", encoding="utf-8-sig") as f:
        leitor = csv.DictReader(f)
        colunas = leitor.fieldnames
        atuais = list(leitor)
    caixa_atual = sum(1 for r in atuais if r.get("Site_Origem") == "Caixa")
    print(f"Caixa atual: {caixa_atual} | Caixa nova: {len(novos)}")
    if caixa_atual and not (0.7 * caixa_atual <= len(novos) <= 3 * caixa_atual):
        print("ABORTADO: variacao fora da faixa de sanidade. Base nao alterada.")
        return 1
    if args.dry_run:
        print("dry-run: nada gravado.")
        return 0

    shutil.copy2(base, base.with_suffix(".csv.bak_antes_caixa"))
    restantes = [r for r in atuais if r.get("Site_Origem") != "Caixa"]
    tmp = base.with_name(base.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=colunas)
        w.writeheader()
        for r in restantes:
            w.writerow({c: r.get(c, "") for c in colunas})
        for r in novos:
            w.writerow({c: r.get(c, "") for c in colunas})
    tmp.replace(BASE)
    print(f"Base atualizada: {len(restantes) + len(novos)} imoveis "
          f"({len(novos)} Caixa + {len(restantes)} outras fontes).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
