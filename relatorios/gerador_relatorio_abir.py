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

import requests
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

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
RAIO_ANALISE_M = 20000  # 20 km a partir do ponto geocodificado do imóvel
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
    if chave_cache in cache:
        return cache[chave_cache]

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
                timeout=8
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
        for consulta in consultas[:2]:
            espera = 1.1 - (time.time() - _ULTIMA_CONSULTA_NOMINATIM)
            if espera > 0:
                time.sleep(espera)
            resposta = requests.get(
                NOMINATIM,
                params={"q": consulta, "format": "jsonv2",
                        "addressdetails": 1, "countrycodes": "br", "limit": 3},
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                timeout=8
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
                headers={"User-Agent": USER_AGENT}, timeout=8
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
                ("amenity", "school|kindergarten|college|university|hospital|clinic|doctors|dentist|pharmacy|bank|police|fuel|bus_station|marketplace"),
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
                        headers={"User-Agent": USER_AGENT}, timeout=(4, 12)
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



def _analisar_edital(row):
    """Localiza links de edital e tenta extrair texto de PDFs sem bloquear o relatório."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin
    from io import BytesIO
    links = []
    for coluna, valor in row.items():
        if valor and ("edital" in str(coluna).casefold() or "documento" in str(coluna).casefold()):
            valor = str(valor).strip()
            if valor.startswith(("http://", "https://")):
                links.append(valor)
    pagina = str(row.get("Link", "")).strip()
    if pagina.startswith(("http://", "https://")):
        try:
            resposta = requests.get(pagina, headers={"User-Agent": USER_AGENT}, timeout=(3, 6))
            resposta.raise_for_status()
            class ParserLinks(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.links = []
                def handle_starttag(self, tag, attrs):
                    if tag.lower() == "a":
                        href = dict(attrs).get("href", "")
                        if href and ("edital" in href.casefold() or ".pdf" in href.casefold()):
                            self.links.append(urljoin(pagina, href))
            parser = ParserLinks()
            parser.feed(resposta.text[:1500000])
            links.extend(parser.links)
        except Exception:
            pass
    links = list(dict.fromkeys(x for x in links if x.startswith(("http://", "https://"))))[:5]
    textos = []
    status = "Nenhum link de edital/documento identificado nos campos ou na página do anúncio."
    for url in links:
        try:
            resposta = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(3, 8))
            resposta.raise_for_status()
            if len(resposta.content) > 12000000:
                status = "Documento localizado, mas excede 12 MB para extração automática."
                continue
            if "pdf" not in resposta.headers.get("Content-Type", "").casefold() and not url.casefold().endswith(".pdf"):
                continue
            from pypdf import PdfReader
            leitor = PdfReader(BytesIO(resposta.content))
            texto = " ".join((pagina_pdf.extract_text() or "") for pagina_pdf in leitor.pages[:50])
            texto = " ".join(texto.split())
            if texto:
                textos.append((url, texto[:3500]))
                status = "Texto extraído de PDF acessível."
            else:
                status = "PDF localizado, mas sem camada de texto extraível (possível digitalização)."
        except ImportError:
            status = "PDF localizado; extração indisponível porque pypdf não está instalado."
        except Exception:
            status = "Link identificado, mas o portal não permitiu acesso ou extração automática."
    return links, textos, status


def gerar_relatorio(df, consultar_geografia: bool = True, limite_geografia: int | None = None) -> bytes:
    """Gera relatório DOCX a partir das linhas filtradas no painel."""
    registros = df.fillna("").to_dict(orient="records")
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.8)
    sec.left_margin, sec.right_margin = Cm(2), Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(9)

    titulo = doc.add_heading("RELATÓRIO DE INTELIGÊNCIA IMOBILIÁRIA — ABIR TI", 0)
    titulo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph(f"Gerado em {datetime.now().strftime('%d/%m/%Y às %H:%M')} | Imóveis incluídos: {len(registros)}")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.add_heading("1. Análise financeira consolidada", level=1)
    avaliacoes, ofertas, descontos = [], [], []
    for row in registros:
        av = _numero(row.get("Valor_Avaliacao"))
        lance = _numero(row.get("Lance_Inicial"))
        p1 = _numero(row.get("Valor_Primeira_Praca"))
        p2 = _numero(row.get("Valor_Segunda_Praca"))
        referencia = lance if lance is not None else (p1 if p1 is not None else p2)
        if referencia is not None:
            ofertas.append(referencia)
        if av is not None and av > 0:
            avaliacoes.append(av)
            if referencia is not None:
                descontos.append((av - referencia) / av * 100)
    doc.add_paragraph(f"Imóveis analisados: {len(registros)}")
    doc.add_paragraph(f"Imóveis com avaliação numérica: {len(avaliacoes)}")
    doc.add_paragraph(f"Imóveis com preço de referência numérico: {len(ofertas)}")
    doc.add_paragraph(f"Imóveis com avaliação e preço de referência comparáveis: {len(descontos)}")
    if descontos:
        doc.add_paragraph(f"Deságio médio indicativo: {sum(descontos)/len(descontos):.2f}%")
        doc.add_paragraph(f"Deságio mediano indicativo: {sorted(descontos)[len(descontos)//2]:.2f}%")
    else:
        doc.add_paragraph("Não há dados numéricos suficientes para calcular deságio.")
    doc.add_paragraph("Critério: (avaliação − preço de referência) ÷ avaliação. O preço de referência prioriza lance inicial; na ausência, usa 1ª praça e depois 2ª praça. Conferir as condições do edital e custos adicionais antes de decisão de investimento.")

    doc.add_heading("2. Fichas individualizadas", level=1)
    # INTEGRACAO GEOGRAFICA ABIR TI
    correspondencias = {}
    import sqlite3
    banco_geo = PASTA_PROJETO / 'relatorios' / 'base_geografica.db'
    if banco_geo.exists():
        try:
            with sqlite3.connect(banco_geo) as con:
                dados_geo = con.execute('SELECT codigo_imovel, municipio, logradouro, nome_via_osm, classificacao FROM correspondencias_vias').fetchall()
            correspondencias = {str(x[0]): x[1:] for x in dados_geo}
        except sqlite3.Error as erro:
            print(f'AVISO: base geografica: {erro}')
    cache = _cache_ler()
    cache_economico = {}
    for i, row in enumerate(registros, 1):
        doc.add_heading(f"Imóvel {i:03d} — código {_texto(row.get('Codigo_Imovel'))}", level=2)
        adicionar_indicadores_economicos(doc, row, cache_economico)
        # Indicadores municipais de segurança/desastres não são repetidos como se fossem dados do raio local.
        doc.add_paragraph(f"{_texto(row.get('Tipo_Imovel'))} | {_texto(row.get('Bairro'))} | {_texto(row.get('Municipio'))}/{_texto(row.get('Estado'))}")
        doc.add_paragraph(f"Endereço: {_texto(row.get('Endereco'))}")
        if consultar_geografia:
            codigo_geo = _texto(row.get('Codigo_Imovel'))
            referencia_geo = correspondencias.get(codigo_geo)
            estado_geo = _texto(row.get('Estado')).strip().upper()
            if referencia_geo:
                municipio_geo, logradouro_geo, via_osm, classificacao_geo = referencia_geo
                doc.add_paragraph('Referência geográfica: IBGE + OpenStreetMap')
                doc.add_paragraph(f'Logradouro no cadastro: {logradouro_geo}')
                doc.add_paragraph(f'Via correspondente no OpenStreetMap: {via_osm}')
                doc.add_paragraph('Precisão: logradouro identificado; coordenada exata do imóvel não confirmada.')
            elif estado_geo in ('GO', 'GOIAS', 'GOIÁS'):
                doc.add_paragraph('Referência geográfica: logradouro não identificado na base consultada.')
            else:
                doc.add_paragraph('Sem correspondência histórica na base geográfica; consulte o resultado da pesquisa cartográfica atual abaixo.')
        doc.add_paragraph(f"Origem/modalidade: {_texto(row.get('Site_Origem'))} / {_texto(row.get('Modalidade'))}")
        doc.add_paragraph(f"Avaliação: {_moeda(row.get('Valor_Avaliacao'))} | 1ª praça: {_moeda(row.get('Valor_Primeira_Praca'))} | 2ª praça: {_moeda(row.get('Valor_Segunda_Praca'))} | Lance inicial: {_moeda(row.get('Lance_Inicial'))}")
        av = _numero(row.get("Valor_Avaliacao"))
        ref = _numero(row.get("Lance_Inicial")) or _numero(row.get("Valor_Primeira_Praca")) or _numero(row.get("Valor_Segunda_Praca"))
        if av and av > 0 and ref is not None:
            doc.add_paragraph(f"Deságio indicativo sobre a avaliação: {(av-ref)/av*100:.2f}%")
        doc.add_paragraph(f"Ocupação informada na fonte: {_texto(row.get('Ocupacao'))} | Matrícula: {_texto(row.get('Matricula'))}")
        links_edital, textos_edital, status_edital = _analisar_edital(row)
        doc.add_heading("Edital e documentos", level=3)
        doc.add_paragraph(status_edital)
        for url_edital in links_edital:
            doc.add_paragraph("Documento: " + url_edital, style="List Bullet")
        for url_edital, trecho_edital in textos_edital:
            doc.add_paragraph("Trecho extraído de " + url_edital)
            doc.add_paragraph(trecho_edital)
        link = _texto(row.get("Link"))
        if link.startswith("http"):
            doc.add_paragraph(f"Anúncio: {link}")

        if consultar_geografia:
            doc.add_heading("Realidade geográfica do entorno", level=3)
            geo = enriquecer_geografia(row, cache, consultar_geografia and (limite_geografia is None or i <= limite_geografia))
            doc.add_paragraph(f"Endereço pesquisado: {geo.get('endereco_consultado', '')}")
            doc.add_paragraph(f"Resultado da localização: {geo.get('status', 'Não consultado')}")
            doc.add_paragraph("Recorte da pesquisa de proximidade: raio de 20 km a partir do ponto geográfico identificado para este imóvel (área circular aproximada de 1.256,6 km²).")
            if geo.get('nivel_localizado') == 'bairro':
                doc.add_paragraph('Atenção: a rua não foi encontrada no cadastro cartográfico. As proximidades abaixo são referências do bairro, não do endereço exato do imóvel.')
            elif geo.get('nivel_localizado') == 'municipio':
                doc.add_paragraph('Atenção: a rua e o bairro não foram encontrados. A localização ficou restrita ao município; por isso, não são atribuídas proximidades ao imóvel.')
            elif geo.get('nivel_localizado') == 'rua':
                doc.add_paragraph('Atenção: a rua foi identificada, mas o número do imóvel não foi confirmado. As proximidades são referências da via.')
            if geo.get("mapa"):
                doc.add_paragraph(f"Referência cartográfica: {geo['mapa']}")
            itens = geo.get("itens", [])
            if itens:
                doc.add_paragraph("Fonte: OpenStreetMap. Distâncias calculadas em linha reta a partir do ponto geocodificado. A base representa apenas locais cadastrados no OSM; a consulta pode retornar até 1.000 registros e não é um inventário completo.")
                if geo.get("resultado_pode_ser_parcial"):
                    doc.add_paragraph("ATENÇÃO: o limite de 1.000 resultados foi atingido. A listagem pode estar incompleta; não deve ser interpretada como inventário de todos os serviços existentes no raio.")
                grupos = {
                    "Hospitais e unidades de saúde": {"hospital", "clinic", "doctors", "dentist"},
                    "Farmácias": {"pharmacy"},
                    "Shoppings e centros comerciais": {"mall", "department_store"},
                    "Parques e áreas verdes": {"park", "garden", "nature_reserve", "playground", "sports_centre", "pitch"},
                    "Escolas e universidades": {"school", "college", "university", "kindergarten"},
                    "Supermercados e mercados": {"supermarket", "convenience", "marketplace"},
                    "Transporte público": {"ponto de ônibus", "transporte público", "bus_stop", "bus_station", "station", "halt", "tram_stop", "subway_entrance"},
                    "Serviços públicos": {"bank", "police", "fuel"},
                }
                for rotulo, tipos in grupos.items():
                    grupo = [x for x in itens if x["tipo"] in tipos]
                    if grupo:
                        nomes = "; ".join(f"{x['nome']} ({x['distancia_m']} m)" for x in grupo[:5])
                        _add_bullet(doc, f"{rotulo}: {nomes}.")
                    else:
                        _add_bullet(doc, f"{rotulo}: nenhum equipamento desta categoria foi retornado entre os registros consultados do OpenStreetMap no raio de 20 km; isso não prova inexistência.")
            elif geo.get("erro"):
                doc.add_paragraph("Consulta do OpenStreetMap indisponível. Não é possível concluir que não existam serviços no entorno. Detalhe técnico: %s" % geo["erro"])
            elif "raio_m" in geo:
                doc.add_paragraph("A consulta do OpenStreetMap foi concluída, mas não retornou pontos de interesse dentro do raio de 20 km. Isso não comprova inexistência de serviços; significa apenas que nenhum objeto correspondente às categorias pesquisadas foi retornado pela base.")
            elif geo.get('nivel_localizado') == 'municipio':
                doc.add_paragraph('Não foram calculadas proximidades pontuais porque somente o município foi localizado.')
            else:
                doc.add_paragraph('Não foi possível localizar endereço, rua ou bairro para calcular proximidades.')
        if i < len(registros):
            doc.add_page_break()

    doc.add_heading("3. Conclusão e limitações", level=1)
    if consultar_geografia:
        doc.add_paragraph("Este relatório organiza os dados existentes na base do ABIR TI e apresenta indicadores financeiros indicativos e pesquisa cartográfica de proximidade, quando disponível. Não constitui laudo de avaliação, parecer jurídico, vistoria ou recomendação de investimento. Validar edital, matrícula, débitos, ocupação e condições locais antes de qualquer lance.")
        doc.add_paragraph("Fonte geográfica: OpenStreetMap (Nominatim e Overpass API), quando disponível. Os dados são consultados sob demanda e armazenados em cache local para reduzir chamadas repetidas.")
    else:
        doc.add_paragraph("Este relatório apresenta os dados cadastrais e indicadores econômicos municipais disponíveis. A pesquisa geográfica de endereço e proximidade não foi solicitada e, portanto, não integra este documento. Não constitui laudo de avaliação, parecer jurídico, vistoria ou recomendação de investimento. Validar edital, matrícula, débitos, ocupação e condições locais antes de qualquer lance.")
    for section in doc.sections:
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer.add_run("ABIR TI | Relatório gerado automaticamente")
    from io import BytesIO
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
