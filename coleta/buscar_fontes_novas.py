#!/usr/bin/env python3
"""Busca programada de fontes novas de leiloes (ABIR TI).

Roda de madrugada, uma vez por semana, de forma educada:
- le SOMENTE o robots.txt de cada candidata e faz UMA requisicao leve
  a pagina inicial, com identificacao honesta no User-Agent;
- pausa irregular entre candidatas, timeout curto, para em 403/429
  sem insistir e sem contornar bloqueio/captcha;
- NAO coleta anuncios, NAO grava dados pessoais (LGPD);
- gera relatorio em relatorios/fontes-novas/AAAA-MM-DD.md para o
  Petercley aprovar ou nao cada candidata. Nenhuma fonte nova e
  ligada sem aprovacao dele.

Santander (bloqueio) e Hasta Publica (termos) ficam FORA da lista,
pausadas por decisao anterior: nao insistir.
"""
import random
import time
import urllib.error
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone, timedelta
from pathlib import Path

UA = "ABIR-TI-Leiloes/1.0 (pesquisa de fontes; contato: avnerabir@protonmail.com)"
BRT = timezone(timedelta(hours=-3))

# Candidatas da pesquisa de 15/12/2026 (FONTES-NOVAS.md), sem as pausadas.
CANDIDATAS = [
    ("Freitas Leiloeiro", "https://www.freitasleiloeiro.com.br"),
    ("Leilao VIP", "https://www.leilaovip.com.br"),
    ("Frazao Leiloes", "https://www.frazaoleiloes.com.br"),
    ("Comprei/PGFN", "https://comprei.pgfn.gov.br"),
    ("VendasGov Imoveis/SPU", "https://www.gov.br/gestao/pt-br/assuntos/patrimonio-da-uniao"),
    ("Leiloes Judiciais", "https://www.leiloesjudiciais.com.br"),
    ("BNB - Banco do Nordeste", "https://www.bnb.gov.br"),
]


def checar(nome, base):
    linha = {"fonte": nome, "url": base, "robots": "?", "home": "?", "obs": ""}
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(base.rstrip("/") + "/robots.txt")
    try:
        rp.read()
        linha["robots"] = "permite /" if rp.can_fetch(UA, base + "/") else "NAO permite /"
    except Exception as e:  # robots inacessivel nao e permissao
        linha["robots"] = f"inacessivel ({type(e).__name__})"
    req = urllib.request.Request(base + "/", headers={"User-Agent": UA}, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            linha["home"] = f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        linha["home"] = f"HTTP {e.code}"
        if e.code in (403, 429):
            linha["obs"] = "bloqueio/limite: nao insistir"
    except Exception as e:
        linha["home"] = f"erro ({type(e).__name__})"
    return linha


def main():
    agora = datetime.now(BRT)
    resultados = []
    for nome, base in CANDIDATAS:
        resultados.append(checar(nome, base))
        time.sleep(random.uniform(7, 23))  # pausa irregular, sem estressar
    pasta = Path("relatorios/fontes-novas")
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / f"{agora:%Y-%m-%d}.md"
    linhas = [
        f"# Fontes novas candidatas - {agora:%d/%m/%Y} (madrugada)",
        "",
        "Checagem leve (robots.txt + 1 requisicao a pagina inicial).",
        "Nada foi coletado. Nenhuma fonte entra sem aprovacao do Petercley.",
        "",
        "| Fonte | URL | robots.txt | Pagina inicial | Obs |",
        "|---|---|---|---|---|",
    ]
    for r in resultados:
        linhas.append(f"| {r['fonte']} | {r['url']} | {r['robots']} | {r['home']} | {r['obs']} |")
    linhas += [
        "",
        "Proximo passo: Petercley aprova quais candidatas merecem leitura",
        "completa de termos de uso antes de qualquer coletor.",
    ]
    arq.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"Relatorio gravado: {arq}")


if __name__ == "__main__":
    main()
