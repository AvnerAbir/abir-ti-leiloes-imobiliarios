"""Relatório HTML leve do ABIR TI, inspirado na arquitetura navegável do modelo PETRO.

Usa os imóveis selecionados e consulta indicadores econômicos municipais no IBGE.
Não executa geocodificação nem pesquisa de equipamentos no entorno.
Mapas e anúncios são links externos, evitando consultas cartográficas demoradas.
"""
from __future__ import annotations

from datetime import datetime
from html import escape
from io import BytesIO
import base64

import qrcode
from urllib.parse import quote_plus
import re


def _txt(value):
    if value is None:
        return "Não informado"
    value = str(value).strip()
    if not value or value.casefold() in {"nan", "none", "null"}:
        return "Não informado"
    return value


def _num(value):
    if value is None:
        return None
    raw = re.sub(r"[^0-9,.-]", "", str(value)).strip()
    if not raw:
        return None
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _money(value):
    number = _num(value)
    if number is None:
        return "Não informado"
    return "R$ " + f"{number:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _e(value):
    return escape(_txt(value), quote=True)


def gerar_relatorio_html(df):
    """Retorna um relatório HTML autocontido, sem geocodificação ou dependências extras."""
    records = df.fillna("").to_dict(orient="records")
    records.sort(key=lambda row: (_txt(row.get("Municipio")).casefold(), _txt(row.get("Estado")).casefold()))
    generated = datetime.now().strftime("%d/%m/%Y às %H:%M")
    total = len(records)

    ufs = {}
    fontes = {}
    avaliados = []
    referencias = []
    descontos = []
    for row in records:
        uf = _txt(row.get("Estado"))
        ufs[uf] = ufs.get(uf, 0) + 1
        fonte = _txt(row.get("Site_Origem"))
        fontes[fonte] = fontes.get(fonte, 0) + 1
        av = _num(row.get("Valor_Avaliacao"))
        p1 = _num(row.get("Valor_Primeira_Praca"))
        p2 = _num(row.get("Valor_Segunda_Praca"))
        lance = _num(row.get("Lance_Inicial"))
        ref = lance if lance is not None and lance > 0 else (p1 if p1 is not None and p1 > 0 else p2)
        if av is not None and av > 0:
            avaliados.append(av)
            if ref is not None:
                descontos.append((av - ref) / av * 100)
        if ref is not None:
            referencias.append(ref)

    total_avaliacao = sum(avaliados)
    total_referencia = sum(referencias)
    desconto_medio = sum(descontos) / len(descontos) if descontos else None

    def bar_rows(data):
        if not data:
            return '<p class="muted">Sem dados para esta distribuição.</p>'
        max_value = max(data.values()) or 1
        pieces = []
        for label, value in sorted(data.items(), key=lambda item: (-item[1], item[0]))[:15]:
            width = max(2, value / max_value * 100)
            pieces.append(
                '<div class="bar-row"><span>' + _e(label) + '</span>'
                '<div class="bar-track"><i style="width:' + f'{width:.1f}' + '%"></i></div>'
                '<b>' + str(value) + '</b></div>'
            )
        return "".join(pieces)

    # Indicadores econômicos: consulta uma vez por município, mesmo que haja
    # vários imóveis da mesma cidade no relatório.
    economicos = []
    economicos_por_municipio = {}
    municipios_unicos = sorted({
        (_txt(row.get("Municipio")), _txt(row.get("Estado")))
        for row in records
        if _txt(row.get("Municipio")) != "Não informado"
        and _txt(row.get("Estado")) != "Não informado"
    })
    cache_economico = {}
    try:
        from relatorios.inteligencia_economica_ibge import (
            obter_uf, localizar_municipio, buscar_pib,
            buscar_pib_per_capita, formatar_numero, informacao_cache
        )
    except Exception:
        obter_uf = localizar_municipio = buscar_pib = buscar_pib_per_capita = formatar_numero = informacao_cache = None

    for municipio, estado in municipios_unicos:
        uf = obter_uf(estado) if obter_uf else None
        codigo = None
        pib = per_capita = None
        erro_consulta = False
        if uf:
            try:
                codigo = localizar_municipio(municipio, uf, cache_economico)
                if codigo:
                    try:
                        pib = buscar_pib(codigo, cache_economico)
                    except Exception:
                        erro_consulta = True
                    try:
                        per_capita = buscar_pib_per_capita(codigo, cache_economico)
                    except Exception:
                        erro_consulta = True
            except Exception:
                erro_consulta = True

        def linha_economica(icone, indicador, valor, ano="—"):
            return (
                "<tr><td class='econ-icon'>" + icone + "</td><th>" + _e(indicador)
                + "</th><td>" + _e(valor) + "</td><td>" + _e(ano) + "</td></tr>"
            )

        linhas = [
            linha_economica("🏙️", "Município", municipio + "/" + (uf or estado)),
            linha_economica("🆔", "Código IBGE", codigo or "Não localizado"),
        ]
        if pib:
            valor_pib = "R$ " + formatar_numero(pib["pib_mil_reais"] / 1000) + " milhões"
            linhas.append(linha_economica("💹", "PIB municipal", valor_pib, pib.get("ano", "—")))
        else:
            linhas.append(linha_economica("💹", "PIB municipal", "Indisponível", "—"))
        if per_capita:
            valor_pc = "R$ " + formatar_numero(per_capita["pib_per_capita"])
            linhas.append(linha_economica("💰", "PIB per capita", valor_pc, per_capita.get("ano", "—")))
        else:
            linhas.append(linha_economica("💰", "PIB per capita", "Indisponível", "—"))

        if informacao_cache:
            for rotulo, chave in [
                ("PIB municipal", f"ibge_pib_municipal:{codigo}"),
                ("PIB per capita", f"ibge_pib_per_capita:{codigo}"),
            ]:
                info_cache = informacao_cache(chave)
                if info_cache:
                    texto_consulta = "Consultado em " + info_cache["data"]
                    if info_cache["vencido"]:
                        texto_consulta += " — dado anterior mantido; atualização IBGE pendente"
                    linhas.append(linha_economica("🗓️", "Consulta: " + rotulo, texto_consulta, "—"))

        notas = (
            "<p class='econ-source'>PIB municipal: IBGE/SIDRA, tabela 5938, variável 37. "
            "Abrangência municipal; valores a preços correntes.</p>"
            "<p class='econ-source'>PIB per capita: IBGE, indicador 47001. "
            "Abrangência municipal; valor por habitante.</p>"
            "<p class='econ-source'>O PIB per capita é uma média por habitante e não representa "
            "a renda efetivamente recebida por cada morador.</p>"
        )
        if erro_consulta:
            notas += "<p class='muted'>Uma ou mais consultas ao IBGE não responderam. Os valores indisponíveis não foram estimados.</p>"
        cartao_economico = (
            "<article class='econ-card'><h3>🏛️ " + _e(municipio) + "/" + _e(uf or estado) + "</h3>"
            "<table class='econ-table'><thead><tr><th colspan='2'>Indicador</th><th>Resultado</th><th>Ano</th></tr></thead>"
            "<tbody>" + "".join(linhas) + "</tbody></table>" + notas + "</article>"
        )
        economicos.append(cartao_economico)
        economicos_por_municipio[(municipio, estado)] = cartao_economico

    # Segurança pública: uma consulta por município, reutilizada em todas as fichas.
    criminalidade_por_municipio = {}
    registros_sinesp_por_municipio = {}
    desastres_por_municipio = {}
    try:
        from relatorios.inteligencia_criminalidade import obter_indicador_criminalidade
    except Exception:
        obter_indicador_criminalidade = None
    try:
        from relatorios.inteligencia_territorial import consultar_municipio
    except Exception:
        consultar_municipio = None

    for municipio, estado in municipios_unicos:
        if obter_indicador_criminalidade:
            try:
                criminalidade_por_municipio[(municipio, estado)] = obter_indicador_criminalidade(municipio, estado)
            except Exception as exc:
                criminalidade_por_municipio[(municipio, estado)] = {
                    "status": "indisponivel", "mensagem": f"Consulta indisponível ({type(exc).__name__})."
                }
        else:
            criminalidade_por_municipio[(municipio, estado)] = {
                "status": "indisponivel", "mensagem": "Módulo de criminalidade indisponível."
            }
        if consultar_municipio:
            try:
                seguranca, desastres, _fontes = consultar_municipio(municipio, estado)
                if seguranca is not None and not seguranca.empty:
                    registros_sinesp_por_municipio[(municipio, estado)] = (
                        seguranca.sort_values("periodo", ascending=False).head(4).to_dict(orient="records")
                    )
                if desastres is not None and not desastres.empty:
                    desastres_por_municipio[(municipio, estado)] = (
                        desastres.sort_values("ano", ascending=False).to_dict(orient="records")
                    )
                else:
                    desastres_por_municipio[(municipio, estado)] = []
            except Exception:
                registros_sinesp_por_municipio[(municipio, estado)] = []
                desastres_por_municipio[(municipio, estado)] = []

    def cartao_desastres(municipio, estado):
        """Resume recorrência municipal sem despejar uma tabela extensa no dossiê."""
        registros = desastres_por_municipio.get((municipio, estado), [])
        grupos = {}
        for item in registros:
            tipo = _txt(item.get("tipo_desastre"))
            ano_num = _num(item.get("ano"))
            if tipo == "Não informado" or ano_num is None:
                continue
            ano = int(ano_num)
            grupo = grupos.setdefault(tipo, {
                "anos": set(), "registros": 0, "mortos": 0, "feridos": 0,
                "desabrigados": 0, "desalojados": 0, "danos": 0.0,
                "tem_danos": False,
            })
            grupo["anos"].add(ano)
            grupo["registros"] += 1
            for campo in ("mortos", "feridos", "desabrigados", "desalojados"):
                valor = _num(item.get(campo))
                if valor is not None:
                    grupo[campo] += valor
            danos = _num(item.get("valor_danos"))
            if danos is not None:
                grupo["danos"] += danos
                grupo["tem_danos"] = True

        if not grupos:
            # Sem ocorrências disponíveis: não ocupa espaço com um cartão vazio.
            return ""

        linhas = []
        for tipo, grupo in sorted(grupos.items(), key=lambda par: par[0].casefold()):
            anos = sorted(grupo["anos"])
            if len(anos) == 1:
                recorrencia = "registro identificado apenas em " + str(anos[0])
            else:
                intervalos = [anos[i] - anos[i - 1] for i in range(1, len(anos))]
                menor, maior = min(intervalos), max(intervalos)
                if menor == maior:
                    recorrencia = "intervalo observado de aproximadamente " + str(menor) + " ano(s)"
                else:
                    recorrencia = "intervalos observados entre " + str(menor) + " e " + str(maior) + " anos"
            anos_txt = ", ".join(str(ano) for ano in anos)
            impactos = []
            for campo, rotulo in (
                ("mortos", "óbitos"), ("feridos", "feridos"),
                ("desabrigados", "desabrigados"), ("desalojados", "desalojados")
            ):
                valor = grupo[campo]
                if valor > 0:
                    impactos.append(str(int(valor)) + " " + rotulo)
            resumo_impactos = (" Impactos acumulados registrados: " + ", ".join(impactos) + ".") if impactos else ""
            danos_txt = ""
            if grupo["tem_danos"] and grupo["danos"] > 0:
                danos_txt = " Danos materiais informados (soma dos registros): " + _money(grupo["danos"]) + "."
            impactos_txt = resumo_impactos + danos_txt
            linhas.append(
                "<li><b>" + _e(tipo) + ":</b> " + str(grupo["registros"])
                + " registro(s), nos anos " + _e(anos_txt) + "; " + _e(recorrencia) + "."
                + (escape(impactos_txt, quote=True) if impactos_txt else "") + "</li>"
            )

        return (
            "<article class='calamity-card'>"
            "<div class='calamity-title'><b>🌧️ Histórico municipal de calamidades e desastres</b>"
            "<span>" + _e(municipio + "/" + estado) + "</span></div>"
            "<ul class='calamity-summary'>" + "".join(linhas) + "</ul>"
            "<p class='crime-source'>Fonte: MIDR — Atlas Digital de Desastres. "
            "<a href='https://atlasdigital.mdr.gov.br/paginas/downloads.xhtml'>Consultar base oficial</a>. "
            "A recorrência é calculada pelos anos com registros disponíveis, não é previsão de novos eventos. "
            "Os dados são municipais e não demonstram que o imóvel específico tenha sido atingido.</p>"
            "</article>"
        )

    def cartao_criminalidade(dado, municipio, estado):
        registros = registros_sinesp_por_municipio.get((municipio, estado), [])
        if dado.get("status") != "ok":
            mensagem = dado.get("mensagem", "Indicador municipal não disponível.")
            linhas_sinesp = ""
            if registros:
                linhas_sinesp = "<div class='crime-records'><b>📋 Registros municipais disponíveis (SINESP)</b><ul>"
                for item in registros:
                    ocorr = item.get("total_ocorrencias")
                    vit = item.get("total_vitimas")
                    valor_ocorr = _num(ocorr)
                    valor_vit = _num(vit)
                    ocorr_txt = "não informado" if valor_ocorr is None else f"{valor_ocorr:,.0f}".replace(",", ".")
                    vit_txt = "não informado" if valor_vit is None else f"{valor_vit:,.0f}".replace(",", ".")
                    linhas_sinesp += "<li>" + _e(item.get("periodo")) + " — " + _e(item.get("evento")) + ": " + ocorr_txt + " ocorrências; " + vit_txt + " vítimas</li>"
                linhas_sinesp += "</ul><small>Fonte: MJSP/SINESP VDE — <a href='https://www.gov.br/mj/pt-br/assuntos/sua-seguranca/seguranca-publica/estatistica/download/dnsp-base-de-dados' target='_blank' rel='noopener'>consultar base oficial</a>.</small></div>"
            return (
                "<article class='crime-card crime-na'>"
                "<div class='crime-head'><span class='crime-icon'>🛡️</span><div><b>Segurança pública municipal</b>"
                "<small>" + _e(municipio + "/" + estado) + "</small></div></div>"
                "<p class='muted'>" + _e(mensagem) + "</p>"
                "<p class='crime-source'>Sem taxa municipal de homicídios válida: nenhuma classificação foi atribuída.</p>"
                + linhas_sinesp + "</article>"
            )
        taxa = _num(dado.get("taxa_por_100_mil"))
        taxa_txt = f"{taxa:.1f}".replace(".", ",") if taxa is not None else "N/D"
        quantidade = _num(dado.get("homicidios_registrados"))
        quantidade_txt = str(int(quantidade)) if quantidade is not None else "N/D"
        classe = dado.get("classificacao", "Indisponível")
        classe_css = {"Baixo": "baixo", "Médio": "medio", "Alto": "alto"}.get(classe, "na")
        aviso = dado.get("aviso_atualizacao", "")
        registros = registros_sinesp_por_municipio.get((municipio, estado), [])
        linhas_sinesp = ""
        if registros:
            linhas_sinesp = "<div class='crime-records'><b>📋 Outros registros municipais disponíveis (SINESP)</b><ul>"
            for item in registros:
                ocorr = item.get("total_ocorrencias")
                vit = item.get("total_vitimas")
                valor_ocorr = _num(ocorr)
                valor_vit = _num(vit)
                ocorr_txt = "não informado" if valor_ocorr is None else f"{valor_ocorr:,.0f}".replace(",", ".")
                vit_txt = "não informado" if valor_vit is None else f"{valor_vit:,.0f}".replace(",", ".")
                linhas_sinesp += "<li>" + _e(item.get("periodo")) + " — " + _e(item.get("evento")) + ": " + ocorr_txt + " ocorrências; " + vit_txt + " vítimas</li>"
            linhas_sinesp += "</ul></div>"
        return (
            "<article class='crime-card'>"
            "<div class='crime-head'><span class='crime-icon'>🛡️</span><div><b>Panorama de violência letal</b>"
            "<small>" + _e(municipio + "/" + estado) + " · referência " + _e(dado.get("ano", "—")) + "</small></div>"
            "<span class='crime-badge " + classe_css + "'>" + _e(classe) + "</span></div>"
            "<div class='crime-stats'><div><span>⚠️ Taxa de homicídios</span><strong>" + taxa_txt
            + "</strong><small>por 100 mil habitantes</small></div><div><span>📊 Homicídios registrados</span><strong>"
            + quantidade_txt + "</strong><small>ocorrências no ano</small></div></div>"
            "<p class='crime-source'>Classificação analítica ABIR TI: baixo até 10; médio acima de 10 até 30; alto acima de 30 homicídios registrados por 100 mil habitantes. Não é classificação oficial e não representa toda a criminalidade.</p>"
            "<p class='crime-source'>Indicador agregado do município: não descreve ocorrências na rua, no bairro ou no endereço do imóvel.</p>"
            "<p class='crime-source'>Fonte: Ipea — Atlas da Violência, séries municipais de homicídios registrados; SIM/MS. "
            "<a href='" + _e(dado.get("url_fonte", "https://www.ipea.gov.br/atlasviolencia/")) + "' target='_blank' rel='noopener'>Consultar fonte</a>. "
            + _e("Consulta: " + str(dado.get("data_consulta", "—"))) + "</p>"
            + linhas_sinesp
            + ("<p class='muted'>" + _e(aviso) + "</p>" if aviso else "")
            + "</article>"
        )

    fichas = []
    ultima_cidade = None
    for index, row in enumerate(records, 1):
        municipio = _txt(row.get("Municipio"))
        estado = _txt(row.get("Estado"))
        cidade_atual = (municipio, estado)
        if cidade_atual != ultima_cidade:
            fichas.append("<div class='city-group'><h3>📍 " + _e(municipio) + "/" + _e(estado) + "</h3></div>")
            ultima_cidade = cidade_atual
        endereco = ", ".join(
            value for value in [
                _txt(row.get("Endereco")), _txt(row.get("Bairro")),
                municipio, estado, "Brasil",
            ] if value != "Não informado"
        )
        map_url = "https://www.google.com/maps/search/?api=1&query=" + quote_plus(endereco)
        link = _txt(row.get("Link"))
        link_html = (
            '<a class="action" href="' + _e(link) + '" target="_blank" rel="noopener noreferrer">🔗 Abrir anúncio original</a>'
            if link.startswith(("https://", "http://")) else
            '<span class="muted">Link do anúncio não informado na base</span>'
        )
        link_visivel = (
            '<p class="url-visible"><b>Endereço direto:</b><br><a target="_blank" rel="noopener noreferrer" href="' + _e(link)
            + '">' + _e(link) + '</a></p>'
            if link.startswith(("https://", "http://")) else ""
        )
        map_html = '<a target="_blank" rel="noopener noreferrer" href="' + _e(map_url) + '">📍 Consultar localização no mapa</a>'
        campos = [
            ("🏠 Tipo de imóvel", row.get("Tipo_Imovel")),
            ("📍 Município / UF", municipio + "/" + estado),
            ("🧭 Bairro", row.get("Bairro")),
            ("🏡 Endereço", row.get("Endereco")),
            ("🏢 Portal / modalidade", _txt(row.get("Site_Origem")) + " / " + _txt(row.get("Modalidade"))),
            ("📐 Área do terreno", row.get("Area_Terreno")),
            ("📏 Área construída", row.get("Area_Construida")),
            ("💰 Avaliação", _money(row.get("Valor_Avaliacao"))),
            ("🔨 1ª praça", _money(row.get("Valor_Primeira_Praca"))),
            ("📅 Data da 1ª praça", row.get("Data_Primeira_Praca")),
            ("🔨 2ª praça", _money(row.get("Valor_Segunda_Praca"))),
            ("📅 Data da 2ª praça", row.get("Data_Segunda_Praca")),
            ("💵 Lance inicial", _money(row.get("Lance_Inicial"))),
            ("📅 Data do lance", row.get("Data_Lance_Inicial")),
            ("🔑 Ocupação informada", row.get("Ocupacao")),
            ("📄 Matrícula", row.get("Matricula")),
            ("⚖️ Processo", row.get("Processo")),
            ("🆔 Código do imóvel", row.get("Codigo_Imovel")),
            ("📋 Classificação cadastral", row.get("Classificacao")),
        ]
        linhas_dados = "".join(
            '<tr><th>' + _e(label) + '</th><td>' + _e(value) + '</td></tr>'
            for label, value in campos
        )
        qr_html = ""
        if link.startswith(("https://", "http://")):
            try:
                qr = qrcode.make(link)
                buffer = BytesIO()
                qr.save(buffer, format="PNG")
                qr_b64 = base64.b64encode(buffer.getvalue()).decode("ascii")
                qr_html = (
                    '<div class="qr-panel"><div><b>QR Code do anúncio</b>'
                    '<p class="muted">Aponte a câmera do celular para abrir o anúncio original.</p></div>'
                    '<img alt="QR Code para o anúncio" src="data:image/png;base64,' + qr_b64 + '"></div>'
                )
            except Exception:
                qr_html = '<p class="muted">QR Code indisponível; utilize o link do anúncio.</p>'

        cartao_economico = economicos_por_municipio.get((municipio, estado), "")
        cartao_desastre = cartao_desastres(municipio, estado)
        cartao_crime = cartao_criminalidade(criminalidade_por_municipio.get((municipio, estado), {}), municipio, estado)
        cartao_geografico = (
            "<article class='geo-card'><b>📍 Localização do imóvel</b>"
            "<p>" + _e(endereco) + "</p><p>" + map_html + "</p>"
            "<small>O mapa utiliza o endereço cadastrado; a precisão depende da qualidade da localização informada no anúncio.</small></article>"
        )
        titulo_imovel = (
            "Imóvel " + f"{index:03d}" + " — código " + _e(row.get("Codigo_Imovel"))
        )
        fichas.append(
            '<article class="property" id="imovel-' + str(index) + '">'
            '<div class="property-head"><span class="eyebrow">FICHA INDIVIDUALIZADA</span>'
            '<h3>' + titulo_imovel + '</h3>'
            '<p>' + _e(row.get("Tipo_Imovel")) + ' · ' + _e(municipio) + '/' + _e(estado) + '</p></div>'
            '<div class="property-body">'
            '<h4>🏠 Dados e condições do imóvel</h4>'
            '<table class="details"><tbody>' + linhas_dados + '</tbody></table>'
            '<div class="links">' + link_html + '<span> · </span>' + map_html + '</div>'
            + link_visivel
            + qr_html
            + '<h4>📍 Contexto geográfico</h4>' + cartao_geografico
            + '<h4>💹 Contexto econômico municipal</h4>' + cartao_economico
            + ('<h4>🌧️ Síntese de calamidades e desastres</h4>' + cartao_desastre if cartao_desastre else '')
            + '<h4>🛡️ Segurança pública</h4>' + cartao_crime
            + '</div></article>'
        )

    # A síntese municipal também aparece no sumário econômico; cada dossiê mantém sua própria cópia.
    return """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Relatório de Inteligência Imobiliária | ABIR TI</title>
<style>
:root{--navy:#142b46;--teal:#006b70;--green:#7db61c;--ink:#263746;--muted:#68798a;--line:#dce4eb;--paper:#f3f6f8}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.55 Arial, sans-serif}
.wrap{max-width:1100px;margin:auto;padding:28px 22px 60px}.cover{background:linear-gradient(135deg,#142b46,#006b70);color:white;padding:54px 48px;border-radius:16px;margin-bottom:22px}
.brand{font-size:14px;letter-spacing:3px;font-weight:bold;color:#bce5df}.cover h1{font-size:34px;line-height:1.15;margin:16px 0}.cover p{color:#e1eeee;margin:6px 0}.stamp{font-size:13px;color:#d0e1e4}
nav,.panel,.property{background:white;border:1px solid var(--line);border-radius:13px;padding:22px;margin:18px 0}
nav h2,.section h2{color:var(--navy);margin:0 0 14px}nav a{display:inline-block;color:var(--teal);text-decoration:none;font-weight:bold;margin:5px 18px 5px 0}
.section{margin-top:32px;scroll-margin-top:16px}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.kpi{background:white;border:1px solid var(--line);border-radius:12px;padding:18px}.kpi small{display:block;color:var(--muted)}.kpi strong{display:block;color:var(--navy);font-size:25px;margin-top:5px}
.econ-card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px;margin:14px 0}
.crime-card{background:#fbfcfd;border:1px solid var(--line);border-left:4px solid var(--teal);border-radius:10px;padding:14px 16px;margin:10px 0 18px}
.calamity-card,.geo-card{background:#fbfcfd;border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0 18px}
.calamity-title{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;color:var(--navy)}
.calamity-title span,.calamity-card small,.geo-card small{color:var(--muted);font-size:12px}
.table-scroll{width:100%;overflow-x:auto}.calamity-table{min-width:640px;font-size:13px}
.calamity-table th,.calamity-table td{padding:8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
.url-visible{font-size:12px;overflow-wrap:anywhere;margin:10px 0 18px}.url-visible a{color:var(--teal);text-decoration:underline}
.geo-card p{margin:7px 0}
.crime-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.crime-head>div{flex:1}.crime-head small{display:block;color:var(--muted);font-size:12px}
.crime-icon{font-size:25px}.crime-badge{padding:5px 11px;border-radius:20px;font-size:12px;font-weight:bold;background:#e8eef1;color:var(--navy)}
.crime-badge.baixo{background:#e5f2e9;color:#21643a}.crime-badge.medio{background:#fff2d8;color:#855900}.crime-badge.alto{background:#fbe5e5;color:#982f2f}
.crime-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:14px 0}
.crime-stats>div{background:white;border:1px solid var(--line);border-radius:8px;padding:10px}
.crime-stats span,.crime-stats small{display:block;color:var(--muted);font-size:12px}.crime-stats strong{display:block;font-size:24px;color:var(--navy)}
.crime-source{font-size:11px;color:var(--muted);margin:6px 0}.crime-records{font-size:12px;margin-top:10px}.crime-records ul{margin:5px 0;padding-left:20px}.crime-records li{margin:3px 0}.crime-na{border-left-color:#aab5bf}.econ-card h3{color:var(--navy);margin:0 0 12px}.econ-table th,.econ-table td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left}.econ-table thead th{background:#edf4f4;color:var(--navy)}.econ-table tbody th{font-weight:600;color:#526578;background:#f8fafb}.econ-icon{width:42px;font-size:20px}.econ-source{font-size:12px;color:var(--muted);margin:7px 0 0}
.bar-row{display:grid;grid-template-columns:130px 1fr 34px;gap:10px;align-items:center;margin:10px 0}.bar-track{height:11px;background:#e8eef1;border-radius:20px;overflow:hidden}.bar-track i{display:block;height:100%;background:var(--teal);border-radius:20px}
table{width:100%;border-collapse:collapse}.details th,.details td{padding:9px 11px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}.details th{width:31%;color:#526578;background:#f7f9fa;font-weight:600}
.city-group{margin:28px 0 10px;padding:13px 18px;background:#e8f0f2;border-left:5px solid var(--teal);border-radius:8px}.city-group h3{margin:0;color:var(--navy);font-size:19px}.calamity-summary{margin:12px 0;padding-left:20px}.calamity-summary li{margin:8px 0}.property{padding:0;overflow:hidden}.property-head{background:#edf4f4;padding:18px 22px}.property-head h3{margin:4px 0;color:var(--navy)}.property-head p{margin:4px 0;color:var(--muted)}.property-body{padding:18px 22px}.property-body h4{color:var(--navy);margin:22px 0 10px}.property-body .econ-card{margin:10px 0 18px}.qr-panel{display:flex;align-items:center;gap:20px;padding:15px 0;border-top:1px solid var(--line);margin-top:12px}.qr-panel img{width:130px;height:130px;object-fit:contain}.qr-panel p{margin:5px 0}.eyebrow{font-size:11px;letter-spacing:1.5px;color:var(--teal);font-weight:bold}.details{padding:8px 20px}.links{padding:15px 22px 20px}.action{display:inline-block;background:var(--teal);color:white!important;padding:9px 14px;border-radius:7px;text-decoration:none;font-weight:bold}.links a{color:var(--teal);font-weight:bold}.muted{color:var(--muted)}.note{background:#fff8e8;border-left:4px solid #d7a43b;padding:14px 16px;border-radius:5px}
footer{text-align:center;color:var(--muted);font-size:12px;margin-top:35px}
@media(max-width:650px){.wrap{padding:12px}.cover{padding:32px 24px}.cover h1{font-size:27px}.bar-row{grid-template-columns:95px 1fr 25px}.details th{width:38%}}
@media print{body{background:white}.wrap{max-width:none;padding:0}.cover{border-radius:0;break-after:page}nav{break-after:page}.property{break-inside:avoid}.econ-card{break-inside:avoid}.action{background:white;color:var(--teal)!important;border:1px solid var(--teal)}a{color:inherit}}
</style>
</head>
<body><main class="wrap">
<header class="cover"><div class="brand">ABIR TI · INTELIGÊNCIA EM LEILÕES IMOBILIÁRIOS</div>
<h1>Relatório de Inteligência Imobiliária</h1><p>Pesquisa selecionada de oportunidades imobiliárias</p>
<div class="stamp">Gerado em """ + generated + """ · Imóveis incluídos: """ + str(total) + """</div></header>
<nav><h2>Navegação</h2>
<a href="#resumo">1. Sumário executivo</a><a href="#financeiro">2. Inteligência financeira</a>
<a href="#distribuicao">3. Distribuição territorial</a><a href="#fontes">4. Portais de origem</a><a href="#dossies">5. Dossiês por município</a></nav>
<section class="section" id="resumo"><h2>1. Sumário executivo</h2><div class="kpis">
<div class="kpi"><small>Imóveis selecionados</small><strong>""" + str(total) + """</strong></div>
<div class="kpi"><small>Com avaliação numérica</small><strong>""" + str(len(avaliados)) + """</strong></div>
<div class="kpi"><small>Com preço de referência</small><strong>""" + str(len(referencias)) + """</strong></div>
<div class="kpi"><small>Deságio médio indicativo</small><strong>""" + (f"{desconto_medio:.1f}%".replace(".", ",") if desconto_medio is not None else "N/D") + """</strong></div>
</div><p class="note">Este documento organiza os dados existentes na base consultada. Campos ausentes são apresentados como não informados; não são estimados nem completados por suposição.</p></section>
<section class="section" id="financeiro"><h2>2. Inteligência financeira</h2><div class="panel">
<p><b>Soma das avaliações informadas:</b> """ + (_money(total_avaliacao) if avaliados else "Não informado") + """</p>
<p><b>Soma dos preços de referência:</b> """ + _money(total_referencia) + """</p>
<p><b>Imóveis com avaliação e preço comparáveis:</b> """ + str(len(descontos)) + """</p>
<p><b>Deságio médio indicativo:</b> """ + (f"{desconto_medio:.2f}%".replace(".", ",") if desconto_medio is not None else "Não calculável com os dados disponíveis") + """</p>
<p class="muted">O preço de referência prioriza lance inicial; na ausência, usa 1ª praça e depois 2ª praça. O deságio é uma comparação aritmética com a avaliação informada, não uma avaliação independente ou garantia de economia.</p>
</div><h3>Inteligência econômica municipal</h3>""" + "".join(economicos) + """</section>
<section class="section" id="distribuicao"><h2>3. Distribuição territorial</h2><div class="panel"><h3>Imóveis por UF</h3>""" + bar_rows(ufs) + """</div></section>
<section class="section" id="fontes"><h2>4. Distribuição por portal de origem</h2><div class="panel">""" + bar_rows(fontes) + """</div></section>
<section class="section" id="dossies"><h2>5. Dossiês organizados por município</h2>""" + ("".join(fichas) if fichas else '<p class="muted">Nenhum imóvel selecionado.</p>') + """</section>
<footer>ABIR TI · Relatório gerado automaticamente a partir dos registros selecionados.<br>Não constitui laudo de avaliação, parecer jurídico, vistoria ou recomendação de investimento. Confirme edital, matrícula, débitos, ocupação e condições do imóvel diretamente nas fontes oficiais.</footer>
</main></body></html>"""
