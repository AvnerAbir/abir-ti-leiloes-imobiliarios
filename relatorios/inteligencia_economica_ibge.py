"""Indicadores econômicos municipais do IBGE para relatórios ABIR TI."""
from __future__ import annotations

import re
import unicodedata
import requests

URL_LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
URL_SIDRA = "https://apisidra.ibge.gov.br/values/t/5938"
URL_INDICADORES = "https://servicodados.ibge.gov.br/api/v1/pesquisas/indicadores"


def normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().casefold()


def obter_uf(estado):
    estado = normalizar(estado)
    ufs = {
        "acre":"AC","alagoas":"AL","amapa":"AP","amazonas":"AM","bahia":"BA",
        "ceara":"CE","distrito federal":"DF","espirito santo":"ES","goias":"GO",
        "maranhao":"MA","mato grosso":"MT","mato grosso do sul":"MS",
        "minas gerais":"MG","para":"PA","paraiba":"PB","parana":"PR",
        "pernambuco":"PE","piaui":"PI","rio de janeiro":"RJ",
        "rio grande do norte":"RN","rio grande do sul":"RS","rondonia":"RO",
        "roraima":"RR","santa catarina":"SC","sao paulo":"SP","sergipe":"SE",
        "tocantins":"TO"
    }
    return estado.upper() if len(estado) == 2 else ufs.get(estado)


def localizar_municipio(municipio, uf, cache):
    chave = f"ibge_municipio:{normalizar(municipio)}:{uf}"
    if chave in cache:
        return cache[chave]
    resposta = requests.get(URL_LOCALIDADES, params={"nome": municipio}, timeout=25)
    resposta.raise_for_status()
    for item in resposta.json():
        regiao = item.get("microrregiao") or {}
        uf_item = (regiao.get("mesorregiao") or {}).get("UF", {}).get("sigla")
        if not uf_item:
            imediata = item.get("regiao-imediata") or {}
            uf_item = (imediata.get("regiao-intermediaria") or {}).get("UF", {}).get("sigla")
        if normalizar(item.get("nome")) == normalizar(municipio) and uf_item == uf:
            cache[chave] = str(item["id"])
            return cache[chave]
    cache[chave] = None
    return None


def buscar_pib(codigo, cache):
    chave = f"ibge_pib_municipal:{codigo}"
    if chave in cache:
        return cache[chave]
    resposta = requests.get(f"{URL_SIDRA}/n6/{codigo}/v/37/p/last", timeout=30)
    resposta.raise_for_status()
    dados = resposta.json()
    resultado = None
    for item in dados[1:]:
        valor = str(item.get("V", "")).strip()
        if valor in ("", "-", "..", "...", "X"):
            continue
        ano = next((str(v) for v in item.values() if re.fullmatch(r"20\d{2}", str(v))), "Não identificado")
        numero = float(valor.replace(".", "").replace(",", "."))
        resultado = {"ano": ano, "pib_mil_reais": numero}
        break
    cache[chave] = resultado
    return resultado


def buscar_pib_per_capita(codigo, cache):
    chave = f"ibge_pib_per_capita:{codigo}"
    if chave in cache:
        return cache[chave]
    # A API de Pesquisas do IBGE usa o código municipal de 6 dígitos,
    # sem o dígito verificador usado no código completo de 7 dígitos.
    codigo_api = str(codigo).zfill(7)[:6]
    url = f"{URL_INDICADORES}/47001/resultados/{codigo_api}"
    resposta = requests.get(
        url,
        headers={"Accept": "application/json", "User-Agent": "ABIR-TI/1.0"},
        timeout=30
    )
    resposta.raise_for_status()
    dados = resposta.json()
    resultado = None

    # A API retorna séries históricas por município. Localiza o valor
    # mais recente com ano e valor explícitos, sem estimar o indicador.
    registros = dados if isinstance(dados, list) else dados.get("resultados", [])
    candidatos = []
    for item in registros:
        if not isinstance(item, dict):
            continue
        ano = item.get("年") or item.get("ano") or item.get("periodo") or item.get("Ano")
        valor = item.get("valor") or item.get("Valor") or item.get("res")
        if isinstance(valor, list) and valor:
            valor = valor[-1]
        if isinstance(ano, list) and ano:
            ano = ano[-1]
        if isinstance(valor, dict):
            valor = valor.get("valor") or valor.get("res")
        if isinstance(ano, dict):
            ano = ano.get("id") or ano.get("nome")
        ano_txt = str(ano or "")
        valor_txt = str(valor or "").strip()
        if re.fullmatch(r"20\\d{2}", ano_txt) and valor_txt not in ("", "-", "..", "...", "X"):
            try:
                numero = float(valor_txt.replace(".", "").replace(",", "."))
                candidatos.append((int(ano_txt), numero))
            except ValueError:
                pass
    if candidatos:
        ano, numero = max(candidatos, key=lambda x: x[0])
        resultado = {"ano": str(ano), "pib_per_capita": numero}
    cache[chave] = resultado
    return resultado

def formatar_numero(valor, casas=2):
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def adicionar_indicadores_economicos(doc, imovel, cache):
    doc.add_heading("Inteligência econômica municipal", level=3)
    municipio = str(imovel.get("Municipio", "")).strip()
    uf = obter_uf(imovel.get("Estado", ""))
    if not municipio or not uf:
        doc.add_paragraph("Indicadores econômicos indisponíveis: município ou UF não identificado corretamente.")
        return
    doc.add_paragraph(f"Município: {municipio}/{uf}")
    try:
        codigo = localizar_municipio(municipio, uf, cache)
        if not codigo:
            doc.add_paragraph(f"Não foi possível localizar {municipio}/{uf} na base de localidades do IBGE.")
            return
        doc.add_paragraph(f"Código IBGE: {codigo}")
        try:
            pib = buscar_pib(codigo, cache)
            if pib:
                doc.add_paragraph(f"PIB municipal: R$ {formatar_numero(pib['pib_mil_reais'] / 1000)} milhões")
                doc.add_paragraph(f"Ano de referência do PIB: {pib['ano']}")
                doc.add_paragraph("Fonte: IBGE/SIDRA, tabela 5938, variável 37. Abrangência municipal; valores a preços correntes.")
            else:
                doc.add_paragraph("PIB municipal não disponível.")
        except Exception as erro:
            doc.add_paragraph("Consulta do PIB municipal temporariamente indisponível.")
            print(f"AVISO - PIB municipal IBGE: {erro}")
        try:
            per_capita = buscar_pib_per_capita(codigo, cache)
            if per_capita:
                doc.add_paragraph(f"PIB per capita: R$ {formatar_numero(per_capita['pib_per_capita'])}")
                doc.add_paragraph(f"Ano de referência do PIB per capita: {per_capita['ano']}")
                doc.add_paragraph("Fonte: IBGE, indicador 47001. Abrangência municipal; valor por habitante.")
            else:
                doc.add_paragraph("PIB per capita não disponível.")
        except Exception as erro:
            doc.add_paragraph("Consulta do PIB per capita temporariamente indisponível.")
            print(f"AVISO - PIB per capita IBGE: {erro}")
        doc.add_paragraph("Observação: PIB municipal mede a produção econômica do território. PIB per capita é uma média por habitante e não representa a renda efetivamente recebida por cada morador.")
    except Exception as erro:
        doc.add_paragraph("Consulta econômica temporariamente indisponível. Nenhum valor foi estimado ou inventado.")
        print(f"AVISO - consulta econômica IBGE: {erro}")
