#!/usr/bin/env python3
"""Verifica os links dos anuncios da base ABIR TI e remove os inexistentes.

Regras de seguranca:
- Remove SOMENTE com evidencia clara: HTTP 404/410 ou marcador de anuncio
  encerrado/inexistente no corpo da pagina.
- Timeout, erro de rede, 403, 429 e 5xx NUNCA removem: ficam para a
  proxima rodada. Em 429/403 repetido, para de consultar aquele portal.
- Ritmo respeitoso: 1 requisicao por vez, pausa entre requisicoes.
- Backup da base antes de substituir; substituicao atomica.
- Sanidade: aborta sem substituir se a remocao aplicada passar de 30%
  da base. Remocao acima de 50% de UMA fonte nao aborta mais tudo:
  aquela fonte e preservada integralmente (nenhum item dela e removido),
  o relatorio lista o que seria removido para conferencia manual, e as
  demais fontes publicam normalmente. (Correcao 17/12/2026: a trava
  antiga abortava a verificacao inteira por causa da Mega Leiloes,
  24/27 itens, em 3 execucoes seguidas.)
- Portais conhecidos por bloquear robo (403) nem sao consultados:
  os itens ficam como indeterminados sem gastar requisicao nem tempo.
  Nao contornar bloqueio/captcha de nenhum portal.

Uso:
  python coleta/verificar_links.py                 # base inteira
  python coleta/verificar_links.py --amostra 20    # so relata, nao grava
  python coleta/verificar_links.py --urls arq.txt  # testa URLs soltas
"""
import argparse
import csv
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

PASTA = Path(__file__).resolve().parent
BASE = PASTA / "base_consolidada_com_caixa.csv"
RELATORIO = PASTA / "relatorio_verificacao.json"
PAUSA_SEGUNDOS = 2.0
TIMEOUT = 20
MAX_REMOCAO_TOTAL = 0.30
MAX_REMOCAO_FONTE = 0.50

# Portais que ja responderam 403 a robo e estao pausados (fontes.json):
# nao consultar de novo a cada rodada. Reavaliar so com caminho oficial.
PORTAIS_PAUSADOS = {
    "venda-imoveis.caixa.gov.br",
    "www.portalzuk.com.br",
    "d1lance.com.br",
}

MARCADORES_ENCERRADO = (
    "imóvel não encontrado", "imovel nao encontrado",
    "anúncio encerrado", "anuncio encerrado",
    "leilão encerrado", "leilao encerrado",
    "imóvel vendido", "imovel vendido",
    "não está mais disponível", "nao esta mais disponivel",
    "página não encontrada", "pagina nao encontrada",
)

UA = "ABIR-TI-VerificadorLinks/1.0 (contato: avnerabir@protonmail.com)"


def classificar(url):
    """Retorna (estado, detalhe): existe | inexistente | indeterminado."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            corpo = resp.read(200_000).decode("utf-8", "ignore").lower()
            if any(m in corpo for m in MARCADORES_ENCERRADO):
                return "inexistente", f"HTTP {resp.status} + marcador de encerrado"
            return "existe", f"HTTP {resp.status}"
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "inexistente", f"HTTP {e.code}"
        return "indeterminado", f"HTTP {e.code}"
    except Exception as e:  # timeout, DNS, TLS: nunca remove
        return "indeterminado", f"{type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--amostra", type=int, default=0,
                    help="verifica N links por fonte e so relata (nao grava)")
    ap.add_argument("--urls", help="arquivo com uma URL por linha (so relata)")
    args = ap.parse_args()

    if args.urls:
        urls = [l.strip() for l in Path(args.urls).read_text().splitlines() if l.strip()]
        for url in urls:
            estado, detalhe = classificar(url)
            print(f"{estado:14s} {detalhe:40s} {url}")
            time.sleep(PAUSA_SEGUNDOS)
        return 0

    with BASE.open(newline="", encoding="utf-8-sig") as f:
        leitor = csv.DictReader(f)
        colunas, linhas = leitor.fieldnames, list(leitor)

    antes = Counter((r.get("Site_Origem") or "?").strip() for r in linhas)
    alvos = linhas
    if args.amostra:
        por_fonte = Counter()
        alvos = []
        for r in linhas:
            fonte = (r.get("Site_Origem") or "?").strip()
            if por_fonte[fonte] < args.amostra:
                alvos.append(r)
                por_fonte[fonte] += 1

    resultados = {}
    bloqueados = set(PORTAIS_PAUSADOS)  # pausados conhecidos + 403/429 da rodada
    for i, r in enumerate(alvos, 1):
        url = (r.get("Link") or "").strip()
        if not url:
            continue
        host = urlparse(url).netloc
        if host in bloqueados:
            resultados[url] = ("indeterminado", "portal pausado nesta rodada")
            continue
        estado, detalhe = classificar(url)
        if "HTTP 403" in detalhe or "HTTP 429" in detalhe:
            bloqueados.add(host)
        resultados[url] = (estado, detalhe)
        if i % 200 == 0:
            print(f"{i}/{len(alvos)} verificados", flush=True)
        time.sleep(PAUSA_SEGUNDOS)

    candidatos = [r for r in alvos
                  if resultados.get((r.get("Link") or "").strip(), ("",))[0] == "inexistente"]
    cand_por_fonte = Counter((r.get("Site_Origem") or "?").strip() for r in candidatos)

    # Trava por fonte: fonte com remocao suspeita (>50%) e preservada
    # integralmente e relatada para conferencia manual; nao aborta o resto.
    fontes_suspeitas = {
        fonte for fonte, n in cand_por_fonte.items()
        if antes[fonte] and n > MAX_REMOCAO_FONTE * antes[fonte]
    }
    removidos = [r for r in candidatos
                 if (r.get("Site_Origem") or "?").strip() not in fontes_suspeitas]
    bloqueados_por_fonte = {}
    for r in candidatos:
        fonte = (r.get("Site_Origem") or "?").strip()
        if fonte in fontes_suspeitas:
            bloqueados_por_fonte.setdefault(fonte, []).append(
                (r.get("Link") or "").strip())
    rem_por_fonte = Counter((r.get("Site_Origem") or "?").strip() for r in removidos)

    relatorio = {
        "quando": datetime.now(timezone.utc).isoformat(),
        "modo": "amostra" if args.amostra else "completo",
        "verificados": len(resultados),
        "antes_por_fonte": dict(antes),
        "removidos_por_fonte": dict(rem_por_fonte),
        "remocao_bloqueada_por_fonte": {
            fonte: {"quantidade": len(urls), "urls": urls}
            for fonte, urls in bloqueados_por_fonte.items()
        },
        "indeterminados": sum(1 for e, _ in resultados.values() if e == "indeterminado"),
        "portais_pausados": sorted(bloqueados),
    }
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    if args.amostra:
        return 0

    for fonte in sorted(fontes_suspeitas):
        print(f"AVISO: remocao acima de 50% da fonte {fonte} "
              f"({cand_por_fonte[fonte]}/{antes[fonte]}); fonte preservada, "
              "itens listados no relatorio para conferencia manual.")

    # Sanidade total sobre a remocao que seria APLICADA
    if len(removidos) > MAX_REMOCAO_TOTAL * len(linhas):
        print("ABORTADO: remocao aplicada acima de 30% da base; base nao alterada.")
        RELATORIO.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        return 2

    if removidos:
        backup = BASE.with_suffix(f".bak-{datetime.now():%Y%m%d%H%M%S}.csv")
        shutil.copy2(BASE, backup)
        urls_remover = {(r.get("Link") or "").strip() for r in removidos}
        restantes = [r for r in linhas if (r.get("Link") or "").strip() not in urls_remover]
        tmp = BASE.with_suffix(".tmp.csv")
        with tmp.open("w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(f, fieldnames=colunas)
            escritor.writeheader()
            escritor.writerows(restantes)
        tmp.replace(BASE)
        relatorio["backup"] = backup.name
    else:
        restantes = linhas
        print("Nenhuma remocao aplicada nesta rodada.")

    relatorio["depois_por_fonte"] = dict(
        Counter((r.get("Site_Origem") or "?").strip() for r in restantes))
    RELATORIO.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    print(f"Base atualizada: {len(linhas)} -> {len(restantes)} "
          f"({len(removidos)} removidos).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
