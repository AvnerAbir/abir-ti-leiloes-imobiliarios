from pathlib import Path
import math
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

def mostrar_consulta_historica(pasta_app):
    st.markdown("""
    <div class="abir-header">
      <div class="abir-logo">ABIR TI</div>
      <div class="abir-subtitle">HISTÓRICO DE LEILÕES IMOBILIÁRIOS</div>
      <div class="abir-description">Consulta independente de leilões encerrados nos últimos cinco anos.</div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown('<h3 class="section-title">Leilões encerrados — últimos 5 anos</h3>', unsafe_allow_html=True)
    st.caption("Período móvel de cinco anos. Registros cancelados, suspensos, retirados e sem lance vencedor permanecem identificados separadamente; não são tratados como arrematações.")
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
    inicio_periodo = hoje - pd.DateOffset(years=5)
    if not df.empty:
        datas = pd.to_datetime(df["Data_Encerramento"], dayfirst=True, errors="coerce")
        df["_data_filtro"] = datas
        df = df[(df["_data_filtro"] >= inicio_periodo) & (df["_data_filtro"] <= hoje)].copy()

    if df.empty:
        st.info("A consulta histórica já está estruturada, mas ainda não há registros validados na base. Nenhum resultado foi inventado ou importado como se estivesse confirmado.")
        st.markdown("**Campos previstos para cada registro:** localização, portal, leiloeiro, modalidade, data de encerramento, resultado, avaliação, valores de praça, valor de arrematação, desconto e links de comprovação.")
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
        municipio = st.selectbox("Município", _opcoes(base_mun, "Municipio"), key="hist_municipio")
        base_portal = df if uf == "Todos" else df[df["Estado"] == uf]
        portal = st.selectbox("Portal", _opcoes(base_portal, "Site_Origem"), key="hist_portal")
        modalidade = st.selectbox("Modalidade", _opcoes(df, "Modalidade"), key="hist_modalidade")
        resultado_filtro = st.selectbox("Resultado", _opcoes(df, "Resultado"), key="hist_resultado")
        busca = st.text_input("Pesquisar no histórico", key="hist_busca", placeholder="Código, endereço, bairro ou processo")

    filtrado = df.copy()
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
    st.download_button(
        "Baixar resultados filtrados (CSV)",
        data=filtrado.drop(columns=["_data_filtro"], errors="ignore").to_csv(index=False, sep=";").encode("utf-8-sig"),
        file_name="consulta_leiloes_encerrados.csv",
        mime="text/csv"
    )
    por_pagina = 20
    paginas = max(1, math.ceil(total / por_pagina))
    pagina = st.selectbox("Página", list(range(1, paginas + 1)), key="hist_pagina") if paginas > 1 else 1
    for _, reg in filtrado.sort_values("_data_filtro", ascending=False).iloc[(pagina-1)*por_pagina:pagina*por_pagina].iterrows():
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
