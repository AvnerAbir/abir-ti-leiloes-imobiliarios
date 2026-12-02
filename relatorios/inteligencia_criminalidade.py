"""Indicadores municipais de violência letal para os relatórios ABIR TI.

Fonte primária: API pública de séries do Atlas da Violência/Ipea.
A série 20 corresponde à taxa de homicídios registrados por 100 mil habitantes;
a série 328 corresponde ao número de homicídios registrados.
A API não é formalmente documentada: falhas de formato/rede são tratadas como
indisponibilidade, nunca como taxa zero.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

BASE = "https://www.ipea.gov.br/dados-api/series-values"
URL_SERIE = f"{BASE}/20/4"
URL_NUMERO = f"{BASE}/328/4"
URL_MUNICIPIOS = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
PASTA_CACHE = Path(__file__).resolve().parent / "cache_criminalidade"
ARQUIVO_CACHE = PASTA_CACHE / "ipea_atlas_municipios.json"
USER_AGENT = "ABIR-TI-Relatorios/1.0"
TIMEOUT = (5, 20)
CACHE_TTL_DIAS = 90


def _normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", texto.casefold())


def _carregar_cache():
    try:
        return json.loads(ARQUIVO_CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _salvar_cache(dados):
    PASTA_CACHE.mkdir(parents=True, exist_ok=True)
    tmp = ARQUIVO_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ARQUIVO_CACHE)


def _buscar_json(url):
    resposta = requests.get(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}, timeout=TIMEOUT)
    resposta.raise_for_status()
    return resposta.json()


def _percorrer(obj):
    """Percorre estruturas JSON sem pressupor um único envelope de resposta."""
    if isinstance(obj, list):
        for item in obj:
            yield from _percorrer(item)
    elif isinstance(obj, dict):
        yield obj
        for chave in ("data", "dados", "values", "valores", "results", "result", "series", "observations", "items", "value", "resultados"):
            if chave in obj:
                yield from _percorrer(obj[chave])


def _numero(valor):
    try:
        if isinstance(valor, str):
            valor = valor.strip().replace(".", "").replace(",", ".") if "," in valor else valor
        return float(valor)
    except (TypeError, ValueError):
        return None


def _mapa_municipios_ibge():
    dados = _buscar_json(URL_MUNICIPIOS)
    mapa = {}
    for item in dados if isinstance(dados, list) else []:
        nome = item.get("nome")
        ident = str(item.get("id", ""))
        uf = (((item.get("microrregiao") or {}).get("mesorregiao") or {}).get("UF") or {}).get("sigla", "")
        if not uf:
            uf = (((item.get("regiao-imediata") or {}).get("regiao-intermediaria") or {}).get("UF") or {}).get("sigla", "")
        if not uf:
            uf = ((item.get("regiao-intermediaria") or {}).get("UF") or {}).get("sigla", "")
        if nome and ident:
            mapa[ident] = {"municipio": nome, "uf": uf}
    return mapa


def _indice_codigos_municipais_legados(mapa_ibge):
    """Cria uma vez o índice O(1) dos códigos de seis dígitos usados pelo Ipea."""
    indice = {}
    for codigo in mapa_ibge:
        codigo = str(codigo)
        if codigo.isdigit() and len(codigo) == 7:
            legado = codigo[:6]
            if legado in indice:
                indice[legado] = None  # Não resolve prefixos ambíguos.
            else:
                indice[legado] = codigo
    return indice


def _resolver_codigo_municipal(ident, mapa_ibge, indice_legado=None):
    """Resolve o código municipal do Ipea para o código IBGE sem varrer o mapa a cada linha."""
    ident = str(ident)
    if ident in mapa_ibge:
        return ident
    if ident.isdigit() and len(ident) == 6:
        if indice_legado is None:
            indice_legado = _indice_codigos_municipais_legados(mapa_ibge)
        return indice_legado.get(ident)
    return None


def _extrair_observacoes(payload, mapa_ibge):
    """Converte JSON plano ou aninhado em {id_ibge: {ano, valor}}."""
    saida = {}
    indice_legado = _indice_codigos_municipais_legados(mapa_ibge)
    chaves_id = ("regiao_id", "municipio_id", "id_municipio", "codigo_ibge", "ibge_id",
                 "localidade_id", "id_localidade", "territorio_id", "tercodigo", "id")
    chaves_ano = ("ano", "year", "periodo", "period")
    chaves_valor = ("valor", "value", "valor_serie", "taxa")

    def visitar(obj, id_herdado=None):
        if isinstance(obj, list):
            for elemento in obj:
                visitar(elemento, id_herdado)
            return
        if not isinstance(obj, dict):
            return
        item = {str(k).casefold(): v for k, v in obj.items()}
        ident = next((str(item.get(k)) for k in chaves_id if item.get(k) is not None), id_herdado)
        ano_raw = next((item.get(k) for k in chaves_ano if item.get(k) is not None), None)
        valor_raw = next((item.get(k) for k in chaves_valor
                          if item.get(k) is not None and not isinstance(item.get(k), (dict, list))), None)
        if ident and ano_raw is not None and valor_raw is not None and str(valor_raw).strip() != "":
            ident = str(int(ident)) if str(ident).isdigit() else str(ident)
            codigo_resolvido = _resolver_codigo_municipal(ident, mapa_ibge, indice_legado)
            if codigo_resolvido:
                ident = codigo_resolvido
                try:
                    ano = int(str(ano_raw)[:4])
                except (TypeError, ValueError):
                    ano = None
                valor = _numero(valor_raw)
                if ano is not None and valor is not None:
                    atual = saida.get(ident)
                    if atual is None or ano > atual["ano"]:
                        saida[ident] = {"ano": ano, "valor": valor}
        for valor in obj.values():
            if isinstance(valor, (dict, list)):
                visitar(valor, ident)

    visitar(payload)
    return saida

def _obter_bases():
    cache = _carregar_cache()
    hoje = datetime.now().date().isoformat()
    if cache.get("data_consulta") == hoje and cache.get("taxas") and cache.get("municipios"):
        return cache
    try:
        mapa = _mapa_municipios_ibge()
        taxas_payload = _buscar_json(URL_SERIE)
        taxas = _extrair_observacoes(taxas_payload, mapa)
        try:
            numeros_payload = _buscar_json(URL_NUMERO)
            numeros = _extrair_observacoes(numeros_payload, mapa)
        except Exception:
            # A taxa permite a classificação; o número absoluto é complementar.
            numeros = {}
        if not taxas:
            raise ValueError("A API do Ipea respondeu, mas o formato da série municipal não foi reconhecido.")
        resultado = {
            "data_consulta": hoje,
            "fonte": "Ipea/Atlas da Violência — séries 20 e 328; IBGE — API de Localidades",
            "taxas": taxas,
            "numeros": numeros,
            "municipios": mapa,
        }
        _salvar_cache(resultado)
        return resultado
    except Exception as exc:
        # Mantém o último snapshot válido, identificando que é dado anterior.
        if cache.get("taxas") and cache.get("municipios"):
            cache["aviso_atualizacao"] = f"Consulta atual indisponível ({type(exc).__name__}); último snapshot válido mantido."
            return cache
        return {"erro": f"Dados municipais do Atlas/Ipea indisponíveis: {type(exc).__name__}.", "municipios": {}}


def classificar_taxa(taxa):
    """Faixas analíticas ABIR TI para triagem, não classificação oficial."""
    if taxa is None:
        return "Indisponível"
    if taxa <= 10:
        return "Baixo"
    if taxa <= 30:
        return "Médio"
    return "Alto"


def obter_indicador_criminalidade(municipio, uf):
    """Retorna homicídios registrados/taxa para município e último ano disponível."""
    base = _obter_bases()
    if base.get("erro"):
        return {"status": "indisponivel", "mensagem": base["erro"]}
    alvo_nome, alvo_uf = _normalizar(municipio), _normalizar(uf)
    candidatos = []
    for codigo, local in base.get("municipios", {}).items():
        if _normalizar(local.get("municipio")) == alvo_nome and _normalizar(local.get("uf")) == alvo_uf:
            candidatos.append(codigo)
    if not candidatos:
        return {"status": "sem_correspondencia", "mensagem": "Município não localizado na base municipal do IBGE."}
    codigo = candidatos[0]
    taxa = base.get("taxas", {}).get(codigo)
    numero = base.get("numeros", {}).get(codigo)
    if not taxa:
        return {"status": "sem_dado", "mensagem": "Sem taxa municipal disponível na série consultada."}
    ano = taxa["ano"]
    # Só combina contagem e taxa quando o ano coincide.
    quantidade = numero["valor"] if numero and numero["ano"] == ano else None
    return {
        "status": "ok",
        "municipio": municipio,
        "uf": uf,
        "ano": ano,
        "taxa_por_100_mil": taxa["valor"],
        "homicidios_registrados": quantidade,
        "classificacao": classificar_taxa(taxa["valor"]),
        "criterio": "Faixa analítica ABIR TI: baixo até 10; médio acima de 10 até 30; alto acima de 30 homicídios registrados por 100 mil habitantes.",
        "fonte": "Ipea — Atlas da Violência, séries 20 (taxa) e 328 (número); SIM/MS. IBGE — API de Localidades.",
        "url_fonte": "https://www.ipea.gov.br/atlasviolencia/",
        "data_consulta": base.get("data_consulta"),
        "aviso_atualizacao": base.get("aviso_atualizacao", ""),
    }
