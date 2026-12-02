"""Geração de relatórios financeiros e geográficos do ABIR TI.

A pesquisa geográfica usa Nominatim/OSM e Overpass. Os resultados são
proximidades cartográficas, não substituem vistorias nem bases oficiais de
criminalidade, risco hidrológico ou situação urbanística.
"""
from __future__ import annotations

import json
import os
import math
import re
import time
from pathlib import Path
from datetime import datetime
from io import BytesIO

import qrcode
import requests
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from relatorios.inteligencia_economica_ibge import adicionar_indicadores_economicos
from relatorios.inteligencia_territorial import adicionar_indicadores_territoriais

PASTA_PROJETO = Path(__file__).resolve().parents[1]
PASTA_CACHE = PASTA_PROJETO / "relatorios" / "cache_geografico"
PASTA_CACHE.mkdir(parents=True, exist_ok=True)
CACHE = PASTA_CACHE / "osm_cache.json"
USER_AGENT = "ABIR-TI-Relatorios/1.0 (+https://github.com/AvnerAbir/abir-ti-leiloes-imobiliarios)"
_ULTIMA_CONSULTA_NOMINATIM = 0.0
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
RAIO_ANALISE_M = 5000  # entorno próximo: até 5 km do ponto cartográfico
LIMITE_POIS_OSM = 1000


def _texto(v):
    if v is None:
        return "Não informado"
    s = str(v).strip()
    return s if s and s.lower() not in {"nan", "none", "null"} else "Não informado"


def _numero(v):
    if v is None:
        return None
    s = re.sub(r"[^0-9,.-]", "", str(v)).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _moeda(v):
    n = _numero(v)
    return "Não informado" if n is None else ("R$ {:,.2f}".format(n).replace(",", "X").replace(".", ",").replace("X", "."))


def _cache_ler():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cache_salvar(dados):
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CACHE)


def _chave(endereco):
    return re.sub(r"\s+", " ", endereco.casefold()).strip()


def _geoapify_api_key():
    """Lê a chave sem gravá-la no código ou no repositório."""
    chave = os.environ.get("GEOAPIFY_API_KEY", "").strip()
    if chave:
        return chave
    try:
        import streamlit as st
        return str(st.secrets.get("GEOAPIFY_API_KEY", "")).strip()
    except Exception:
        return ""


def geocodificar(endereco_completo: str, cache: dict, consultas: list[str] | None = None):
    """Busca progressivamente endereço, rua, bairro e município no Nominatim."""
    consultas = consultas or [endereco_completo]
    consultas = list(dict.fromkeys(x.strip() for x in consultas if x and x.strip()))
    chave_cache = "geo:osm:v3:" + "|".join(_chave(x) for x in consultas)
    if chave_cache in cache and cache[chave_cache] is not None:
        return cache[chave_cache]
    # Resultado negativo antigo não deve impedir novas tentativas após
    # correções no geocodificador ou recuperação do serviço externo.
    if chave_cache in cache and cache[chave_cache] is None:
        cache.pop(chave_cache, None)

    api_key = _geoapify_api_key()
    melhor = None
    precisao_ordem = {"endereco": 4, "rua": 3, "bairro": 2, "municipio": 1}

    try:
        # Mantém Geoapify como primeira opção se houver chave configurada.
        if api_key:
            resposta = requests.get(
                "https://api.geoapify.com/v1/geocode/search",
                params={"text": consultas[0], "format": "geojson",
                        "filter": "countrycode:br", "lang": "pt",
                        "limit": 1, "apiKey": api_key},
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                timeout=(2, 4)
            )
            resposta.raise_for_status()
            features = resposta.json().get("features", [])
            if features:
                feature = features[0]
                props = feature.get("properties", {})
                coords = feature.get("geometry", {}).get("coordinates", [])
                if len(coords) >= 2:
                    resultado = {
                        "lat": float(props.get("lat", coords[1])),
                        "lon": float(props.get("lon", coords[0])),
                        "display_name": props.get("formatted", ""),
                        "provedor": "Geoapify / OpenStreetMap",
                        "precisao": "endereco" if props.get("housenumber") else (
                            "rua" if props.get("street") else (
                                "bairro" if props.get("suburb") or props.get("neighbourhood") else "municipio"
                            )
                        )
                    }
                    cache[chave_cache] = resultado
                    _cache_salvar(cache)
                    return resultado

        global _ULTIMA_CONSULTA_NOMINATIM
        # Tenta cada nível progressivamente. A lista já vem ordenada do
        # endereço completo até município; uma falha não encerra a busca.
        for consulta in consultas:
            espera = 1.1 - (time.time() - _ULTIMA_CONSULTA_NOMINATIM)
            if espera > 0:
                time.sleep(espera)
            resposta = requests.get(
                NOMINATIM,
                params={"q": consulta, "format": "jsonv2",
                        "addressdetails": 1, "countrycodes": "br", "limit": 3},
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                timeout=(4, 12)
            )
            _ULTIMA_CONSULTA_NOMINATIM = time.time()
            resposta.raise_for_status()
            for item in resposta.json():
                addr = item.get("address", {})
                tipo = str(item.get("type", "")).lower()
                addresstype = str(item.get("addresstype", "")).lower()
                if addr.get("house_number") or addresstype == "house" or tipo == "house":
                    precisao = "endereco"
                elif addr.get("road") or addresstype in {"road", "residential", "street"}:
                    precisao = "rua"
                elif (addr.get("suburb") or addr.get("neighbourhood") or addr.get("quarter")
                      or addresstype in {"suburb", "neighbourhood", "quarter"}):
                    precisao = "bairro"
                elif addr.get("city") or addr.get("town") or addr.get("village") or addresstype in {"city", "town", "village"}:
                    precisao = "municipio"
                else:
                    continue
                candidato = {
                    "lat": float(item["lat"]), "lon": float(item["lon"]),
                    "display_name": item.get("display_name", ""),
                    "provedor": "Nominatim / OpenStreetMap",
                    "precisao": precisao
                }
                if melhor is None or precisao_ordem[precisao] > precisao_ordem[melhor["precisao"]]:
                    melhor = candidato
            # Endereço ou rua são suficientes; não desperdiça chamadas.
            if melhor and melhor["precisao"] in {"endereco", "rua"}:
                break

        if melhor:
            cache[chave_cache] = melhor
            _cache_salvar(cache)
            return melhor
        cache[chave_cache] = None
        _cache_salvar(cache)
        return None
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "desconhecido"
        nome = "Geoapify/Nominatim" if api_key else "Nominatim"
        return {"erro": f"{nome} recusou a consulta (HTTP {status})."}
    except requests.RequestException as exc:
        nome = "Geoapify/Nominatim" if api_key else "Nominatim"
        return {"erro": f"Falha de conexão com {nome}: {exc.__class__.__name__}."}

def _distancia_m(lat1, lon1, lat2, lon2):
    raio = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2-lat1)
    dl = math.radians(lon2-lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*raio*math.atan2(math.sqrt(a), math.sqrt(1-a))


def pesquisar_entorno(lat: float, lon: float, cache: dict, raio_m: int = RAIO_ANALISE_M):
    """Consulta pontos de interesse no OpenStreetMap."""
    api_key = _geoapify_api_key()
    provedor = "Geoapify Places" if api_key else "Overpass / OpenStreetMap"
    chave = "poi:v4:%s:%.5f:%.5f:%s" % (provedor, lat, lon, raio_m)
    if chave in cache:
        return cache[chave]
    try:
        if api_key:
            resposta = requests.get(
                "https://api.geoapify.com/v2/places",
                params={
                    "categories": "education.school,education.college,healthcare.hospital,healthcare.clinic,healthcare.pharmacy,commercial.supermarket,commercial.shopping_mall,leisure.park,public_transport.bus,public_transport.train",
                    "filter": "circle:%s,%s,%s" % (lon, lat, raio_m),
                    "limit": LIMITE_POIS_OSM, "apiKey": api_key
                },
                headers={"User-Agent": USER_AGENT}, timeout=(2, 4)
            )
            resposta.raise_for_status()
            achados = []
            for item in resposta.json().get("features", []):
                p = item.get("properties", {})
                coords = item.get("geometry", {}).get("coordinates", [])
                if len(coords) < 2:
                    continue
                tipo = (p.get("categories") or ["serviço"])[0].split(".")[-1]
                distancia = p.get("distance")
                if distancia is None:
                    distancia = _distancia_m(lat, lon, float(coords[1]), float(coords[0]))
                achados.append({"nome": p.get("name") or p.get("address_line1") or tipo,
                                "tipo": tipo, "distancia_m": round(float(distancia))})
        else:
            tags = [
                ("amenity", "school|kindergarten|college|university|hospital|clinic|doctors|dentist|pharmacy|police|fire_station|courthouse|townhall|post_office|bus_station|marketplace"),
                ("shop", "supermarket|convenience|mall|department_store"),
                ("leisure", "park|garden|nature_reserve|playground|sports_centre"),
                ("highway", "bus_stop"),
                ("railway", "station|halt|tram_stop|subway_entrance")
            ]
            partes = []
            for chave_tag, valores in tags:
                partes.append('nwr(around:%s,%s,%s)["%s"~"^(%s)$"];' % (raio_m, lat, lon, chave_tag, valores))
            consulta = "[out:json][timeout:60];(" + "".join(partes) + ");out center tags " + str(LIMITE_POIS_OSM) + ";"
            resposta = None
            ultimo_erro = None
            for endpoint in OVERPASS_ENDPOINTS:
                try:
                    tentativa = requests.post(
                        endpoint, data={"data": consulta},
                        headers={"User-Agent": USER_AGENT}, timeout=(5, 35)
                    )
                    tentativa.raise_for_status()
                    resposta = tentativa
                    break
                except requests.RequestException as exc:
                    ultimo_erro = exc
            if resposta is None:
                if ultimo_erro:
                    raise ultimo_erro
                raise requests.ConnectionError("Nenhum servidor Overpass respondeu.")
            achados = []
            vistos = set()
            for item in resposta.json().get("elements", []):
                p = item.get("tags", {})
                centro = item.get("center", {})
                la = item.get("lat", centro.get("lat"))
                lo = item.get("lon", centro.get("lon"))
                if la is None or lo is None:
                    continue
                tipo = p.get("amenity") or p.get("shop") or p.get("leisure") or p.get("highway") or "serviço"
                nome = p.get("name") or p.get("brand") or tipo.replace("_", " ").title()
                ident = (nome.casefold(), round(float(la), 5), round(float(lo), 5))
                if ident in vistos:
                    continue
                vistos.add(ident)
                achados.append({"nome": nome, "tipo": tipo,
                                "distancia_m": round(_distancia_m(lat, lon, float(la), float(lo)))})
        achados.sort(key=lambda x: x["distancia_m"])
        resultado = {"itens": achados, "raio_m": raio_m,
                     "limite_resultados": LIMITE_POIS_OSM,
                     "resultado_pode_ser_parcial": len(achados) >= LIMITE_POIS_OSM,
                     "fonte": provedor + " / OpenStreetMap",
                     "data_consulta": datetime.now().isoformat(timespec="seconds")}
        cache[chave] = resultado
        _cache_salvar(cache)
        return resultado
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "desconhecido"
        return {"erro": "%s recusou a consulta (HTTP %s)." % (provedor, status), "itens": []}
    except requests.RequestException as exc:
        return {"erro": "Falha de conexão com %s: %s." % (provedor, exc.__class__.__name__), "itens": []}



def enriquecer_geografia(imovel: dict, cache: dict, consultar: bool = True):
    rua_original = _texto(imovel.get("Endereco"))
    bairro = _texto(imovel.get("Bairro"))
    municipio = _texto(imovel.get("Municipio"))
    estado = _texto(imovel.get("Estado"))
    endereco = ", ".join(x for x in [rua_original, bairro, municipio, estado, "Brasil"]
                         if x and x != "Não informado")

    if not consultar:
        return {"endereco_consultado": endereco, "status": "Pesquisa geográfica não solicitada", "itens": []}

    # Tenta endereço completo, depois a rua sem número, depois bairro e município.
    rua_sem_numero = re.sub(
        r"(?i)(?:,?\s*(?:n[ºo.]?|número)\s*)?\s+\d+[A-Za-z]?(?:\s*[-/]\s*\w+)?(?=\s*(?:,|$))",
        "", rua_original
    ).strip(" ,")
    consultas = []
    if rua_original != "Não informado":
        consultas.append(", ".join(x for x in [rua_original, bairro, municipio, estado, "Brasil"] if x and x != "Não informado"))
    if rua_sem_numero and rua_sem_numero.casefold() != rua_original.casefold():
        consultas.append(", ".join(x for x in [rua_sem_numero, bairro, municipio, estado, "Brasil"] if x and x != "Não informado"))
    if bairro != "Não informado":
        consultas.append(", ".join(x for x in [bairro, municipio, estado, "Brasil"] if x and x != "Não informado"))
    if municipio != "Não informado":
        consultas.append(", ".join(x for x in [municipio, estado, "Brasil"] if x and x != "Não informado"))

    geo = geocodificar(endereco, cache, consultas)
    if not geo:
        return {
            "endereco_consultado": endereco,
            "status": "Não foi possível localizar o endereço, a rua, o bairro ou o município nas consultas cartográficas.",
            "nivel_localizado": "nenhum", "itens": []
        }
    if geo.get("erro"):
        return {"endereco_consultado": endereco, "status": geo["erro"], "itens": []}

    precisao = geo.get("precisao", "municipio")
    rotulos = {
        "endereco": "Endereço localizado pelo cadastro cartográfico (número não necessariamente confirmado em campo)",
        "rua": "Rua localizada; número do imóvel não localizado",
        "bairro": "Rua não localizada; bairro identificado",
        "municipio": "Rua e bairro não localizados; somente o município foi identificado"
    }
    # Não consulta POIs em centroide municipal para evitar sugerir proximidade enganosa.
    if precisao == "municipio":
        return {
            "endereco_consultado": endereco, "status": rotulos[precisao],
            "nivel_localizado": precisao, "mapa": geo.get("display_name", ""),
            "itens": [], "fonte": geo.get("provedor", "OpenStreetMap")
        }

    entorno = pesquisar_entorno(geo["lat"], geo["lon"], cache, raio_m=RAIO_ANALISE_M)
    return {
        "endereco_consultado": endereco, "status": rotulos[precisao],
        "nivel_localizado": precisao, "mapa": geo.get("display_name", ""),
        "referencia_bairro": bairro, "referencia_rua": rua_original, **entorno
    }

def _add_bullet(doc, texto):
    doc.add_paragraph(texto, style="List Bullet")


def _adicionar_hyperlink(paragrafo, texto, url):
    """Adiciona um hyperlink clicável ao documento Word."""
    rel_id = paragrafo.part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)

    run = OxmlElement("w:r")
    propriedades = OxmlElement("w:rPr")
    cor = OxmlElement("w:color")
    cor.set(qn("w:val"), "0563C1")
    propriedades.append(cor)
    sublinhado = OxmlElement("w:u")
    sublinhado.set(qn("w:val"), "single")
    propriedades.append(sublinhado)
    run.append(propriedades)

    texto_xml = OxmlElement("w:t")
    texto_xml.text = texto
    run.append(texto_xml)
    hyperlink.append(run)
    paragrafo._p.append(hyperlink)


def _adicionar_link_e_qrcode(doc, url):
    """Inclui link clicável e QR Code para o anúncio individual."""
    paragrafo = doc.add_paragraph("Anúncio: ")
    _adicionar_hyperlink(paragrafo, "Abrir anúncio do imóvel", url)

    imagem_qr = qrcode.make(url)
    buffer_qr = BytesIO()
    imagem_qr.save(buffer_qr, format="PNG")
    buffer_qr.seek(0)

    paragrafo_qr = doc.add_paragraph("QR Code para acesso direto ao anúncio:")
    paragrafo_qr.alignment = WD_ALIGN_PARAGRAPH.LEFT
    doc.add_picture(buffer_qr, width=Cm(3.2))



def _pintar_celula(celula, cor):
    propriedades = celula._tc.get_or_add_tcPr()
    sombreado = OxmlElement("w:shd")
    sombreado.set(qn("w:fill"), cor)
    propriedades.append(sombreado)


def _formatar_tabela(tabela, larguras=None):
    tabela.style = "Table Grid"
    tabela.autofit = True
    for linha in tabela.rows:
        for indice, celula in enumerate(linha.cells):
            celula.vertical_alignment = 1
            if larguras and indice < len(larguras):
                celula.width = Cm(larguras[indice])


def _adicionar_tabela_imovel(doc, row):
    campos = [
        ("🏠 Tipo de imóvel", _texto(row.get("Tipo_Imovel"))),
        ("📍 Localização", f"{_texto(row.get('Bairro'))} — {_texto(row.get('Municipio'))}/{_texto(row.get('Estado'))}"),
        ("🧭 Endereço", _texto(row.get("Endereco"))),
        ("🏢 Portal / modalidade", f"{_texto(row.get('Site_Origem'))} / {_texto(row.get('Modalidade'))}"),
        ("💰 Avaliação", _moeda(row.get("Valor_Avaliacao"))),
        ("🔨 1ª praça", _moeda(row.get("Valor_Primeira_Praca"))),
        ("📅 Data da 1ª praça", _texto(row.get("Data_Primeira_Praca"))),
        ("🔨 2ª praça", _moeda(row.get("Valor_Segunda_Praca"))),
        ("📅 Data da 2ª praça", _texto(row.get("Data_Segunda_Praca"))),
        ("💵 Lance inicial", _moeda(row.get("Lance_Inicial"))),
        ("📅 Data do lance", _texto(row.get("Data_Lance_Inicial"))),
        ("📐 Área do terreno", _texto(row.get("Area_Terreno"))),
        ("📏 Área construída", _texto(row.get("Area_Construida"))),
        ("🔑 Ocupação", _texto(row.get("Ocupacao"))),
        ("📄 Matrícula", _texto(row.get("Matricula"))),
        ("⚖️ Processo", _texto(row.get("Processo"))),
        ("🆔 Código do imóvel", _texto(row.get("Codigo_Imovel"))),
    ]
    tabela = doc.add_table(rows=0, cols=2)
    _formatar_tabela(tabela, [5.0, 12.0])
    for rotulo, valor in campos:
        celulas = tabela.add_row().cells
        celulas[0].text = rotulo
        celulas[1].text = valor
        _pintar_celula(celulas[0], "EAF0F5")
        for run in celulas[0].paragraphs[0].runs:
            run.bold = True
            run.font.color.rgb = RGBColor(20, 43, 70)
    return tabela


def gerar_relatorio(df, consultar_geografia: bool = True, limite_geografia: int | None = None) -> bytes:
    """Gera relatório DOCX com fichas visuais, tabelas e referências rastreáveis."""
    registros = df.fillna("").to_dict(orient="records")
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin, sec.bottom_margin = Cm(1.6), Cm(1.6)
    sec.left_margin, sec.right_margin = Cm(1.7), Cm(1.7)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(9)
    normal.font.color.rgb = RGBColor(38, 55, 70)

    titulo = doc.add_heading("RELATÓRIO DE INTELIGÊNCIA IMOBILIÁRIA — ABIR TI", 0)
    titulo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    titulo.runs[0].font.color.rgb = RGBColor(20, 43, 70)
    p = doc.add_paragraph(
        f"Gerado em {datetime.now().strftime('%d/%m/%Y às %H:%M')} | Imóveis incluídos: {len(registros)}"
    )
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.add_heading("1. Análise financeira consolidada", level=1)
    avaliacoes, ofertas, descontos = [], [], []
    for row in registros:
        av = _numero(row.get("Valor_Avaliacao"))
        lance = _numero(row.get("Lance_Inicial"))
        p1 = _numero(row.get("Valor_Primeira_Praca"))
        p2 = _numero(row.get("Valor_Segunda_Praca"))
        referencia = lance if lance is not None and lance > 0 else (
            p1 if p1 is not None and p1 > 0 else p2
        )
        if referencia is not None:
            ofertas.append(referencia)
        if av is not None and av > 0:
            avaliacoes.append(av)
            if referencia is not None:
                descontos.append((av - referencia) / av * 100)

    resumo = doc.add_table(rows=0, cols=2)
    _formatar_tabela(resumo, [8.0, 9.0])
    indicadores = [
        ("🏘️ Imóveis analisados", str(len(registros))),
        ("📊 Com avaliação numérica", str(len(avaliacoes))),
        ("💲 Com preço de referência", str(len(ofertas))),
        ("📉 Com valores comparáveis", str(len(descontos))),
        ("📉 Deságio médio indicativo", f"{sum(descontos)/len(descontos):.2f}%" if descontos else "Não calculável"),
    ]
    for rotulo, valor in indicadores:
        cells = resumo.add_row().cells
        cells[0].text, cells[1].text = rotulo, valor
        _pintar_celula(cells[0], "EAF0F5")
        cells[0].paragraphs[0].runs[0].bold = True

    doc.add_paragraph(
        "Critério: o preço de referência prioriza lance inicial; na ausência, usa 1ª praça e depois 2ª praça. "
        "O deságio é uma comparação aritmética com a avaliação informada, não uma avaliação independente."
    )
    pares_pracas = [
        (_numero(row.get("Valor_Primeira_Praca")), _numero(row.get("Valor_Segunda_Praca")))
        for row in registros
    ]
    pares_pracas = [(a, b) for a, b in pares_pracas if a is not None and b is not None and a > 0]
    if pares_pracas:
        reducoes = [(a - b) / a * 100 for a, b in pares_pracas]
        doc.add_paragraph(
            f"Comparação entre praças: {len(pares_pracas)} imóveis com ambos os valores; "
            f"redução média publicada de {sum(reducoes)/len(reducoes):.2f}%."
        )
        doc.add_paragraph(
            "A diferença entre 1ª e 2ª praça não representa deságio sobre valor de mercado nem garantia de venda."
        )

    doc.add_heading("2. Fichas individualizadas", level=1)
    correspondencias = {}
    import sqlite3
    banco_geo = PASTA_PROJETO / "relatorios" / "base_geografica.db"
    if banco_geo.exists():
        try:
            with sqlite3.connect(banco_geo) as con:
                dados_geo = con.execute(
                    "SELECT codigo_imovel, municipio, logradouro, nome_via_osm, classificacao FROM correspondencias_vias"
                ).fetchall()
            correspondencias = {str(x[0]): x[1:] for x in dados_geo}
        except sqlite3.Error as erro:
            print(f"AVISO: base geográfica: {erro}")

    cache = _cache_ler()
    cache_economico = {}
    cache_criminalidade = {}

    def adicionar_resumo_criminalidade(doc, row):
        municipio = _texto(row.get("Municipio"))
        uf = _texto(row.get("Estado"))
        chave = (municipio.casefold(), uf.casefold())
        if chave not in cache_criminalidade:
            try:
                from relatorios.inteligencia_criminalidade import obter_indicador_criminalidade
                cache_criminalidade[chave] = obter_indicador_criminalidade(municipio, uf)
            except Exception as exc:
                cache_criminalidade[chave] = {
                    "status": "indisponivel",
                    "mensagem": f"Consulta indisponível ({type(exc).__name__})."
                }
        dado = cache_criminalidade[chave]
        doc.add_heading("🛡️ Segurança pública e violência letal", level=3)
        tabela = doc.add_table(rows=0, cols=2)
        _formatar_tabela(tabela, [5.0, 12.0])
        if dado.get("status") == "ok":
            taxa = dado.get("taxa_por_100_mil")
            taxa_txt = f"{taxa:.1f}".replace(".", ",") if taxa is not None else "Não disponível"
            quantidade = dado.get("homicidios_registrados")
            quantidade_txt = str(int(quantidade)) if quantidade is not None else "Não disponível"
            linhas = [
                ("🛡️ Classificação analítica ABIR TI", dado.get("classificacao", "Indisponível")),
                ("⚠️ Taxa de homicídios", f"{taxa_txt} por 100 mil habitantes"),
                ("📊 Homicídios registrados", quantidade_txt),
                ("📅 Ano de referência", str(dado.get("ano", "—"))),
            ]
            for rotulo, valor in linhas:
                cells = tabela.add_row().cells
                cells[0].text, cells[1].text = rotulo, valor
                _pintar_celula(cells[0], "EAF0F5")
                cells[0].paragraphs[0].runs[0].bold = True
            try:
                from relatorios.inteligencia_territorial import consultar_municipio
                seguranca, _desastres, _fontes = consultar_municipio(municipio, uf)
                if seguranca is not None and not seguranca.empty:
                    doc.add_paragraph("📋 Outros registros municipais disponíveis (SINESP):")
                    for _, item in seguranca.sort_values("periodo", ascending=False).head(3).iterrows():
                        ocorr = "não informado" if item.get("total_ocorrencias") is None else str(item.get("total_ocorrencias"))
                        vit = "não informado" if item.get("total_vitimas") is None else str(item.get("total_vitimas"))
                        doc.add_paragraph(
                            f"📌 {item.get('periodo')} — {item.get('evento')}: {ocorr} ocorrências; {vit} vítimas.",
                            style="List Bullet"
                        )
                    fonte_sinesp = doc.add_paragraph("Fonte: MJSP/SINESP VDE — ")
                    _adicionar_hyperlink(
                        fonte_sinesp, "consultar base oficial",
                        "https://www.gov.br/mj/pt-br/assuntos/sua-seguranca/seguranca-publica/estatistica/download/dnsp-base-de-dados"
                    )
            except Exception:
                pass
            doc.add_paragraph(
                "Faixas analíticas ABIR TI (não oficiais): baixo até 10; médio acima de 10 até 30; "
                "alto acima de 30 homicídios registrados por 100 mil habitantes. "
                "O indicador mede violência letal municipal, não toda a criminalidade nem ocorrências no endereço."
            )
            fonte = doc.add_paragraph("Fonte: Ipea — Atlas da Violência, séries municipais 20 (taxa) e 328 (número); SIM/MS. ")
            _adicionar_hyperlink(fonte, "Consultar Atlas da Violência", dado.get("url_fonte", "https://www.ipea.gov.br/atlasviolencia/"))
            doc.add_paragraph(
                "Consulta: " + str(dado.get("data_consulta", "—")) +
                (". " + dado["aviso_atualizacao"] if dado.get("aviso_atualizacao") else "")
            )
        else:
            cells = tabela.add_row().cells
            cells[0].text = "📊 Indicador municipal"
            cells[1].text = dado.get("mensagem", "Dados indisponíveis; classificação não atribuída.")
            _pintar_celula(cells[0], "EAF0F5")
            cells[0].paragraphs[0].runs[0].bold = True
            doc.add_paragraph("Nenhuma classificação foi atribuída porque não há dado municipal válido disponível.")

    for i, row in enumerate(registros, 1):
        if i > 1:
            doc.add_page_break()
        cabecalho = doc.add_heading(
            f"Imóvel {i:03d} — código {_texto(row.get('Codigo_Imovel'))}", level=2
        )
        cabecalho.runs[0].font.color.rgb = RGBColor(20, 43, 70)

        adicionar_indicadores_economicos(doc, row, cache_economico)
        adicionar_resumo_criminalidade(doc, row)
        adicionar_indicadores_territoriais(doc, row)

        doc.add_heading("Dados do imóvel", level=3)
        _adicionar_tabela_imovel(doc, row)

        av = _numero(row.get("Valor_Avaliacao"))
        ref = _numero(row.get("Lance_Inicial"))
        if ref is None or ref <= 0:
            ref = _numero(row.get("Valor_Primeira_Praca"))
        if ref is None or ref <= 0:
            ref = _numero(row.get("Valor_Segunda_Praca"))
        if av is not None and av > 0 and ref is not None:
            doc.add_paragraph(
                f"📉 Deságio indicativo sobre a avaliação: {(av-ref)/av*100:.2f}%"
            )

        link = _texto(row.get("Link"))
        if link.startswith(("http://", "https://")):
            _adicionar_link_e_qrcode(doc, link)
        else:
            doc.add_paragraph("🔗 Link direto do anúncio não disponível na base.")

        if consultar_geografia:
            doc.add_heading("Realidade geográfica do entorno", level=3)
            geo = enriquecer_geografia(
                row, cache,
                limite_geografia is None or i <= limite_geografia
            )
            doc.add_paragraph(f"📍 Endereço pesquisado: {geo.get('endereco_consultado', '')}")
            doc.add_paragraph(f"🧭 Resultado da localização: {geo.get('status', 'Não consultado')}")
            doc.add_paragraph(
                "Área de pesquisa: até 5 km do ponto cartográfico identificado. "
                "Distâncias em linha reta; não equivalem a tempo de deslocamento."
            )
            nivel = geo.get("nivel_localizado")
            if nivel == "bairro":
                doc.add_paragraph(
                    "Atenção: a rua não foi encontrada. As proximidades são referências do bairro, não do endereço exato."
                )
            elif nivel == "municipio":
                doc.add_paragraph(
                    "Atenção: somente o município foi localizado. Não são atribuídas proximidades ao imóvel."
                )
            elif nivel == "rua":
                doc.add_paragraph(
                    "Atenção: a rua foi identificada, mas o número do imóvel não foi confirmado."
                )
            if geo.get("mapa"):
                doc.add_paragraph(f"Referência cartográfica: {geo['mapa']}")
            itens = geo.get("itens", [])
            if itens:
                doc.add_paragraph(
                    "Fonte: OpenStreetMap. A base representa apenas locais cadastrados e não é inventário completo."
                )
                if geo.get("resultado_pode_ser_parcial"):
                    doc.add_paragraph(
                        "ATENÇÃO: limite de resultados atingido; a listagem pode estar incompleta."
                    )
                grupos = {
                    "🏥 Saúde": {"hospital", "clinic", "doctors", "dentist"},
                    "💊 Farmácias": {"pharmacy"},
                    "🛍️ Comércio": {"mall", "department_store"},
                    "🌳 Parques e áreas verdes": {"park", "garden", "nature_reserve", "playground", "sports_centre", "pitch"},
                    "🎓 Escolas e universidades": {"school", "college", "university", "kindergarten"},
                    "🛒 Supermercados e mercados": {"supermarket", "convenience", "marketplace"},
                    "🚌 Transporte público": {"ponto de ônibus", "transporte público", "bus_stop", "bus_station", "station", "halt", "tram_stop", "subway_entrance"},
                    "🏛️ Serviços públicos": {"police", "fire_station", "courthouse", "townhall", "post_office"},
                }
                tabela_geo = doc.add_table(rows=1, cols=2)
                tabela_geo.rows[0].cells[0].text = "Categoria"
                tabela_geo.rows[0].cells[1].text = "Equipamentos encontrados (até 5 km)"
                for cell in tabela_geo.rows[0].cells:
                    _pintar_celula(cell, "142B46")
                    for run in cell.paragraphs[0].runs:
                        run.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)
                for rotulo, tipos in grupos.items():
                    grupo = [x for x in itens if x.get("tipo") in tipos]
                    if grupo:
                        nomes = "; ".join(
                            f"{x.get('nome', 'Serviço')} ({x.get('distancia_m', '?')} m)"
                            for x in grupo[:5]
                        )
                    else:
                        nomes = "Nenhum registro desta categoria retornado pelo OpenStreetMap"
                    cells = tabela_geo.add_row().cells
                    cells[0].text, cells[1].text = rotulo, nomes
                _formatar_tabela(tabela_geo, [5.0, 12.0])
            elif geo.get("erro"):
                doc.add_paragraph(
                    "Consulta cartográfica indisponível. Isso não permite concluir que não existam serviços no entorno."
                )
            elif nivel == "municipio":
                doc.add_paragraph(
                    "Não foram calculadas proximidades pontuais porque somente o município foi localizado."
                )
            else:
                doc.add_paragraph(
                    "Não foi possível localizar endereço, rua ou bairro para calcular proximidades."
                )

    doc.add_heading("3. Conclusão e limitações", level=1)
    doc.add_paragraph(
        "Este relatório organiza dados cadastrais, indicadores econômicos e estatísticas municipais, "
        "além de referências cartográficas de serviços próximos quando disponíveis. Dados municipais "
        "não representam ocorrências no endereço específico. O documento não constitui laudo de avaliação, "
        "parecer jurídico, vistoria ou recomendação de investimento. Validar edital, matrícula, débitos, "
        "ocupação e condições locais antes de qualquer lance."
    )
    doc.add_paragraph(
        "Fontes: IBGE/SIDRA e API de Localidades; Ipea/Atlas da Violência (séries municipais de homicídios registrados, SIM/MS); "
        "MJSP/SINESP VDE quando houver base municipal integrada; OpenStreetMap (Nominatim/Overpass), sob consulta e cache."
    )
    for section in doc.sections:
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer.add_run("ABIR TI | Relatório de Inteligência Imobiliária")
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
