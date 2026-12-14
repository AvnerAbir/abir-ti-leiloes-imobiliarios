from coleta.links_anuncios import (
    link_individual_do_registro,
    link_alternativo_do_registro,
)


def test_vitrine_bradesco_uses_individual_listing_url():
    registro = {
        "Site_Origem": "Vitrine Bradesco",
        "Codigo_Imovel": "abc-123",
        "Link": "https://vitrinebradesco.com.br/auctions/casa-cidade-rua-1",
    }
    assert link_individual_do_registro(registro) == registro["Link"]


def test_vitrine_bradesco_never_returns_generic_catalog_url():
    registro = {
        "Site_Origem": "Vitrine Bradesco",
        "Codigo_Imovel": "abc-123",
        "Link": "https://vitrinebradesco.com.br/auctions?type=realstate",
    }
    assert link_individual_do_registro(registro) == ""


def test_vitrine_bradesco_rejects_generic_priority_field_and_foreign_host():
    registro = {
        "Site_Origem": "Bradesco",
        "external_listing_url": "https://outro-site.example/auctions/casa-123",
        "Link_Leiloeiro": "https://vitrinebradesco.com.br/auctions",
        "Link": "https://vitrinebradesco.com.br/auctions/casa-123",
    }
    assert link_individual_do_registro(registro) == registro["Link"]


def test_vitrine_bradesco_rejects_spoofed_domain():
    registro = {
        "Site_Origem": "Vitrine Bradesco",
        "Link": "https://vitrinebradesco.com.br.evil.example/auctions/casa-123",
    }
    assert link_individual_do_registro(registro) == ""


def test_vitrine_bradesco_builds_individual_url_only_with_slug():
    registro = {
        "Site_Origem": "Vitrine Bradesco",
        "slug": "casa-exemplo-cidade-uf-123",
        "Link": "https://vitrinebradesco.com.br/",
    }
    assert link_individual_do_registro(registro) == (
        "https://vitrinebradesco.com.br/auctions/casa-exemplo-cidade-uf-123"
    )


def test_caixa_accepts_official_detail_only_when_property_code_matches():
    registro = {
        "Site_Origem": "Caixa",
        "Codigo_Imovel": "1444400631558",
        "Link": (
            "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp"
            "?hdnimovel=1444400631558"
        ),
    }
    assert link_individual_do_registro(registro) == registro["Link"]


def test_caixa_rejects_generic_search_page_and_uses_matching_mirror():
    registro = {
        "Site_Origem": "Caixa",
        "Codigo_Imovel": "1444400631558",
        "Link": "https://venda-imoveis.caixa.gov.br/sistema/busca-imovel.asp",
        "Link_Relacao_Leilao": (
            "https://www.imoveisleilaobrasil.com.br/imovel/1444400631558"
        ),
    }
    assert link_individual_do_registro(registro) == registro["Link_Relacao_Leilao"]


def test_caixa_rejects_official_detail_with_different_code():
    registro = {
        "Site_Origem": "Caixa",
        "Codigo_Imovel": "1444400631558",
        "Link": (
            "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp"
            "?hdnimovel=10012278"
        ),
    }
    assert link_individual_do_registro(registro) == ""


def test_caixa_alternate_is_same_property_and_known_host():
    registro = {
        "Site_Origem": "Caixa",
        "Codigo_Imovel": "1444400631558",
        "Link_Relacao_Leilao": (
            "https://www.imoveisleilaobrasil.com.br/imovel/1444400631558"
        ),
    }
    assert link_alternativo_do_registro(registro) == registro["Link_Relacao_Leilao"]


def test_caixa_rejects_alternate_for_different_property():
    registro = {
        "Site_Origem": "Caixa",
        "Codigo_Imovel": "1444400631558",
        "Link_Relacao_Leilao": (
            "https://www.imoveisleilaobrasil.com.br/imovel/10012278"
        ),
    }
    assert link_alternativo_do_registro(registro) == ""


def test_caixa_rejects_spoofed_mirror_domain():
    registro = {
        "Site_Origem": "Caixa",
        "Codigo_Imovel": "1444400631558",
        "Link_Relacao_Leilao": (
            "https://imoveisleilaobrasil.com.br.evil.example/imovel/1444400631558"
        ),
    }
    assert link_alternativo_do_registro(registro) == ""


def test_other_sources_keep_their_individual_link_and_no_caixa_mirror():
    registro = {
        "Site_Origem": "Portal Seu Imóvel BB",
        "Codigo_Imovel": "10466",
        "Link": "https://www.seuimovelbb.com.br/imovel/id/10466",
        "Link_Relacao_Leilao": "https://www.imoveisleilaobrasil.com.br/imovel/10466",
    }
    assert link_individual_do_registro(registro) == registro["Link"]
    assert link_alternativo_do_registro(registro) == ""
