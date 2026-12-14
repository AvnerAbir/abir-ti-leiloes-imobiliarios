"""Seleção segura de URLs individuais dos anúncios da ABIR TI."""
from __future__ import annotations

from urllib.parse import urlsplit


def _url_http(valor: object) -> str:
    url = str(valor or "").strip()
    if not url.startswith(("http://", "https://")):
        return ""
    partes = urlsplit(url)
    if not partes.netloc:
        return ""
    return url


def link_individual_do_registro(registro: dict) -> str:
    """Retorna somente URL individual; nunca devolve catálogo genérico."""
    origem = str(registro.get("Site_Origem", "") or "").casefold()
    eh_bradesco = "bradesco" in origem or "vitrine" in origem

    campos_prioritarios = (
        "external_listing_url", "Link_Leiloeiro", "Link_Anuncio_Individual",
        "URL_Anuncio_Individual", "listing_url", "Link_Imovel",
    )
    for campo in campos_prioritarios:
        valor = _url_http(registro.get(campo))
        if not valor:
            continue
        partes = urlsplit(valor)
        caminho = partes.path.rstrip("/")
        if eh_bradesco and "vitrinebradesco.com.br" in partes.netloc.casefold():
            if not caminho.startswith("/auctions/") or caminho.casefold() == "/auctions":
                continue
        return valor

    link = _url_http(registro.get("Link"))
    if eh_bradesco:
        if link:
            partes = urlsplit(link)
            if "vitrinebradesco.com.br" in partes.netloc.casefold():
                caminho = partes.path.rstrip("/")
                if caminho.startswith("/auctions/") and caminho.casefold() != "/auctions":
                    return link
        slug = str(registro.get("slug", registro.get("Slug", "")) or "").strip()
        if slug.casefold() not in ("", "nan", "none"):
            slug = slug.lstrip("/")
            if slug and "?" not in slug and "#" not in slug:
                return "https://vitrinebradesco.com.br/auctions/" + slug
        return ""

    return link


def link_alternativo_do_registro(registro: dict) -> str:
    """Para Caixa, usa espelho individual como alternativa ao detalhe oficial."""
    origem = str(registro.get("Site_Origem", "") or "").casefold()
    if "caixa" not in origem:
        return ""
    codigo = str(registro.get("Codigo_Imovel", "") or "").strip()
    if not codigo:
        return ""
    candidatos = (
        registro.get("Link_Relacao_Leilao"),
        registro.get("URL_API"),
    )
    for candidato in candidatos:
        url = _url_http(candidato)
        if not url:
            continue
        partes = urlsplit(url)
        host = partes.netloc.casefold()
        caminho = partes.path.rstrip("/")
        # Aceita apenas ficha individual do integrador conhecido e com o
        # código do imóvel no caminho; nunca apresenta página de pesquisa.
        if host.endswith("imoveisleilaobrasil.com.br") and caminho.endswith("/" + codigo):
            return url
    return ""
