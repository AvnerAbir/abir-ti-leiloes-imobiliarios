#!/usr/bin/env python3
"""Integra registros dos coletores novos na base ABIR (CSV 35 colunas).

Uso no repo publicado:
  python3 -m coletores.pesquisar_novos --saida novos.json
  python3 -m coletores.integrar_base novos.json coleta/base_consolidada_com_caixa.csv
  python3 -m coletores.integrar_base novos.json coleta/base_consolidada_com_caixa.csv \
      --aplicar --saida coleta/base_nova.csv   # nunca sobrescreve a entrada

Dedup contra a base existente por: (fonte exibida + Codigo_Imovel),
Link exato e matricula(só dígitos)+UF. Duplicado não entra de novo e
nada é apagado. Saída sempre nas 35 colunas históricas (status é
derivado em runtime pelo app; colunas extras da base marcada são
descartadas na saída para não quebrar integrar_lance.py).
"""
import argparse, csv, json, re, sys

COLUNAS_BASE = ["Site_Origem","Modalidade","Codigo_Imovel","Codigo_Leilao",
 "Numero_Lote","Tipo_Imovel","Estado","Municipio","Bairro","Endereco",
 "Area_Terreno","Area_Construida","Valor_Avaliacao","Data_Primeira_Praca",
 "Valor_Primeira_Praca","Data_Segunda_Praca","Valor_Segunda_Praca",
 "Lance_Inicial","Data_Lance_Inicial","Incremento","Matricula","Processo",
 "Ocupacao","Link","Link_Relacao_Leilao","Situacao_Extracao","Classificacao",
 "Preco_Oferta","Desconto_Percentual","Financiamento","Area_Privativa",
 "Quartos","Vagas","URL_API","Data_Captura","Status_Leilao","Motivo","Data_Deteccao"]

FONTE_EXIBIDA = {
 "leilojus_tjdft": ("LeiloJus/TJDFT", "Judicial"),
 "vecchi_leiloes": ("Vecchi Leilões", ""),
 "terracap": ("Terracap", "Licitação Aberta"),
 "alfa_leiloes": ("Alfa Leilões", ""),
 "globo_leiloes": ("Globo Leilões", ""),
 "freitas": ("Freitas Leiloeiro", ""),
 "parque_leiloes": ("Parque dos Leilões", ""),
 "mega": ("Mega Leilões", ""),
 "sold_superbid": ("Sold/Superbid", ""),
}

def _brl(v):
    if v in (None, ""): return ""
    return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def _data_br(iso):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?", iso or "")
    if not m: return iso or ""
    d = f"{m.group(3)}/{m.group(2)}/{m.group(1)[2:]}"
    return d + (f" às {m.group(4)}h{m.group(5)}" if m.group(4) else "")

def converter(r):
    exibida, modalidade = FONTE_EXIBIDA.get(r.get("fonte",""), (r.get("fonte",""), ""))
    linha = {c: "" for c in COLUNAS_BASE}
    linha.update({
        "Site_Origem": exibida, "Modalidade": modalidade,
        "Codigo_Imovel": str(r.get("lote_id") or ""),
        "Estado": (r.get("uf") or "").upper(), "Municipio": r.get("cidade") or "",
        "Endereco": r.get("endereco") or r.get("titulo") or "",
        "Valor_Avaliacao": _brl(r.get("avaliacao")),
        "Data_Primeira_Praca": _data_br(r.get("data_1a")),
        "Valor_Primeira_Praca": _brl(r.get("lance_minimo_1a")),
        "Data_Segunda_Praca": _data_br(r.get("data_2a")),
        "Valor_Segunda_Praca": _brl(r.get("lance_minimo_2a")),
        "Lance_Inicial": _brl(r.get("lance_minimo")),
        "Matricula": re.sub(r"\D", "", str(r.get("matricula") or "")),
        "Link": r.get("url_lote") or "",
        "Link_Relacao_Leilao": r.get("url_edital") or "",
        "Situacao_Extracao": "OK",
        "Classificacao": "Valido" if (r.get("url_lote") and r.get("lote_id")) else "Parcial",
        "Data_Captura": (r.get("coletado_em") or "")[:10],
    })
    return linha

def _chaves(linha):
    m = re.match(r"\s*([\d.]+)", linha.get("Matricula") or "")
    mat = re.sub(r"\D", "", m.group(1)) if m else ""
    chaves = set()
    if linha.get("Codigo_Imovel"):
        chaves.add(("fonte_codigo", linha.get("Site_Origem",""), linha["Codigo_Imovel"]))
    if linha.get("Link"):
        chaves.add(("link", linha["Link"]))
    if mat:  # matrícula vazia nunca casa com outra vazia
        chaves.add(("matricula_uf", mat, (linha.get("Estado") or "").upper()))
    return chaves

def integrar(base, novos):
    """base: list[dict] (35+ colunas). novos: registros schema coletor.
    Devolve (base35+novos_unicos, relatorio). Nada é removido."""
    saida = [{c: (l.get(c) or "") for c in COLUNAS_BASE} for l in base]
    vistas = set()
    for l in saida:
        vistas |= _chaves(l)
    rel = {"base_antes": len(saida), "recebidos": len(novos),
           "novos": 0, "duplicados": 0, "por_fonte": {}}
    for r in novos:
        linha = converter(r)
        chaves = _chaves(linha)
        fonte = linha["Site_Origem"]
        rel["por_fonte"].setdefault(fonte, {"novos": 0, "duplicados": 0})
        if chaves & vistas:
            rel["duplicados"] += 1; rel["por_fonte"][fonte]["duplicados"] += 1
            continue
        vistas |= chaves; saida.append(linha)
        rel["novos"] += 1; rel["por_fonte"][fonte]["novos"] += 1
    rel["base_depois"] = len(saida)
    return saida, rel

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("novos_json"); p.add_argument("base_csv")
    p.add_argument("--aplicar", action="store_true"); p.add_argument("--saida")
    a = p.parse_args(argv)
    with open(a.novos_json, encoding="utf-8") as f: novos = json.load(f)
    with open(a.base_csv, encoding="utf-8-sig", newline="") as f:
        base = list(csv.DictReader(f))
    saida, rel = integrar(base, novos)
    print(json.dumps(rel, ensure_ascii=False, indent=2))
    if a.aplicar:
        if not a.saida or a.saida == a.base_csv:
            print("ERRO: --aplicar exige --saida diferente da base de entrada", file=sys.stderr)
            return 2
        with open(a.saida, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUNAS_BASE); w.writeheader(); w.writerows(saida)
        print(f"Gravado: {a.saida} ({len(saida)} registros, {len(COLUNAS_BASE)} colunas)")
    else:
        print("Dry-run: nada gravado. Use --aplicar --saida <novo.csv> após conferir.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
