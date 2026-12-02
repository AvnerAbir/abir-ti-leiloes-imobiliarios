"""Indicadores econômicos municipais do IBGE para relatórios ABIR TI."""
from __future__ import annotations

import re
import unicodedata
import time
import requests

URL_LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
# Códigos territoriais oficiais das UFs no IBGE; permitem limitar a busca
# de municípios ao estado e evitar baixar a lista nacional a cada consulta.
UF_IDS = {
    "RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17,
    "MA": 21, "PI": 22, "CE": 23, "RN": 24, "PB": 25, "PE": 26, "AL": 27,
    "SE": 28, "BA": 29, "MG": 31, "ES": 32, "RJ": 33, "SP": 35, "PR": 41,
    "SC": 42, "RS": 43, "MS": 50, "MT": 51, "GO": 52, "DF": 53,
}
# A API legada apisidra.ibge.gov.br passou a apresentar desafio Cloudflare
# para clientes automatizados em 2026. A API oficial de Agregados v3 fornece
# os mesmos dados SIDRA e é servida pelo domínio servicodados.ibge.gov.br.
URL_AGREGADOS = "https://servicodados.ibge.gov.br/api/v3/agregados"
URL_INDICADORES = "https://servicodados.ibge.gov.br/api/v1/pesquisas"
HEADERS = {"Accept": "application/json", "User-Agent": "ABIR-TI/1.0"}

# Cache persistente por 90 dias. Somente resultados válidos são gravados.
# Em ambientes efêmeros, o cache pode ser perdido após reinicializações/redeploys.
from pathlib import Path
import json
import os
import threading

CACHE_TTL_SEGUNDOS = 90 * 24 * 60 * 60
_CACHE_IBGE = {}
_CACHE_CARREGADO = False
_CACHE_LOCK = threading.RLock()
CACHE_ARQUIVO = Path(
    os.environ.get("ABIR_CACHE_IBGE", str(Path(__file__).with_name("cache_indicadores_ibge.json")))
)


def _cache_carregar():
    global _CACHE_CARREGADO
    with _CACHE_LOCK:
        if _CACHE_CARREGADO:
            return
        try:
            if CACHE_ARQUIVO.exists():
                dados = json.loads(CACHE_ARQUIVO.read_text(encoding="utf-8"))
                if isinstance(dados, dict):
                    _CACHE_IBGE.update(dados)
        except (OSError, ValueError, TypeError) as erro:
            print(f"AVISO - não foi possível ler o cache IBGE: {erro}")
        _CACHE_CARREGADO = True


def _cache_persistir():
    with _CACHE_LOCK:
        try:
            CACHE_ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
            temporario = CACHE_ARQUIVO.with_suffix(CACHE_ARQUIVO.suffix + ".tmp")
            temporario.write_text(
                json.dumps(_CACHE_IBGE, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8"
            )
            temporario.replace(CACHE_ARQUIVO)
        except OSError as erro:
            print(f"AVISO - não foi possível gravar o cache IBGE: {erro}")


def _cache_obter(chave, cache_local=None, permitir_vencido=False):
    """Retorna cache válido; opcionalmente permite recuperar valor vencido como contingência."""
    _cache_carregar()
    agora = time.time()
    with _CACHE_LOCK:
        item = _CACHE_IBGE.get(chave)
        if item:
            try:
                idade = agora - float(item.get("consultado_em", 0))
            except (TypeError, ValueError):
                idade = float("inf")
            if idade < CACHE_TTL_SEGUNDOS or permitir_vencido:
                return item.get("valor")
            # Preserva o último valor válido para contingência se a API falhar.
            return None
        if cache_local is not None and chave in cache_local:
            return cache_local[chave]
    return None


def _cache_data_consulta(chave):
    """Data da última consulta bem-sucedida armazenada, em ISO 8601."""
    _cache_carregar()
    with _CACHE_LOCK:
        item = _CACHE_IBGE.get(chave)
        if not item:
            return None
        try:
            return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(float(item["consultado_em"])))
        except (KeyError, TypeError, ValueError, OSError):
            return None


def _cache_salvar(chave, valor, cache_local=None):
    if valor is None:
        return
    _cache_carregar()
    with _CACHE_LOCK:
        _CACHE_IBGE[chave] = {"consultado_em": time.time(), "valor": valor}
        if cache_local is not None:
            cache_local[chave] = valor
        _cache_persistir()



def informacao_cache(chave):
    """Metadados da consulta que originou o valor usado no relatório."""
    _cache_carregar()
    with _CACHE_LOCK:
        item = _CACHE_IBGE.get(chave)
        if not item:
            return None
        try:
            instante = float(item["consultado_em"])
            dias = max(0, int((time.time() - instante) // 86400))
            data = time.strftime("%d/%m/%Y", time.localtime(instante))
            return {"data": data, "dias": dias, "vencido": dias >= 90}
        except (KeyError, TypeError, ValueError, OSError):
            return None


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
    valor_antigo = _cache_obter(chave, cache, permitir_vencido=True)
    valor_cache = _cache_obter(chave, cache)
    if valor_cache is not None:
        return valor_cache
    try:
        url_localidades = (
            f"https://servicodados.ibge.gov.br/api/v1/localidades/estados/{UF_IDS[uf]}/municipios"
            if uf in UF_IDS else URL_LOCALIDADES
        )
        resposta = requests.get(
            url_localidades, headers=HEADERS, timeout=(5, 20)
        )
        resposta.raise_for_status()
    except requests.RequestException:
        if valor_antigo is not None:
            return valor_antigo
        raise
    for item in resposta.json():
        regiao = item.get("microrregiao") or {}
        uf_item = (regiao.get("mesorregiao") or {}).get("UF", {}).get("sigla")
        if not uf_item:
            imediata = item.get("regiao-imediata") or {}
            uf_item = (imediata.get("regiao-intermediaria") or {}).get("UF", {}).get("sigla")
        if normalizar(item.get("nome")) == normalizar(municipio) and uf_item == uf:
            codigo = str(item["id"])
            _cache_salvar(chave, codigo, cache)
            return codigo
    return valor_antigo if valor_antigo is not None else None


def _numero_ibge(valor):
    texto = str(valor or "").strip()
    if texto in ("", "-", "..", "...", "X"):
        return None
    # A API pode apresentar decimal com ponto (padrão internacional) ou
    # decimal com vírgula. Só remove separador de milhar no segundo caso.
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    return float(texto)


def buscar_pib(codigo, cache):
    """Consulta o PIB municipal na tabela 5938, variável 37 (mil reais)."""
    chave = f"ibge_pib_municipal:{codigo}"
    valor_antigo = _cache_obter(chave, cache, permitir_vencido=True)
    valor_cache = _cache_obter(chave, cache)
    if valor_cache is not None:
        return valor_cache

    try:
        url = f"{URL_AGREGADOS}/5938/periodos/-1/variaveis/37"
        resposta = requests.get(
            url,
            params={"localidades": f"N6[{codigo}]", "view": "flat"},
            headers=HEADERS,
            timeout=(5, 25)
        )
        resposta.raise_for_status()
        dados = resposta.json()
        resultado = None
    
        # Em view=flat, o primeiro objeto contém os metadados/cabeçalhos;
        # os seguintes são observações. A coluna V contém o valor.
        linhas = dados[1:] if isinstance(dados, list) else []
        for item in linhas:
            valor = _numero_ibge(item.get("V"))
            if valor is None:
                continue
            ano = next(
                (str(v) for v in item.values()
                 if re.fullmatch(r"20\d{2}", str(v))),
                "Não identificado"
            )
            resultado = {"ano": ano, "pib_mil_reais": valor}
            break
    
    
    except requests.RequestException:
        if valor_antigo is not None:
            return valor_antigo
        raise

    if resultado is None and valor_antigo is not None:
        # Não renova a data do cache quando a API respondeu sem observação:
        # o valor continua sendo contingência e conserva sua data original.
        return valor_antigo

    _cache_salvar(chave, resultado, cache)
    return resultado


def buscar_pib_per_capita(codigo, cache):
    """Consulta o indicador IBGE 47001 pelo código municipal de sete dígitos."""
    chave = f"ibge_pib_per_capita:{codigo}"
    valor_antigo = _cache_obter(chave, cache, permitir_vencido=True)
    valor_cache = _cache_obter(chave, cache)
    if valor_cache is not None:
        return valor_cache

    # A rota de resultados por indicador usa o código municipal completo
    # de sete dígitos retornado pela API Localidades (ex.: 2910800).
    codigo_api = str(codigo).strip().zfill(7)
    try:
        url = f"{URL_INDICADORES}/-/indicadores/47001/resultados/{codigo_api}"
        resposta = requests.get(
            url, headers=HEADERS, timeout=(5, 20)
        )
        resposta.raise_for_status()
        dados = resposta.json()
    
        resultado = None
        for indicador in dados if isinstance(dados, list) else []:
            if str(indicador.get("id")) != "47001":
                continue
            for serie in indicador.get("res", []):
                localidade = serie.get("localidade", "")
                if isinstance(localidade, dict):
                    localidade = localidade.get("id") or localidade.get("codigo") or ""
                # A API recebe o código municipal de 7 dígitos na URL,
                # mas devolve a localidade com 6 dígitos (sem o dígito verificador).
                codigos_compativeis = {codigo_api, codigo_api[:-1], str(codigo).strip().zfill(6)}
                if str(localidade).strip() not in codigos_compativeis:
                    continue
                valores = serie.get("res", {})
                if not isinstance(valores, dict):
                    continue
                anos_validos = sorted(
                    (ano for ano, valor in valores.items()
                     if re.fullmatch(r"20\d{2}", str(ano))
                     and str(valor).strip() not in ("", "-", "..", "...", "X")),
                    reverse=True
                )
                if anos_validos:
                    ano = anos_validos[0]
                    valor = _numero_ibge(valores[ano])
                    if valor is not None:
                        resultado = {"ano": ano, "pib_per_capita": valor}
                        break
            if resultado:
                break
    
    
    except requests.RequestException:
        if valor_antigo is not None:
            return valor_antigo
        raise

    if resultado is None and valor_antigo is not None:
        # Não renova a data do cache quando a API respondeu sem observação:
        # o valor continua sendo contingência e conserva sua data original.
        return valor_antigo

    _cache_salvar(chave, resultado, cache)
    return resultado


def formatar_numero(valor, casas=2):
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _sombrear_celula_ibge(celula, cor):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    propriedades = celula._tc.get_or_add_tcPr()
    sombreado = OxmlElement("w:shd")
    sombreado.set(qn("w:fill"), cor)
    propriedades.append(sombreado)


def adicionar_indicadores_economicos(doc, imovel, cache):
    """Apresenta os indicadores IBGE em tabela visual; nunca estima campos ausentes."""
    doc.add_heading("Inteligência econômica municipal", level=3)
    municipio = str(imovel.get("Municipio", "")).strip()
    uf = obter_uf(imovel.get("Estado", ""))
    if not municipio or not uf:
        doc.add_paragraph("📍 Indicadores indisponíveis: município ou UF não identificado.")
        return

    codigo = None
    pib = per_capita = None
    erros = []
    try:
        codigo = localizar_municipio(municipio, uf, cache)
    except Exception as erro:
        erros.append("localidades")
        print(f"AVISO - localidades IBGE: {erro}")

    if codigo:
        try:
            pib = buscar_pib(codigo, cache)
        except Exception as erro:
            erros.append("PIB municipal")
            print(f"AVISO - PIB municipal IBGE: {erro}")
        try:
            per_capita = buscar_pib_per_capita(codigo, cache)
        except Exception as erro:
            erros.append("PIB per capita")
            print(f"AVISO - PIB per capita IBGE: {erro}")

    tabela = doc.add_table(rows=1, cols=4)
    tabela.style = "Table Grid"
    cabecalhos = ["", "Indicador", "Resultado", "Ano"]
    for celula, titulo in zip(tabela.rows[0].cells, cabecalhos):
        celula.text = titulo
        _sombrear_celula_ibge(celula, "142B46")
        for run in celula.paragraphs[0].runs:
            run.bold = True
            from docx.shared import RGBColor
            run.font.color.rgb = RGBColor(255, 255, 255)

    linhas = [
        ("🏙️", "Município", f"{municipio}/{uf}", "—"),
        ("🆔", "Código IBGE", codigo or "Não localizado", "—"),
    ]
    if pib:
        linhas.append((
            "💹", "PIB municipal",
            "R$ " + formatar_numero(pib["pib_mil_reais"] / 1000) + " milhões",
            pib.get("ano", "—")
        ))
    else:
        linhas.append(("💹", "PIB municipal", "Indisponível", "—"))
    if per_capita:
        linhas.append((
            "💰", "PIB per capita",
            "R$ " + formatar_numero(per_capita["pib_per_capita"]),
            per_capita.get("ano", "—")
        ))
    else:
        linhas.append(("💰", "PIB per capita", "Indisponível", "—"))

    for icone, indicador, valor, ano in linhas:
        cells = tabela.add_row().cells
        for cell, texto in zip(cells, (icone, indicador, valor, ano)):
            cell.text = str(texto)
        _sombrear_celula_ibge(cells[1], "EAF0F5")
        for run in cells[1].paragraphs[0].runs:
            run.bold = True

    if codigo:
        for rotulo, chave in (
            ("PIB municipal", f"ibge_pib_municipal:{codigo}"),
            ("PIB per capita", f"ibge_pib_per_capita:{codigo}"),
        ):
            info = informacao_cache(chave)
            if info:
                aviso = " — dado anterior mantido; atualização pendente" if info["vencido"] else ""
                doc.add_paragraph(f"🗓️ Consulta ao IBGE ({rotulo}): {info['data']}{aviso}.")

    doc.add_paragraph(
        "Fonte: IBGE/SIDRA, tabela 5938, variável 37 (PIB municipal); "
        "IBGE, indicador 47001 (PIB per capita). Abrangência municipal; "
        "valores a preços correntes."
    )
    doc.add_paragraph(
        "Observação: o PIB municipal mede a produção econômica do território. "
        "O PIB per capita é uma média por habitante e não representa a renda "
        "efetivamente recebida por cada morador."
    )
    if erros:
        doc.add_paragraph(
            "Consulta temporariamente indisponível para: " + ", ".join(erros)
            + ". Os valores ausentes não foram estimados."
        )
    elif not codigo:
        doc.add_paragraph(
            f"Não foi possível localizar {municipio}/{uf} na base de localidades do IBGE."
        )
