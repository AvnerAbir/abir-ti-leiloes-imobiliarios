"""Seleção segura de URLs individuais dos anúncios da ABIR TI."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit


def _url_http(valor: object) -> str:
    url = str(valor or "").strip()
    if not url.startswith(("http://", "https://")):
        return ""
    try:
        partes = urlsplit(url)
        if not partes.hostname or partes.username or partes.password:
            return ""
    except ValueError:
        return ""
    return url


def _host_pertence(host: str, dominio: str) -> bool:
    host = (host or "").casefold().rstrip(".")
    dominio = dominio.casefold().rstrip(".")
    return host == dominio or host.endswith("." + dominio)


def _link_bradesco_individual(valor: object) -> str:
    url = _url_http(valor)
    if not url:
        return ""
    partes = urlsplit(url)
    if not _host_pertence(partes.hostname or "", "vitrinebradesco.com.br"):
        return ""
    caminho = partes.path.rstrip("/")
    if not caminho.startswith("/auctions/"):
        return ""
    slug = caminho[len("/auctions/"):]
    if not slug or "/" in slug or slug in (".", ".."):
        return ""
    return url


def _link_caixa_individual(valor: object, codigo: str) -> str:
    url = _url_http(valor)
    if not url or not codigo:
        return ""
    partes = urlsplit(url)
    host = (partes.hostname or "").casefold()
    caminho = partes.path.rstrip("/")

    if _host_pertence(host, "venda-imoveis.caixa.gov.br"):
        if caminho.casefold() != "/sistema/detalhe-imovel.asp":
            return ""
        parametros = parse_qs(partes.query, keep_blank_values=True)
        valores = {str(v).strip() for lista in parametros.values() for v in lista}
        return url if codigo in valores else ""

    if _host_pertence(host, "imoveisleilaobrasil.com.br"):
        segmentos = [p for p in caminho.split("/") if p]
        if len(segmentos) == 2 and segmentos[0].casefold() == "imovel" and segmentos[1] == codigo:
            return url
    return ""


def link_individual_do_registro(registro: dict) -> str:
    """Retorna somente URL de detalhe individual; rejeita catálogos genéricos."""
    origem = str(registro.get("Site_Origem", "") or "").casefold()
    eh_bradesco = "bradesco" in origem or "vitrine" in origem
    eh_caixa = "caixa" in origem

    campos_prioritarios = (
        "external_listing_url", "Link_Leiloeiro", "Link_Anuncio_Individual",
        "URL_Anuncio_Individual", "listing_url", "Link_Imovel",
    )
    if eh_bradesco:
        for campo in (*campos_prioritarios, "Link"):
            valor = _link_bradesco_individual(registro.get(campo))
            if valor:
                return valor
        slug = str(registro.get("slug", registro.get("Slug", "")) or "").strip()
        if slug.casefold() not in ("", "nan", "none", "null"):
            slug = slug.strip("/")
            if slug and "/" not in slug and "?" not in slug and "#" not in slug:
                return "https://vitrinebradesco.com.br/auctions/" + slug
        return ""

    if eh_caixa:
        codigo = str(registro.get("Codigo_Imovel", "") or "").strip()
        for campo in (*campos_prioritarios, "Link"):
            valor = _link_caixa_individual(registro.get(campo), codigo)
            if valor:
                return valor
        return link_alternativo_do_registro(registro)

    for campo in campos_prioritarios:
        valor = _url_http(registro.get(campo))
        if valor:
            return valor
    return _url_http(registro.get("Link"))


def link_alternativo_do_registro(registro: dict) -> str:
    """Para Caixa, aceita apenas a ficha individual do mesmo código de imóvel."""
    origem = str(registro.get("Site_Origem", "") or "").casefold()
    if "caixa" not in origem:
        return ""
    codigo = str(registro.get("Codigo_Imovel", "") or "").strip()
    if not codigo:
        return ""
    candidatos = (registro.get("Link_Relacao_Leilao"), registro.get("URL_API"))
    for candidato in candidatos:
        url = _link_caixa_individual(candidato, codigo)
        if url and _host_pertence(urlsplit(url).hostname or "", "imoveisleilaobrasil.com.br"):
            return url
    return f"https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel={codigo}" if codigo and not any(candidatos) and not registro.get("Link") else ""
