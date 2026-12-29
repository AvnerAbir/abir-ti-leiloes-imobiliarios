#!/usr/bin/env python3
"""Parsers puros: recebem HTML/texto já coletado, devolvem registros ABIR.

Nenhum parser faz rede. Estruturas conforme FONTES-LEILOEIROS.md
(29/12/2026) + 1 página pública conferida por fonte quando possível:
Parque (cards status/data/título), Mega /imoveis (texto SEO sem lotes no
HTML servido -> []), Sold /oferta/{id} (endereço, matrícula, preço
JSON-LD). Freitas não abriu na leitura de texto: parser segue a estrutura
documentada (lotes numerados, 1ª/2ª praça, RETIRADO) e só fixture.
"""
from __future__ import annotations

import html as _html
import json
import re
from urllib.parse import parse_qs, urljoin, urlparse

try:
    from .nucleo import aplicar_status, normalizar_texto, novo_registro, parse_valor_brl
except ImportError:  # pragma: no cover
    from nucleo import aplicar_status, normalizar_texto, novo_registro, parse_valor_brl

UFS = set("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())
_DATA = r"(\d{1,2}/\d{1,2}/\d{2,4}(?:\s*(?:às|as|-)?\s*\d{1,2}:\d{2})?|\d{1,2}\s+(?:de\s+)?[a-zç]{3}[a-zç]*\.?\s+(?:de\s+)?\d{4}(?:,?\s*\d{1,2}:\d{2})?)"
_VALOR = r"R\$\s*([\d.]+,\d{2}|[\d.]+)"


def texto_limpo(html_ou_texto):
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html_ou_texto or "")
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6]|section|article)>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = _html.unescape(t)
    linhas = [re.sub(r"\s+", " ", l).strip() for l in t.splitlines()]
    return "\n".join(l for l in linhas if l)


def _ancoras(html_bruto):
    return [(m.group(1), texto_limpo(m.group(2)), m.start(), m.end())
            for m in re.finditer(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                                 html_bruto or "")]


def _rotulo(texto, rotulos):
    for rot in rotulos:
        m = re.search(rf"(?im)^{re.escape(rot)}\s*[:\-]\s*(.+)$", texto)
        if m:
            return m.group(1).strip(" ;")
    return ""


# Cidades compostas frequentes (capitais + DF/GO): sem isto, título em
# caixa alta ("...CASA GUARA/DF", "...GARAGEM SÃO PAULO/SP") não separa
# onde começa o nome da cidade.
_CIDADES = sorted([
    "São Paulo", "Rio de Janeiro", "Belo Horizonte", "Porto Alegre",
    "Campo Grande", "João Pessoa", "Boa Vista", "Rio Branco", "Porto Velho",
    "Aparecida de Goiânia", "Águas Lindas de Goiás", "Valparaíso de Goiás",
    "Santo Antônio do Descoberto", "Senador Canedo", "Novo Gama",
    "Cidade Ocidental", "São José dos Campos", "São Bernardo do Campo",
    "Santo André", "Brasília", "Goiânia", "Guará", "Gama", "Ceilândia",
    "Taguatinga", "Planaltina", "Anápolis", "Trindade", "Formosa",
    "Luziânia", "Itumbiara", "Rio Verde", "Águas Claras", "Samambaia",
], key=len, reverse=True)


def _cidade_uf(texto):
    for m in re.finditer(r"([A-Za-zÀ-ú' ]{2,60}?)\s*[/\-]\s*([A-Z]{2})\b",
                         texto or ""):
        if m.group(2) not in UFS:
            continue
        prefixo = re.sub(r"\s+", " ", m.group(1)).strip(" -")
        norm = normalizar_texto(prefixo)
        for cidade in _CIDADES:
            if norm == normalizar_texto(cidade) or \
                    norm.endswith(" " + normalizar_texto(cidade)):
                return cidade, m.group(2)
        # último trecho após separador ("..., Planaltina - GO", "em X/UF")
        trecho = re.split(r"(?i)[-–,]\s*|\bem\s+", prefixo)[-1].strip()
        palavras = trecho.split()
        if not palavras:
            continue
        if trecho.isupper() and len(palavras) > 1:
            palavras = palavras[-1:]  # caixa alta: só a última palavra é segura
        cidade = " ".join(palavras[-4:])
        return (cidade.title() if cidade.isupper() else cidade), m.group(2)
    return "", ""


def _praca(texto, numero):
    """(data, valor) da 1ª/2ª praça no trecho, em qualquer ordem."""
    rot = r"(?:1ª|1a|primeira)" if numero == 1 else r"(?:2ª|2a|segunda)"
    m = re.search(rf"(?is){rot}\s*pra[çc]a(.{{0,220}})", texto or "")
    if not m:
        return "", None
    trecho = re.split(r"(?i)(?:1ª|2ª|1a|2a|primeira|segunda)\s*pra[çc]a",
                      m.group(1))[0]
    d = re.search(_DATA, trecho)
    v = re.search(_VALOR, trecho)
    return (d.group(1) if d else ""), (parse_valor_brl(v.group(1)) if v else None)


def _valor_rotulo(texto, rotulos):
    for rot in rotulos:
        m = re.search(rf"(?is){rot}.{{0,60}}?{_VALOR}", texto or "")
        if m:
            return parse_valor_brl(m.group(1))
    return None


def _data_rotulo(texto, rotulos):
    for rot in rotulos:
        m = re.search(rf"(?is){rot}.{{0,60}}?{_DATA}", texto or "")
        if m:
            return m.group(1)
    return ""


# ---------------------------------------------------------------- Freitas
def parse_freitas_lotes(html_bruto, url_base, coletado_em=None, hoje=None):
    """Página /Leiloes/Lotes?leilaoId={id}: lotes numerados c/ 1ª/2ª praça."""
    texto = texto_limpo(html_bruto)
    leilao_id = (parse_qs(urlparse(url_base).query).get("leilaoId") or [""])[0]
    leiloeiro = _rotulo(texto, ["Leiloeiro", "Leiloeiro Oficial"])
    comitente = _rotulo(texto, ["Comitente", "Vendedor", "Banco"])
    edital = next((urljoin(url_base, h) for h, *_ in _ancoras(html_bruto)
                   if "edital" in h.lower() or h.lower().endswith(".pdf")), "")
    partes = re.split(r"(?i)\blote\s*(?:n[ºo°.]?\s*)?(\d{1,4})\b", html_bruto or "")
    registros = []
    for i in range(1, len(partes) - 1, 2):
        num, chunk_html = partes[i], partes[i + 1]
        chunk = texto_limpo(chunk_html)
        if not re.search(r"(?i)pra[çc]a|R\$|retirado", chunk):
            continue
        d1, v1 = _praca(chunk, 1)
        d2, v2 = _praca(chunk, 2)
        linhas = [l for l in chunk.splitlines()
                  if len(l) > 8 and not re.search(r"(?i)pra[çc]a|R\$|retirado|suspenso", l)]
        titulo = linhas[0] if linhas else f"Lote {int(num):03d}"
        endereco = _rotulo(chunk, ["Endereço", "Endereco", "Localização", "Local"])
        if not endereco:
            endereco = next((l for l in linhas[1:]
                             if re.search(r"(?i)\b(rua|av\.|avenida|estrada|alameda|quadra|rodovia)\b", l)), "")
        cidade, uf = _cidade_uf(endereco or chunk)
        url_lote = next((urljoin(url_base, h) for h, *_ in _ancoras(chunk_html)
                         if re.search(r"(?i)lote|detalhe", h)), url_base)
        status_fonte = ("retirado" if re.search(r"(?i)\bretirado\b", chunk)
                        else "suspenso" if re.search(r"(?i)\bsuspenso\b", chunk) else "")
        registros.append(novo_registro(
            "freitas", f"{leilao_id}-{int(num):03d}" if leilao_id else f"{int(num):03d}",
            url_lote, coletado_em, url_edital=edital, leiloeiro=leiloeiro,
            comitente=comitente, titulo=titulo, endereco=endereco,
            cidade=cidade, uf=uf,
            avaliacao=_valor_rotulo(chunk, [r"avalia[çc][ãa]o"]),
            lance_minimo_1a=v1, lance_minimo_2a=v2, data_1a=d1, data_2a=d2,
            matricula=(_rotulo(chunk, ["Matrícula", "Matricula"]) or ""),
            status_fonte=status_fonte))
    return aplicar_status(registros, hoje=hoje)


# ------------------------------------------------------- Parque dos Leilões
_NAO_IMOVEL = ("veiculo", "veiculos", "equipamento", "embarcacao", "moto",
               "caminhao", "onibus", "maquina", "trator")
_IMOVEL = ("imovel", "imoveis", "apto", "apartamento", "casa", "loja",
           "terreno", "sala", "galpao", "predio", "chacara", "sitio")


def parse_parque_leiloes(html_bruto, url_base, coletado_em=None, hoje=None):
    """Cards /leiloes: status + data/hora + título; link /leilao/{id}.

    Sem link exato do leilão o card é descartado (nunca link genérico);
    veículos/equipamentos/embaixada fora — só imóvel."""
    ancoras = _ancoras(html_bruto)
    registros, vistos = [], set()
    for idx, (href, txt, ini, fim) in enumerate(ancoras):
        m = re.search(r"/leilao(?:es)?/(\d+)", href)
        if not m or m.group(1) in vistos:
            continue
        prox = ancoras[idx + 1][2] if idx + 1 < len(ancoras) else ini + 2000
        chunk = texto_limpo((html_bruto or "")[ini:min(prox, ini + 2000)])
        if txt and len(txt) > len(chunk):
            chunk = txt + "\n" + chunk
        norm = normalizar_texto(chunk)
        if any(p in norm for p in _NAO_IMOVEL) and not any(p in norm for p in _IMOVEL):
            continue
        if not any(p in norm for p in _IMOVEL):
            continue
        vistos.add(m.group(1))
        status_fonte = next((s for s in ("aberto", "encerrado", "suspenso")
                             if re.search(rf"(?i)\b{s}\b", chunk)), "")
        d = re.search(_DATA, chunk)
        data_card = d.group(1) if d else ""
        linhas = [l for l in chunk.splitlines() if len(l) > 10
                  and not re.fullmatch(r"(?i)(aberto|encerrado|suspenso)", l)
                  and not re.search(_DATA, l)]
        titulo = max(linhas, key=len) if linhas else ""
        cidade, uf = _cidade_uf(titulo)
        comitente = ""
        if " - " in titulo and re.search(r"(?i)banco|brb|financeira", titulo.split(" - ")[0]):
            comitente = titulo.split(" - ")[0].strip()
        edital = next((urljoin(url_base, h) for h, *_ in _ancoras(
            (html_bruto or "")[ini:min(prox, ini + 2000)]) if "edital" in h.lower()),
            urljoin(url_base, f"/leilao/{m.group(1)}/edital"))
        registros.append(novo_registro(
            "parque_dos_leiloes", m.group(1), urljoin(url_base, href), coletado_em,
            url_edital=edital, leiloeiro="Parque dos Leilões", comitente=comitente,
            titulo=titulo, cidade=cidade, uf=uf or "DF",
            avaliacao=_valor_rotulo(chunk, [r"avalia[çc][ãa]o"]),
            lance_minimo=_valor_rotulo(chunk, [r"lance\s*m[íi]nimo", r"lance\s*inicial"]),
            data_1a="" if "2ª" in titulo or "2a" in normalizar_texto(titulo) else data_card,
            data_2a=data_card if ("2ª" in titulo or "2a praca" in normalizar_texto(titulo)) else "",
            status_fonte="" if status_fonte == "aberto" else status_fonte))
    return aplicar_status(registros, hoje=hoje)


# ------------------------------------------------------------------- Mega
def parse_mega_imoveis(html_bruto, url_base, coletado_em=None, hoje=None):
    """Listagem /imoveis: só imóvel (filtro anti-veículo/máquina).

    Página SEO sem lotes (como o /imoveis servido em 29/12) devolve [] —
    nunca inventa lote a partir de texto institucional."""
    ancoras = _ancoras(html_bruto)
    registros, vistos = [], set()
    for idx, (href, txt, ini, fim) in enumerate(ancoras):
        path = urlparse(urljoin(url_base, href)).path.rstrip("/")
        if path in ("", "/imoveis", "/imoveis/casas", "/imoveis/apartamentos") \
                or "/ajuda" in path or path.endswith((".pdf", ".jpg", ".png")):
            continue
        prox = ancoras[idx + 1][2] if idx + 1 < len(ancoras) else ini + 1500
        chunk = texto_limpo((html_bruto or "")[ini:min(prox, ini + 1500)])
        alvo = normalizar_texto(path.replace("-", " ") + " " + txt + " " + chunk[:300])
        if any(p in alvo for p in _NAO_IMOVEL):
            continue
        if not any(p in alvo for p in _IMOVEL):
            continue
        cod = re.search(r"\b([A-Z]\d{4,})\b", txt + " " + chunk) or \
            re.search(r"([a-z]\d{4,})", path)
        lote_id = cod.group(1).upper() if cod else path.rsplit("/", 1)[-1]
        if lote_id in vistos:
            continue
        vistos.add(lote_id)
        cidade, uf = _cidade_uf(chunk)
        if not uf:
            ms = re.search(r"-em-([a-z-]+)-([a-z]{2})(?:/|$)", path)
            if ms and ms.group(2).upper() in UFS:
                cidade, uf = ms.group(1).replace("-", " ").title(), ms.group(2).upper()
        titulo = txt if len(txt) > 10 else next(
            (l for l in chunk.splitlines() if len(l) > 10), path.rsplit("/", 1)[-1])
        d1, v1 = _praca(chunk, 1)
        d2, v2 = _praca(chunk, 2)
        registros.append(novo_registro(
            "mega_leiloes", lote_id, urljoin(url_base, href), coletado_em,
            leiloeiro="Mega Leilões", titulo=titulo, cidade=cidade, uf=uf,
            endereco=_rotulo(chunk, ["Endereço", "Endereco", "Localização"]),
            avaliacao=_valor_rotulo(chunk, [r"avalia[çc][ãa]o"]),
            lance_minimo_1a=v1, lance_minimo_2a=v2,
            lance_minimo=_valor_rotulo(chunk, [r"lance\s*m[íi]nimo",
                                               r"lance\s*inicial", r"valor"]),
            data_1a=d1 or _data_rotulo(chunk, [r"encerramento", r"data"]),
            data_2a=d2,
            matricula=_rotulo(chunk, ["Matrícula", "Matricula"]),
            status_fonte="retirado" if re.search(r"(?i)\bretirado\b", chunk) else ""))
    return aplicar_status(registros, hoje=hoje)


# ------------------------------------------------------------- Sold/Superbid
def parse_sold_oferta(html_bruto, url_base, coletado_em=None, hoje=None):
    """Página /oferta/{id} (ou slug-id): 1 registro; preço do JSON-LD
    Product.offers quando presente, senão rótulo de valor no texto."""
    m = re.search(r"/oferta/(?:[^/?#]*-)?(\d+)", url_base or "")
    texto = texto_limpo(html_bruto)
    titulo, preco = "", None
    for bloco in re.findall(r'(?is)<script[^>]+ld\+json[^>]*>(.*?)</script>',
                            html_bruto or ""):
        try:
            dados = json.loads(bloco)
        except (ValueError, TypeError):
            continue
        itens = dados if isinstance(dados, list) else [dados]
        for it in itens:
            if isinstance(it, dict) and it.get("@type") == "Product":
                titulo = it.get("name") or titulo
                oferta = it.get("offers") or {}
                if isinstance(oferta, list):
                    oferta = oferta[0] if oferta else {}
                preco = parse_valor_brl(oferta.get("price"))
    if not titulo:
        mh = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", html_bruto or "")
        titulo = texto_limpo(mh.group(1)) if mh else (
            texto.splitlines()[0] if texto else "")
    if not m or not titulo:
        return []
    if preco is None:
        mv = re.search(r"(?i)price[:\s]*([\d.]+(?:,\d{2})?)", texto)
        preco = parse_valor_brl(mv.group(1)) if mv else _valor_rotulo(
            texto, [r"lance\s*m[íi]nimo", r"valor\s*m[íi]nimo", r"pre[çc]o"])
    endereco = _rotulo(texto, ["Endereço Completo", "Endereço", "Endereco"])
    cidade, uf = _cidade_uf(endereco) or ("", "")
    if not uf:
        cidade, uf = _cidade_uf(titulo)
    encerrado = bool(re.search(r"(?i)soldout|encerrad[oa]|retirado", texto))
    registro = novo_registro(
        "sold_superbid", m.group(1), url_base, coletado_em,
        url_edital=next((urljoin(url_base, h) for h, *_ in _ancoras(html_bruto)
                         if "edital" in h.lower() or h.lower().endswith(".pdf")), ""),
        leiloeiro=_rotulo(texto, ["Leiloeiro"]) or "Superbid (loja SOLD)",
        comitente=_rotulo(texto, ["Vendedor", "Comitente", "Vendedora"]),
        titulo=titulo, endereco=endereco, cidade=cidade, uf=uf,
        avaliacao=_valor_rotulo(texto, [r"avalia[çc][ãa]o"]),
        lance_minimo=preco,
        data_1a=_data_rotulo(texto, [r"encerramento", r"encerra\s*em",
                                     r"data\s*do\s*leil[ãa]o"]),
        matricula=_rotulo(texto, ["Matrícula", "Matricula"]),
        status_fonte="encerrado" if encerrado else "")
    return aplicar_status([registro], hoje=hoje)

# ---------------------------------------------------------- Novos P0 29/12
def _titulo_html(html_bruto, texto):
    m=re.search(r'(?is)<h1[^>]*>(.*?)</h1>',html_bruto or '')
    if m: return texto_limpo(m.group(1)).splitlines()[0]
    m=re.search(r'(?is)<title[^>]*>(.*?)</title>',html_bruto or '')
    if m: return texto_limpo(m.group(1)).split('|')[0].strip()
    return texto.splitlines()[0] if texto else ''

def _matricula(texto):
    m=re.search(r'(?i)matr[íi]cula(?:\s*n[ºo°.]*)?\s*[:\-]?\s*([\d.]+)',texto or '')
    return m.group(1) if m else ''

def _status_texto(texto):
    return next((s for s in ('retirado','suspenso','encerrado') if re.search(rf'(?i)\b{s}\b',texto or '')),'')

def parse_leilojus_agenda(html_bruto,url_base,coletado_em=None,hoje=None):
    """Agenda TJDFT: só blocos Imóvel; partes não são copiadas."""
    texto=texto_limpo(html_bruto); regs=[]
    blocos=re.split(r'(?i)Processo:\s*',texto)[1:]
    for bloco in blocos:
        proc=re.match(r'([\d.\-]+)',bloco)
        if not proc or not re.search(r'(?i)\bImóvel\b',bloco[:500]): continue
        leiloeiro=_rotulo(bloco,['Leiloeiro'])
        datas=re.findall(r'(?i)[12]ª\s*Hasta\s*\(([^)]+)\)',bloco)
        # linhas de bens numeradas, sem Totais
        for m in re.finditer(r'(?s)\b(\d+)\.\s+(.+?)\s+R\$\s*([\d.]+,\d{2})',bloco,re.S):
            desc=re.sub(r'\s+',' ',m.group(2)).strip(' |')
            if re.search(r'(?i)veículo|motocicleta',desc): continue
            cidade,uf=_cidade_uf(desc)
            regs.append(novo_registro('leilojus_tjdft',f"{proc.group(1)}-{m.group(1)}",url_base,coletado_em,leiloeiro=leiloeiro,comitente='TJDFT',titulo=desc[:180],endereco=desc,cidade=cidade,uf=uf or 'DF',avaliacao=m.group(3),data_1a=datas[0] if datas else '',data_2a=datas[1] if len(datas)>1 else '',matricula=_matricula(desc)))
    return aplicar_status(regs,hoje=hoje)

def parse_vecchi_lote(html_bruto,url_base,coletado_em=None,hoje=None):
    texto=texto_limpo(html_bruto); m=re.search(r'/lote/(\d+)',url_base or '')
    if not m: return []
    fech=re.findall(r'(?i)Fechamento\s*[:\-]?\s*(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2})',texto)
    titulo=_titulo_html(html_bruto,texto); cidade,uf=_cidade_uf(titulo)
    aval=_valor_rotulo(texto,[r'Avalia[çc][ãa]o']) or parse_valor_brl((re.search(r'(?i)Avalia[çc][ãa]o\s*[:\-]?\s*([\d.]+,\d{2})',texto) or [None,None])[1])
    # Vecchi judicial: sem lance mínimo explícito não inventar a partir da avaliação.
    r=novo_registro('vecchi_leiloes',m.group(1),url_base,coletado_em,leiloeiro=_rotulo(texto,['Leiloeiro']) or 'Vecchi Leilões',comitente=_rotulo(texto,['Comitente']),titulo=titulo,cidade=cidade,uf=uf,avaliacao=aval,lance_minimo=_valor_rotulo(texto,[r'Lance\s*m[íi]nimo']),data_1a=fech[0] if fech else '',data_2a=fech[1] if len(fech)>1 else '',matricula=_matricula(texto),status_fonte=_status_texto(texto))
    return aplicar_status([r],hoje=hoje)

def parse_terracap_edital(html_bruto,url_base,coletado_em=None,hoje=None):
    """Um registro por edital até anexo item a item ser parseado; não multiplica 85."""
    texto=texto_limpo(html_bruto); titulo=_titulo_html(html_bruto,texto)
    m=re.search(r'(?i)Edital(?:\s+de\s+Licita[çc][ãa]o)?\s*(?:n[ºo°.]*)?\s*(\d{1,3}/\d{4})',titulo+' '+texto)
    if not m: return []
    data=_data_rotulo(texto,[r'Licita[çc][ãa]o\s+em',r'licita[çc][ãa]o\s+p[úu]blica\s+em',r'Recebimento\s+das\s+propostas\s+em'])
    # formato extenso 15 de janeiro de 2027
    if not data:
        mm=re.search(r'(?i)(\d{1,2}\s+de\s+[a-zç]+\s+de\s+\d{4})',texto); data=mm.group(1) if mm else ''
    qtd=re.search(r'(?i)Venda\s+de\s+(\d+)\s+imóveis',texto)
    r=novo_registro('terracap',m.group(1),url_base,coletado_em,url_edital=url_base,leiloeiro='Terracap',comitente='Terracap',titulo=(titulo+(f" — {qtd.group(1)} imóveis no edital" if qtd else '')),cidade='Brasília',uf='DF',data_1a=data,status_fonte='encerrado' if re.search(r'(?i)\bencerrado\b',texto[:300]) else '')
    return aplicar_status([r],hoje=hoje)

def parse_alfa_lote(html_bruto,url_base,coletado_em=None,hoje=None):
    texto=texto_limpo(html_bruto); m=re.search(r'/lote/(\d+)',url_base or '')
    if not m: return []
    # corta OUTROS LEILÕES para não importar cards alheios
    principal=re.split(r'(?i)OUTROS\s+LEILÕES',texto)[0]
    titulo=_titulo_html(html_bruto,principal); cidade,uf=_cidade_uf(titulo+' '+principal)
    d1,v1=_praca(principal,1); d2,v2=_praca(principal,2)
    lance=_valor_rotulo(principal,[r'Lance\s*M[íi]nimo'])
    endereco=next((l for l in principal.splitlines() if re.search(r'(?i)Situad[oa]\s+na|Quadra\s+\d+',l)),'')
    r=novo_registro('alfa_leiloes',m.group(1),url_base,coletado_em,leiloeiro='Alfa Leilões',titulo=titulo,endereco=endereco,cidade=cidade,uf=uf,avaliacao=_valor_rotulo(principal,[r'Valor\s+da\s+Avalia[çc][ãa]o',r'Avalia[çc][ãa]o']),lance_minimo=lance,lance_minimo_1a=v1,lance_minimo_2a=v2,data_1a=d1,data_2a=d2,matricula=_matricula(principal),status_fonte=_status_texto(principal))
    return aplicar_status([r],hoje=hoje)

def parse_globo_lote(html_bruto,url_base,coletado_em=None,hoje=None):
    texto=texto_limpo(html_bruto); m=re.search(r'/(\d+)(?:[/?#]|$)',url_base or '')
    if not m: return []
    principal=re.split(r'(?i)Você\s+também\s+pode\s+gostar',texto)[0]
    titulo=_titulo_html(html_bruto,principal); cidade,uf=_cidade_uf(titulo+' '+principal)
    enc=re.findall(r'(?i)Encerramento:\s*(\d{1,2}/\d{1,2}/\d{4}[,\s]+\d{1,2}:\d{2}:\d{2})',principal)
    lances=[parse_valor_brl(x) for x in re.findall(r'(?i)Lance\s+Inicial:\s*R\$\s*([\d.]+,\d{2})',principal)]
    comitente='TJSP' if 'TJSP' in principal else ('Sicoob' if re.search(r'(?i)sicoob',principal) else '')
    if re.search(r'(?i)COMPREI|PGFN',principal[:1200]): comitente='COMPREI/PGFN'
    endereco=next((l for l in principal.splitlines() if re.search(r'(?i)Acesso\s+pela|Localiza[çc][ãa]o:',l)),'')
    r=novo_registro('globo_leiloes',m.group(1),url_base,coletado_em,leiloeiro='Globo Leilões',comitente=comitente,titulo=titulo,endereco=endereco,cidade=cidade,uf=uf,avaliacao=_valor_rotulo(principal,[r'Avalia[çc][ãa]o']),lance_minimo_1a=lances[0] if lances else None,lance_minimo_2a=lances[1] if len(lances)>1 else None,data_1a=enc[0] if enc else '',data_2a=enc[1] if len(enc)>1 else '',matricula=_matricula(principal),status_fonte=_status_texto(principal))
    return aplicar_status([r],hoje=hoje)

FONTES_NOVAS={
 'leilojus_tjdft':('https://leilojus.tjdft.jus.br/agenda?filtro=&page=1&size=30&sort=id%2Cdesc',parse_leilojus_agenda),
 'vecchi_leiloes':('https://www.vecchileiloes.com.br/eventos/leilao/aparecida-de-goiania-go-um-apartamento-no-residencial-carmel/lote/2483/aparecida-de-goiania-go-um-apartamento-no-residencial-carmel',parse_vecchi_lote),
 'terracap':('https://www.terracap.df.gov.br/editais/edital-de-licitacao-01-2027-venda-concessao-de-imoveis/',parse_terracap_edital),
 'alfa_leiloes':('https://www.alfaleiloes.com/lote/3511/leilao-de-casa-em-valparaiso-de-goias-go/',parse_alfa_lote),
 'globo_leiloes':('https://globoleiloes.com.br/leiloes/lote-1-sp-taquarituba-area-rural-fazenda-1734-ha/3948',parse_globo_lote),
}
