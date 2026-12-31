#!/usr/bin/env python3
"""Mais fontes ABIR (29/12/2026): PNCP, DJEN/CNJ, Kron, Bomvalor,
Banestes, Bueno/Suporte Leilões e Renovar. Parsers puros, sem rede.
Gate robots/termos continua no Fetcher (nucleo.py), fail-closed.
Nunca copiar partes/CPF: só fatos do imóvel + link exato."""
from __future__ import annotations
import json, re
from urllib.parse import urljoin, urlparse
try:
    from .nucleo import aplicar_status, normalizar_texto, novo_registro, parse_valor_brl
    from .parsers import texto_limpo, _ancoras, _cidade_uf, _matricula, _praca, _rotulo, _status_texto, _titulo_html, _valor_rotulo, _DATA, _VALOR
except ImportError:  # pragma: no cover
    from nucleo import aplicar_status, normalizar_texto, novo_registro, parse_valor_brl
    from parsers import texto_limpo, _ancoras, _cidade_uf, _matricula, _praca, _rotulo, _status_texto, _titulo_html, _valor_rotulo, _DATA, _VALOR

_IMOVEL = ("imovel","imoveis","apartamento","apto","casa","terreno","lote de terreno","sala comercial","loja","galpao","predio","chacara","sitio","fazenda","area de terras")
_NAO = ("veiculo","caminhao","motocicleta","maquina","equipamento","celular","eletronico","sucata","embarcacao")
def _eh_imovel(t):
    n=normalizar_texto(t)
    return any(p in n for p in _IMOVEL) and not (any(p in n for p in _NAO) and not any(p in n for p in _IMOVEL))

# ------------------------------------------------------------------ PNCP
def parse_pncp_json(corpo, url_base, coletado_em=None, hoje=None):
    """API consulta PNCP (dados abertos, sem login). Aceita JSON str/dict/list.
    Filtra alienação/leilão de imóvel; dedup posterior por numeroControlePNCP."""
    try: dados=json.loads(corpo) if isinstance(corpo,str) else corpo
    except (ValueError,TypeError): return []
    itens=dados.get("data") or dados.get("items") or dados.get("content") or [] if isinstance(dados,dict) else dados
    if isinstance(itens,dict): itens=[itens]
    regs=[]
    for it in itens or []:
        if not isinstance(it,dict): continue
        objeto=str(it.get("objetoCompra") or it.get("objeto") or it.get("descricao") or "")
        modalidade=str(it.get("modalidadeNome") or it.get("modalidade") or "")
        if not _eh_imovel(objeto+" "+modalidade): continue
        if not re.search(r"(?i)leil[ãa]o|aliena[çc][ãa]o|venda de im|concorr[êe]ncia", objeto+" "+modalidade): continue
        orgao=it.get("orgaoEntidade") or {}
        unidade=it.get("unidadeOrgao") or {}
        controle=str(it.get("numeroControlePNCP") or it.get("id") or "")
        if not controle: continue
        cidade=str(unidade.get("municipioNome") or it.get("municipio") or "")
        uf=str(unidade.get("ufSigla") or it.get("uf") or "")
        if not uf: cidade,uf=_cidade_uf(objeto)
        regs.append(novo_registro("pncp",controle,url_base,coletado_em,
            comitente=str(orgao.get("razaoSocial") or it.get("orgao") or ""),
            titulo=objeto[:220],cidade=cidade,uf=uf,
            avaliacao=it.get("valorTotalEstimado") or it.get("valorEstimado"),
            data_1a=str(it.get("dataAberturaProposta") or it.get("dataEncerramentoProposta") or it.get("dataPublicacaoPncp") or "")[:16].replace("T"," "),
            matricula=str(it.get("codigoRegistroImobiliario") or ""),
            status_fonte="encerrado" if re.search(r"(?i)encerrad|homologad",str(it.get("situacaoCompraNome") or "")) else ""))
    return aplicar_status(regs,hoje=hoje)

# ------------------------------------------------------------------ DJEN
def parse_djen_json(corpo, url_base, coletado_em=None, hoje=None):
    """DJEN/CNJ comunicaapi: teor de edital de leilão/hasta de imóvel.
    Extrai só processo/bem/valores/praças/matrícula; partes nunca copiadas."""
    try: dados=json.loads(corpo) if isinstance(corpo,str) else corpo
    except (ValueError,TypeError): return []
    itens=dados.get("items") or dados.get("data") or dados.get("content") or [] if isinstance(dados,dict) else dados
    if isinstance(itens,dict): itens=[itens]
    regs=[]
    for it in itens or []:
        if not isinstance(it,dict): continue
        teor=texto_limpo(str(it.get("texto") or it.get("teor") or it.get("conteudo") or ""))
        if not re.search(r"(?i)edital de (leil[ãa]o|hasta)|hasta p[úu]blica|pra[çc]a",teor): continue
        if not _eh_imovel(teor[:4000]): continue
        proc=str(it.get("numeroProcesso") or it.get("numeroprocessocommascara") or "")
        if not proc:
            m=re.search(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b",teor); proc=m.group(0) if m else ""
        if not proc: continue
        d1,v1=_praca(teor,1); d2,v2=_praca(teor,2)
        if not (d1 or d2):
            datas=re.findall(_DATA,teor); d1=datas[0] if datas else ""
        bem=next((l for l in teor.splitlines() if _eh_imovel(l) and len(l)>25),"Imóvel em leilão judicial")
        cidade,uf=_cidade_uf(bem+" "+teor[:2000])
        site=re.search(r"(?i)(?:site|portal)[:\s]+((?:www\.)?[a-z0-9\-]+\.(?:com\.br|lel\.br|com))",teor)
        regs.append(novo_registro("djen_cnj",proc,url_base,coletado_em,
            leiloeiro=_rotulo(teor,["Leiloeiro","Leiloeira"]) or (site.group(1) if site else ""),
            comitente=str(it.get("siglaTribunal") or it.get("tribunal") or ""),
            titulo=bem[:220],endereco=bem[:220],cidade=cidade,uf=uf,
            avaliacao=_valor_rotulo(teor,[r"avalia[çc][ãa]o"]),
            lance_minimo_1a=v1,lance_minimo_2a=v2,
            lance_minimo=None if v2 else _valor_rotulo(teor,[r"lance\s*m[íi]nimo"]),
            data_1a=d1,data_2a=d2,matricula=_matricula(teor),
            status_fonte=_status_texto(teor)))
    return aplicar_status(regs,hoje=hoje)

# ------------------------------------------------------------------ Kron
def parse_kron_lista(html_bruto,url_base,coletado_em=None,hoje=None):
    """Cards /categorias/imoveis; exclui evento Caixa (duplicidade base)."""
    regs=[]; vistos=set()
    ancoras=_ancoras(html_bruto)
    for idx,(href,txt,ini,fim) in enumerate(ancoras):
        m=re.search(r"/oferta/(\d+)",href)
        if not m or m.group(1) in vistos: continue
        prox=ancoras[idx+1][2] if idx+1<len(ancoras) else ini+1800
        chunk=texto_limpo((html_bruto or "")[ini:min(prox,ini+1800)])
        if txt and len(txt)>len(chunk): chunk=txt+"\n"+chunk
        if re.search(r"(?i)leil[ãa]o\s+cef|caixa econ",chunk): continue
        if not _eh_imovel(chunk): continue
        vistos.add(m.group(1))
        d1,v1=_praca(chunk,1); d2,v2=_praca(chunk,2)
        cidade,uf=_cidade_uf(chunk)
        titulo=next((l for l in chunk.splitlines() if len(l)>12 and not re.search(r"(?i)pra[çc]a|inicial|R\$",l)),"Imóvel Kron")
        regs.append(novo_registro("kron_leiloes",m.group(1),urljoin(url_base,href),coletado_em,
            leiloeiro="Kron Leilões",titulo=titulo,cidade=cidade,uf=uf,
            lance_minimo_1a=v1,lance_minimo_2a=v2,data_1a=d1,data_2a=d2,
            matricula=_matricula(chunk),status_fonte=_status_texto(chunk)))
    return aplicar_status(regs,hoje=hoje)

# --------------------------------------------------------------- Bomvalor
def parse_bomvalor_lista(html_bruto,url_base,coletado_em=None,hoje=None):
    """Cards mercado.bomvalor: ID + praça/data + oferta inicial; só imóvel."""
    texto=texto_limpo(html_bruto); regs=[]
    # blocos por ID: nnnn
    partes=re.split(r"(?i)\bID:\s*(\d{4,})\b",texto)
    for i in range(1,len(partes)-1,2):
        lote_id,chunk=partes[i],partes[i+1][:700]
        antes=partes[i-1][-500:] if i>=1 else ""
        bloco=antes+"\n"+chunk
        if not _eh_imovel(chunk): continue
        titulo=next((l for l in chunk.splitlines() if _eh_imovel(l) and len(l)>15),"Imóvel Bomvalor")
        cidade,uf=_cidade_uf(titulo)
        d=re.search(_DATA,bloco); v=re.search(_VALOR,bloco)
        comitente="SICOOB" if re.search(r"(?i)sicoob",bloco) else ("Tribunal de Justiça" if re.search(r"(?i)tribunal de justi",bloco) else "")
        regs.append(novo_registro("bomvalor",lote_id,url_base,coletado_em,
            leiloeiro="Bomvalor",comitente=comitente,titulo=titulo,cidade=cidade,uf=uf,
            lance_minimo=parse_valor_brl(v.group(1)) if v else None,
            data_1a=d.group(1) if d else "",matricula=_matricula(bloco),
            status_fonte="encerrado" if re.search(r"(?i)\bencerrado\b",bloco) else ""))
    # dedup interno por id
    out=[]; vistos=set()
    for r in regs:
        if r["lote_id"] in vistos: continue
        vistos.add(r["lote_id"]); out.append(r)
    return aplicar_status(out,hoje=hoje)

# --------------------------------------------------------------- Banestes
def parse_banestes_lista(html_bruto,url_base,coletado_em=None,hoje=None):
    """Página leilão de bens imóveis: 1 registro por edital (lotes no PDF)."""
    regs=[]; vistos=set()
    for href,txt,ini,fim in _ancoras(html_bruto):
        if not re.search(r"(?i)edital|leil",href+" "+txt): continue
        chunk=texto_limpo((html_bruto or "")[max(0,ini-400):ini+900])
        m=re.search(r"(?i)edital[^0-9]{0,20}(\d{1,4}/\d{4})",txt+" "+chunk)
        if not m or m.group(1) in vistos: continue
        vistos.add(m.group(1))
        d=re.search(_DATA,chunk)
        regs.append(novo_registro("banestes",m.group(1),urljoin(url_base,href),coletado_em,
            url_edital=urljoin(url_base,href),leiloeiro="Banestes (leiloeiro no edital)",
            comitente="Banestes",titulo=(txt or f"Edital Banestes {m.group(1)}")[:180],
            cidade="",uf="ES",data_1a=d.group(1) if d else ""))
    return aplicar_status(regs,hoje=hoje)

# ------------------------------------------- Suporte Leilões (Bueno etc.)
def parse_suporte_lote(html_bruto,url_base,coletado_em=None,hoje=None,fonte="bueno_leiloes",leiloeiro="Bueno Leilões"):
    """Lote tenant Suporte (/eventos/leilao/.../lote/<id>/): edital embutido.
    Reutilizável Bueno/Saraiva/Vecchi-like; fonte/leiloeiro parametrizados."""
    texto=texto_limpo(html_bruto); m=re.search(r"/lote/(\d+)",url_base or "")
    if not m or not _eh_imovel(texto[:5000]): return []
    d1,v1=_praca(texto,1); d2,v2=_praca(texto,2)
    if not d1:
        datas=re.findall(r"(?i)[12]º?\s*leil[ãa]o[^0-9]{0,40}(\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2})?)",texto)
        d1=datas[0] if datas else ""; d2=datas[1] if len(datas)>1 else d2
    titulo=_titulo_html(html_bruto,texto); cidade,uf=_cidade_uf(titulo+" "+texto[:2500])
    aval=_valor_rotulo(texto,[r"avalia[çc][ãa]o"])
    # regra % só vira lance se explícita (ex. 2º >=50% da avaliação)
    if v2 is None and aval and re.search(r"(?i)2º[^.]{0,80}50\s*%",texto): v2=round(aval*0.5,2)
    endereco=next((l for l in texto.splitlines() if re.search(r"(?i)\b(rua|avenida|av\.|quadra)\b",l) and len(l)>15),"")
    r=novo_registro(fonte,m.group(1),url_base,coletado_em,leiloeiro=leiloeiro,
        comitente=_rotulo(texto,["Comitente","Exequente"]) or ("TRT18" if "TRT18" in texto or "Justiça do Trabalho" in texto else ""),
        titulo=titulo,endereco=endereco,cidade=cidade,uf=uf,avaliacao=aval,
        lance_minimo_1a=v1,lance_minimo_2a=v2,data_1a=d1,data_2a=d2,
        matricula=_matricula(texto),status_fonte=_status_texto(texto))
    return aplicar_status([r],hoje=hoje)

# ---------------------------------------------------------------- Renovar
def parse_renovar_lista(html_bruto,url_base,coletado_em=None,hoje=None):
    texto=texto_limpo(html_bruto); regs=[]
    for href,txt,ini,fim in _ancoras(html_bruto):
        m=re.search(r"/lote[s]?/(\d+)",href)
        if not m: continue
        chunk=texto_limpo((html_bruto or "")[ini:ini+1200])
        if txt: chunk=txt+"\n"+chunk
        if not _eh_imovel(chunk): continue
        cidade,uf=_cidade_uf(chunk); d=re.search(_DATA,chunk)
        titulo=next((l for l in chunk.splitlines() if len(l)>12 and not re.search(r"(?i)lance inicial|R\$",l)),"Imóvel Renovar")
        regs.append(novo_registro("renovar_leiloes",m.group(1),urljoin(url_base,href),coletado_em,
            leiloeiro="Renovar Leilões",titulo=titulo,cidade=cidade,uf=uf,
            lance_minimo=_valor_rotulo(chunk,[r"lance\s*inicial",r"lance\s*m[íi]nimo"]),
            data_1a=d.group(1) if d else "",matricula=_matricula(chunk),
            status_fonte=_status_texto(chunk)))
    out=[]; vistos=set()
    for r in regs:
        if r["lote_id"] in vistos: continue
        vistos.add(r["lote_id"]); out.append(r)
    return aplicar_status(out,hoje=hoje)

FONTES_MAIS={
 "pncp":("https://pncp.gov.br/manual/pt-br/latest/contratacao/consultar_uma_contratacao.html",parse_pncp_json),
 "djen_cnj":("https://comunicaapi.pje.jus.br/api/v1/comunicacao",parse_djen_json),
 "kron_leiloes":("https://www.kronleiloes.com.br/categorias/imoveis?searchType=opened&pageNumber=2&pageSize=30&orderBy=price:desc",parse_kron_lista),
 "bomvalor":("https://mercado.bomvalor.com.br/apabrfleiloes/adrianapires?eventos=encerrados",parse_bomvalor_lista),
 "banestes":("https://www.banestes.com.br/publicacoes_legais/leilao-bem-imovel.html",parse_banestes_lista),
 "bueno_leiloes":("https://www.buenoleiloes.com.br/eventos/leilao/justica-do-trabalho-de-goias-trt18-capital-e-interior/lote/1555/@bueno.leiloes",parse_suporte_lote),
 "renovar_leiloes":("https://www.renovarleiloes.com.br/leilao/leilao-de-imoveis-estado-rio-grande-do-sul-santa-catarina-minas-gerais/lotes/card",parse_renovar_lista),
}
