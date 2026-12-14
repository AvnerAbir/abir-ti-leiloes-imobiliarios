from pathlib import Path
import math
import json
import pandas as pd
import streamlit as st

COLUNAS = [
    "ID_Registro", "Codigo_Imovel", "Codigo_Leilao", "Numero_Lote",
    "Site_Origem", "Leiloeiro", "Modalidade", "Tipo_Imovel",
    "Estado", "Municipio", "Bairro", "Endereco",
    "Data_Encerramento", "Resultado", "Valor_Avaliacao",
    "Valor_Primeira_Praca", "Valor_Segunda_Praca",
    "Valor_Arrematacao", "Desconto_Avaliacao_Percentual",
    "Link_Anuncio", "Link_Resultado", "Fonte_Verificacao",
    "Data_Verificacao", "Observacoes"
]

def _texto(valor):
    if pd.isna(valor):
        return ""
    return str(valor).strip()

@st.cache_data(ttl=60)
def _carregar_historico(caminho, mtime):
    try:
        df = pd.read_csv(caminho, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=COLUNAS)
    except Exception as exc:
        raise RuntimeError(f"Não foi possível ler a base histórica: {exc}") from exc
    for coluna in COLUNAS:
        if coluna not in df.columns:
            df[coluna] = ""
    return df[COLUNAS].copy()

def _opcoes(df, coluna):
    valores = sorted({v for v in df[coluna].astype(str).str.strip() if v and v.lower() not in {"nan", "none"}}, key=str.casefold)
    return ["Todos"] + valores

def _moeda(valor):
    valor = _texto(valor)
    if not valor:
        return "Não informado"
    try:
        limpo = valor.replace("R$", "").replace(" ", "")
        if "," in limpo:
            limpo = limpo.replace(".", "").replace(",", ".")
        numero = float(limpo)
        return "R$ " + f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return valor


def _data_evento(valor):
    """Converte datas dos portais sem confundir texto de horário com data."""
    valor = _texto(valor)
    if not valor:
        return pd.NaT
    import re
    # Datas ISO devem ser interpretadas sem dayfirst; datas dos portais usam dia/mês/ano.
    if re.match(r"^\d{4}-\d{2}-\d{2}", valor):
        return pd.to_datetime(valor[:10], format="%Y-%m-%d", errors="coerce")
    m = re.search(r"(\d{1,2}/\d{1,2}/\d{2,4})", valor)
    if m:
        return pd.to_datetime(m.group(1), dayfirst=True, errors="coerce")
    return pd.to_datetime(valor, dayfirst=True, errors="coerce")


def _historico_da_base_ativa(pasta_app, hoje):
    """
    Recupera da base corrente os anúncios cuja última data de praça já passou.
    Não presume arrematação: o resultado fica explicitamente como não verificado.
    """
    caminho_ativo = Path(pasta_app) / "coleta" / "base_consolidada_com_caixa.csv"
    if not caminho_ativo.exists():
        return pd.DataFrame(columns=COLUNAS)

    try:
        atual = pd.read_csv(
            caminho_ativo, dtype=str, encoding="utf-8-sig"
        ).fillna("")
    except Exception:
        return pd.DataFrame(columns=COLUNAS)

    # Mantém somente modalidades explicitamente identificadas como leilão.
    if "Modalidade" in atual.columns:
        modalidade = atual["Modalidade"].astype(str).str.casefold()
        eh_leilao = modalidade.str.contains(
            r"judicial|extrajudicial|leil[aã]o",
            regex=True, na=False
        )
        atual = atual.loc[eh_leilao].copy()
    if atual.empty:
        return pd.DataFrame(columns=COLUNAS)

    col_datas = [
        c for c in ("Data_Primeira_Praca", "Data_Segunda_Praca", "Data_Lance_Inicial")
        if c in atual.columns
    ]
    if not col_datas:
        return pd.DataFrame(columns=COLUNAS)

    datas = pd.DataFrame({
        c: atual[c].map(_data_evento) for c in col_datas
    }, index=atual.index)
    ultima_data = datas.max(axis=1)
    encerrados = atual.loc[ultima_data.notna() & (ultima_data.dt.normalize() < hoje)].copy()
    if encerrados.empty:
        return pd.DataFrame(columns=COLUNAS)

    saida = pd.DataFrame("", index=encerrados.index, columns=COLUNAS)
    mapa = {
        "Codigo_Imovel": "Codigo_Imovel",
        "Codigo_Leilao": "Codigo_Leilao",
        "Numero_Lote": "Numero_Lote",
        "Site_Origem": "Site_Origem",
        "Modalidade": "Modalidade",
        "Tipo_Imovel": "Tipo_Imovel",
        "Estado": "Estado",
        "Municipio": "Municipio",
        "Bairro": "Bairro",
        "Endereco": "Endereco",
        "Valor_Avaliacao": "Valor_Avaliacao",
        "Valor_Primeira_Praca": "Valor_Primeira_Praca",
        "Valor_Segunda_Praca": "Valor_Segunda_Praca",
        "Link": "Link_Anuncio",
    }
    for origem, destino in mapa.items():
        if origem in encerrados.columns:
            saida[destino] = encerrados[origem].astype(str)

    saida["Data_Encerramento"] = ultima_data.loc[encerrados.index].dt.strftime("%d/%m/%Y")
    saida["Resultado"] = "Encerrado — resultado não verificado"
    saida["Fonte_Verificacao"] = "Datas de praça da base ativa ABIR TI"
    saida["Data_Verificacao"] = hoje.strftime("%d/%m/%Y")
    saida["Observacoes"] = (
        "Data de praça vencida na base ativa. Não há comprovação de arrematação, "
        "cancelamento ou resultado final; conferir no portal de origem."
    )
    saida["ID_Registro"] = saida.apply(
        lambda r: "|".join([
            _texto(r["Site_Origem"]), _texto(r["Codigo_Imovel"]),
            _texto(r["Codigo_Leilao"]), _texto(r["Link_Anuncio"])
        ]), axis=1
    )
    return saida.reset_index(drop=True)



def _mostrar_fontes_historicas(pasta_app):
    caminho = Path(pasta_app) / "historico" / "fontes_historicas.json"
    if not caminho.exists():
        return
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return
    with st.expander("Portais e fontes cadastradas para o histórico 2021–2026", expanded=False):
        st.caption("O status informa se há dados importados ou se a fonte ainda precisa de validação. Não confundir cadastro do portal com integração concluída.")
        for fonte in dados.get("fontes", []):
            nome = fonte.get("nome", "Fonte")
            url = fonte.get("url")
            situacao = fonte.get("situacao", "não verificada").replace("_", " ")
            periodo = fonte.get("periodo", "")
            if url and str(url).startswith("https://"):
                st.markdown(f"**[{nome}]({url})** — {situacao}")
            else:
                st.markdown(f"**{nome}** — {situacao}")
            if periodo:
                st.caption(periodo)

def mostrar_consulta_historica(pasta_app, permitir_exportacao=True, limite_consultas=10):
    st.markdown("""
    <div class="abir-header">
      <div class="abir-logo">ABIR TI</div>
      <div class="abir-subtitle">HISTÓRICO DE LEILÕES IMOBILIÁRIOS</div>
      <div class="abir-description">Consulta independente de leilões encerrados nos últimos cinco anos.</div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown('<h3 class="section-title">Leilões encerrados — últimos 5 anos</h3>', unsafe_allow_html=True)
    st.caption("Período móvel de cinco anos (2021–2026). Resultados confirmados são separados de praças vencidas sem comprovação. A lista de fontes abaixo mostra portais cadastrados e o estado real da integração; fonte cadastrada não significa dados já importados.")
    _mostrar_fontes_historicas(pasta_app)
    caminho = Path(pasta_app) / "historico" / "base_leiloes_encerrados.csv"
    if not caminho.exists():
        st.error("A estrutura da base histórica não foi encontrada.")
        return
    try:
        df = _carregar_historico(str(caminho), caminho.stat().st_mtime)
    except Exception as exc:
        st.error(str(exc))
        return

    hoje = pd.Timestamp.today().normalize()
    inicio_periodo = pd.Timestamp(year=2021, month=1, day=1)

    # Complementa o histórico vazio com anúncios já vencidos na base atual.
    # São apresentados como encerrados com resultado NÃO VERIFICADO.
    derivados = _historico_da_base_ativa(pasta_app, hoje)
    if not derivados.empty:
        df = pd.concat([df, derivados], ignore_index=True)
    complementar = Path(pasta_app) / "historico" / "base_leiloes_encerrados_complementar.csv"
    if complementar.exists():
        try:
            extra = pd.read_csv(complementar, sep=None, engine="python", dtype=str, encoding="utf-8-sig").fillna("")
            for coluna in COLUNAS:
                if coluna not in extra.columns:
                    extra[coluna] = ""
            df = pd.concat([df, extra[COLUNAS]], ignore_index=True)
        except Exception as exc:
            st.warning(f"Base complementar de fontes não carregada: {exc}")

    if not df.empty:
        # Arquivos históricos antigos podem não ter ID_Registro preenchido.
        # Usa uma chave composta para não colapsar todos os registros vazios em um só.
        chaves = []
        for indice, registro in df.iterrows():
            chave = _texto(registro.get("ID_Registro"))
            if not chave:
                partes = [
                    _texto(registro.get("Site_Origem")),
                    _texto(registro.get("Codigo_Imovel")),
                    _texto(registro.get("Codigo_Leilao")),
                    _texto(registro.get("Numero_Lote")),
                    _texto(registro.get("Link_Anuncio")),
                ]
                chave = "|".join(parte for parte in partes if parte)
            chaves.append(chave or f"SEM_ID_{indice}")
        df = df.loc[~pd.Series(chaves, index=df.index).duplicated(keep="first")].copy()

    if not df.empty:
        datas = pd.to_datetime(df["Data_Encerramento"], dayfirst=True, errors="coerce")
        df["_data_filtro"] = datas
        df["_ano_filtro"] = datas.dt.year.astype("Int64")

        # Alguns registros oficiais da Fazenda de SP têm o ano do certame
        # no código do edital, mas não publicam a data exata da sessão.
        # Preserva o ano documental sem inventar uma data.
        fonte_sp = df["Site_Origem"].astype(str).str.strip().eq("Fazenda do Estado de São Paulo")
        ano_codigo = pd.to_numeric(
            df["Codigo_Leilao"].astype(str).str.extract(r"(20\d{2})", expand=False),
            errors="coerce"
        ).astype("Int64")
        sem_data_sp = fonte_sp & datas.isna() & ano_codigo.between(2021, hoje.year)
        df.loc[sem_data_sp, "_ano_filtro"] = ano_codigo.loc[sem_data_sp]

        com_data_no_periodo = datas.between(inicio_periodo, hoje)
        df = df.loc[com_data_no_periodo | sem_data_sp].copy()

    if df.empty:
        st.info("Ainda não há registros históricos confirmados nem anúncios com datas de praça vencidas na base ativa. Nenhum resultado foi inventado.")
        st.markdown("**Campos previstos para cada registro:** localização, portal, leiloeiro, modalidade, data de encerramento, resultado, avaliação, valores de praça, valor de arrematação, desconto e links de comprovação.")
        if permitir_exportacao:
            st.download_button(
                "Baixar modelo da base histórica (CSV)",
                data=(";".join(COLUNAS) + "\n").encode("utf-8-sig"),
                file_name="modelo_base_leiloes_encerrados.csv",
                mime="text/csv",
                use_container_width=True
            )
        return

    st.caption(f"Período considerado: {inicio_periodo.strftime('%d/%m/%Y')} a {hoje.strftime('%d/%m/%Y')}")
    with st.sidebar:
        st.subheader("Filtros — histórico")
        uf = st.selectbox("Estado (UF)", _opcoes(df, "Estado"), key="hist_uf")
        base_mun = df if uf == "Todos" else df[df["Estado"] == uf]
        anos_com_dados = {str(int(a)) for a in df["_ano_filtro"].dropna().unique()}
        anos_disponiveis = [str(a) for a in range(2026, 2020, -1)]
        anos_disponiveis += sorted(anos_com_dados - set(anos_disponiveis), reverse=True)
        ano = st.selectbox("Ano do encerramento", ["Todos"] + anos_disponiveis, key="hist_ano")
        municipio = st.selectbox("Município", _opcoes(base_mun, "Municipio"), key="hist_municipio")
        base_portal = df if uf == "Todos" else df[df["Estado"] == uf]
        portal = st.selectbox("Portal", _opcoes(base_portal, "Site_Origem"), key="hist_portal")
        modalidade = st.selectbox("Modalidade", _opcoes(df, "Modalidade"), key="hist_modalidade")
        resultado_filtro = st.selectbox("Resultado", _opcoes(df, "Resultado"), key="hist_resultado")
        busca = st.text_input("Pesquisar no histórico", key="hist_busca", placeholder="Código, endereço, bairro ou processo")

    filtrado = df.copy()
    if ano != "Todos":
        filtrado = filtrado[filtrado["_ano_filtro"].astype("Int64").astype(str) == ano]
    for coluna, valor in [("Estado", uf), ("Municipio", municipio), ("Site_Origem", portal), ("Modalidade", modalidade), ("Resultado", resultado_filtro)]:
        if valor != "Todos":
            filtrado = filtrado[filtrado[coluna].astype(str) == valor]
    if busca.strip():
        termo = busca.strip().casefold()
        campos = ["Codigo_Imovel", "Codigo_Leilao", "Numero_Lote", "Municipio", "Bairro", "Endereco", "Site_Origem"]
        mascara = pd.Series(False, index=filtrado.index)
        for coluna in campos:
            mascara |= filtrado[coluna].astype(str).str.casefold().str.contains(termo, regex=False, na=False)
        filtrado = filtrado[mascara]

    # Colaboradores precisam confirmar cada consulta histórica; o contador
    # é persistido e criptografado no repositório, não apenas na sessão.
    if not permitir_exportacao:
        from controle_consultas import exigir_consulta
        exigir_consulta(
            st.session_state.get("usuario_atual", ""),
            {
                "area": "historico", "uf": uf, "ano": ano,
                "municipio": municipio, "portal": portal,
                "modalidade": modalidade, "resultado": resultado_filtro,
                "busca": busca.strip(),
            },
            area="historico",
            limite=limite_consultas,
        )

    _params_hist_audit = {
        "area": "historico", "uf": uf, "ano": ano,
        "municipio": municipio, "portal": portal,
        "modalidade": modalidade, "resultado": resultado_filtro,
        "termo": busca.strip(),
    }
    _fp_hist_audit = __import__("hashlib").sha256(
        json.dumps(_params_hist_audit, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    _hist_audit_set = st.session_state.setdefault("abir_auditoria_pesquisas_historico", set())
    if _fp_hist_audit not in _hist_audit_set:
        try:
            from auditoria.auditoria import registrar_evento
            registrar_evento(
                st.session_state.get("usuario_atual", ""),
                st.session_state.get("perfil_atual", ""),
                "consulta_confirmada",
                _params_hist_audit,
            )
            _hist_audit_set.add(_fp_hist_audit)
        except Exception as exc:
            st.warning(f"Consulta histórica realizada, mas a auditoria não foi gravada: {exc}")

    total = len(filtrado)
    arrematados = int(filtrado["Resultado"].astype(str).str.casefold().str.contains("arremat", na=False).sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("Registros no filtro", f"{total:,}".replace(",", "."))
    c2.metric("Arrematados", f"{arrematados:,}".replace(",", "."))
    c3.metric("Outros resultados", f"{total-arrematados:,}".replace(",", "."))
    st.divider()
    st.markdown("### Resultados históricos")
    if filtrado.empty:
        st.info("Nenhum registro corresponde aos filtros selecionados.")
        return
    if permitir_exportacao:
        st.download_button(
            "Baixar resultados filtrados (CSV)",
            data=filtrado.drop(columns=["_data_filtro"], errors="ignore").to_csv(index=False, sep=";").encode("utf-8-sig"),
            file_name="consulta_leiloes_encerrados.csv",
            mime="text/csv"
        )
    por_pagina = 20
    paginas = max(1, math.ceil(total / por_pagina))
    pagina = st.selectbox("Página", list(range(1, paginas + 1)), key="hist_pagina") if paginas > 1 else 1
    eventos_hist_pagina = []
    vistos_hist = st.session_state.setdefault("abir_auditoria_historico_exibidos", set())
    for _, reg in filtrado.sort_values("_data_filtro", ascending=False).iloc[(pagina-1)*por_pagina:pagina*por_pagina].iterrows():
        _id_hist = _texto(reg.get("ID_Registro")) or "|".join([
            _texto(reg.get("Site_Origem")), _texto(reg.get("Codigo_Imovel")),
            _texto(reg.get("Codigo_Leilao")), _texto(reg.get("Link_Anuncio"))
        ])
        if _id_hist not in vistos_hist:
            eventos_hist_pagina.append({
                "evento": "imovel_exibido",
                "detalhes": {
                    "area": "historico",
                    "codigo_imovel": _texto(reg.get("Codigo_Imovel")),
                    "portal": _texto(reg.get("Site_Origem")),
                    "municipio": _texto(reg.get("Municipio")),
                    "uf": _texto(reg.get("Estado")),
                },
            })
            vistos_hist.add(_id_hist)
        with st.container(border=True):
            esquerda, direita = st.columns([3, 1])
            with esquerda:
                st.markdown(f"**{_texto(reg['Tipo_Imovel']) or 'Imóvel'} — {_texto(reg['Municipio'])}/{_texto(reg['Estado'])}**")
                st.write(f"**Bairro:** {_texto(reg['Bairro']) or 'Não informado'}")
                st.write(f"**Portal:** {_texto(reg['Site_Origem']) or 'Não informado'} | **Modalidade:** {_texto(reg['Modalidade']) or 'Não informada'}")
                st.write(f"**Encerramento:** {_texto(reg['Data_Encerramento']) or 'Não informado'} | **Resultado:** {_texto(reg['Resultado']) or 'Não informado'}")
                st.write(f"**Avaliação:** {_moeda(reg['Valor_Avaliacao'])} | **Arrematação:** {_moeda(reg['Valor_Arrematacao'])}")
            with direita:
                url = _texto(reg["Link_Resultado"]) or _texto(reg["Link_Anuncio"])
                if url.startswith(("https://", "http://")):
                    st.link_button("Abrir fonte", url, use_container_width=True)
                else:
                    st.caption("Fonte sem link disponível")

    if eventos_hist_pagina:
        try:
            from auditoria.auditoria import registrar_eventos
            registrar_eventos(
                st.session_state.get("usuario_atual", ""),
                st.session_state.get("perfil_atual", ""),
                eventos_hist_pagina,
            )
        except Exception as exc:
            st.warning(f"Registros históricos exibidos, mas a auditoria não foi gravada: {exc}")
