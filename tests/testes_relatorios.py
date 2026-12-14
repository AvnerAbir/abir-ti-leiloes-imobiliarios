import io
import re
import zipfile
from unittest.mock import Mock

import pandas as pd
import pytest

from relatorios import inteligencia_economica_ibge as ibge
from relatorios import gerador_relatorio_html as html
from relatorios import publicador_html_github as publicador
from relatorios import inteligencia_criminalidade as criminalidade
from relatorios import inteligencia_territorial as territorial


def sample_df():
    return pd.DataFrame([
        {
            "Estado": "BA", "Municipio": "Feira de Santana",
            "Tipo_Imovel": "Apartamento", "Site_Origem": "Portal Fictício",
            "Modalidade": "Judicial", "Bairro": "Centro",
            "Endereco": "Rua de Teste, 123", "Valor_Avaliacao": "R$ 300.000,00",
            "Valor_Primeira_Praca": "R$ 200.000,00",
            "Valor_Segunda_Praca": "R$ 150.000,00",
            "Lance_Inicial": "R$ 180.000,00",
            "Link": "https://example.invalid/lote/1",
            "Codigo_Imovel": "TESTE-001", "Classificacao": "Completo",
        },
        {
            "Estado": "BA", "Municipio": "Feira de Santana",
            "Tipo_Imovel": "Casa", "Site_Origem": "Portal Fictício",
            "Modalidade": "Extrajudicial", "Bairro": "Bairro Inventado",
            "Endereco": "", "Valor_Avaliacao": "250000",
            "Valor_Primeira_Praca": "", "Valor_Segunda_Praca": "",
            "Lance_Inicial": "0", "Link": "javascript:alert(1)",
            "Codigo_Imovel": "TESTE-002", "Classificacao": "Parcial",
        },
    ])



def test_ibge_cache_persists_for_ninety_days_and_expires(monkeypatch, tmp_path):
    chave = "teste_cache_90_dias_abir"
    agora = [1_000_000.0]
    monkeypatch.setattr(ibge.time, "time", lambda: agora[0])
    monkeypatch.setattr(ibge, "CACHE_ARQUIVO", tmp_path / "cache_ibge.json")
    monkeypatch.setattr(ibge, "_CACHE_CARREGADO", True)
    ibge._CACHE_IBGE.clear()
    ibge._cache_salvar(chave, {"valor": 123}, {})
    assert ibge._cache_obter(chave, {}) == {"valor": 123}
    assert ibge.CACHE_ARQUIVO.exists()

    # Simula reinicialização do processo: o valor precisa ser relido do disco.
    ibge._CACHE_IBGE.clear()
    monkeypatch.setattr(ibge, "_CACHE_CARREGADO", False)
    assert ibge._cache_obter(chave, {}) == {"valor": 123}

    agora[0] += ibge.CACHE_TTL_SEGUNDOS - 1
    assert ibge._cache_obter(chave, {}) == {"valor": 123}
    agora[0] += 2
    assert ibge._cache_obter(chave, {}) is None


def test_normalizar_and_uf():
    assert ibge.normalizar("  Feira   de SANTANA ") == "feira de santana"
    assert ibge.obter_uf("Bahia") == "BA"
    assert ibge.obter_uf("BA") == "BA"


def test_localizar_municipio_uses_seven_digit_ibge_code(monkeypatch):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = [{
        "id": 2910800,
        "nome": "Feira de Santana",
        "microrregiao": {"mesorregiao": {"UF": {"sigla": "BA"}}}
    }]
    get = Mock(return_value=response)
    monkeypatch.setattr(ibge.requests, "get", get)
    cache = {}
    assert ibge.localizar_municipio("Feira de Santana", "BA", cache) == "2910800"
    assert ibge.localizar_municipio("Feira de Santana", "BA", cache) == "2910800"
    assert get.call_count == 1
    assert "/estados/29/municipios" in get.call_args.args[0]


def test_pib_sidra_parses_value_and_year(monkeypatch):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = [
        {"NC": "Nível territorial", "V": "Valor"},
        {"D3N": "2023", "V": "1234567,8"}
    ]
    monkeypatch.setattr(ibge.requests, "get", Mock(return_value=response))
    result = ibge.buscar_pib("2910800", {})
    assert result == {"ano": "2023", "pib_mil_reais": 1234567.8}


def test_indicator_endpoint_and_seven_digit_code(monkeypatch):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = [{
        "id": "47001",
        "res": [{
            "localidade": "291080",
            "res": {"2023": "35000.50", "2022": "32000.00"}
        }]
    }]
    get = Mock(return_value=response)
    monkeypatch.setattr(ibge.requests, "get", get)
    result = ibge.buscar_pib_per_capita("2910800", {})
    assert result == {"ano": "2023", "pib_per_capita": 35000.5}
    assert "/47001/resultados/2910800" in get.call_args.args[0]


def test_html_generation_escapes_content_and_deduplicates_municipal_calls(monkeypatch):
    calls = {"localizar": 0, "pib": 0, "pc": 0}
    monkeypatch.setattr(ibge, "localizar_municipio",
                        lambda municipio, uf, cache: calls.__setitem__("localizar", calls["localizar"] + 1) or "2910800")
    monkeypatch.setattr(ibge, "buscar_pib",
                        lambda codigo, cache: calls.__setitem__("pib", calls["pib"] + 1) or {"ano": "2023", "pib_mil_reais": 1000000})
    monkeypatch.setattr(ibge, "buscar_pib_per_capita",
                        lambda codigo, cache: calls.__setitem__("pc", calls["pc"] + 1) or {"ano": "2023", "pib_per_capita": 25000})
    monkeypatch.setattr(territorial, "consultar_municipio", lambda municipio, uf: (pd.DataFrame(), pd.DataFrame(), pd.DataFrame()))
    monkeypatch.setattr(criminalidade, "_obter_bases", lambda: {
        "data_consulta": "2026-12-02",
        "municipios": {"2910800": {"municipio": "Feira de Santana", "uf": "BA"}},
        "taxas": {"2910800": {"ano": 2024, "valor": 12.5}},
        "numeros": {"2910800": {"ano": 2024, "valor": 80}},
    })
    out = html.gerar_relatorio_html(sample_df())
    assert out.lower().startswith("<!doctype html>")
    assert out.count('class="property"') == 2
    assert out.count("<article class='econ-card'>") == 3  # resumo municipal + duas fichas
    assert calls == {"localizar": 1, "pib": 1, "pc": 1}
    assert "javascript:alert(1)" not in out
    assert "TESTE-001" in out and "TESTE-002" in out
    assert "R$ 300.000,00" in out
    assert "Bairro Inventado" in out
    assert "FICHA INDIVIDUALIZADA" in out
    assert "Inteligência econômica municipal" in out
    assert "QR Code do anúncio" in out
    assert "Imóvel 001 — código TESTE-001" in out
    assert "Panorama de violência letal" in out
    assert "Médio" in out and "12,5" in out
    assert "Não é classificação oficial" in out


def test_html_handles_empty_dataframe(monkeypatch):
    empty = pd.DataFrame(columns=["Estado", "Municipio", "Valor_Avaliacao", "Link"])
    out = html.gerar_relatorio_html(empty)
    assert "<!doctype html>" in out[:100].lower()
    assert "Imóveis selecionados" in out


def test_word_docx_generation_without_geocoding(monkeypatch):
    from relatorios import gerador_relatorio_abir as word
    # O teste de geração é sintético: não deve depender de rede nem da base territorial.
    monkeypatch.setattr(word, "adicionar_indicadores_economicos", lambda doc, row, cache: None)
    monkeypatch.setattr(word, "adicionar_indicadores_territoriais", lambda doc, row: None)
    monkeypatch.setattr(territorial, "consultar_municipio", lambda municipio, uf: (pd.DataFrame(), pd.DataFrame(), pd.DataFrame()))
    monkeypatch.setattr(criminalidade, "obter_indicador_criminalidade", lambda municipio, uf: {
        "status": "ok", "classificacao": "Médio", "taxa_por_100_mil": 12.5,
        "homicidios_registrados": 80, "ano": 2024, "data_consulta": "2026-12-02",
        "url_fonte": "https://www.ipea.gov.br/atlasviolencia/"
    })
    payload = word.gerar_relatorio(sample_df(), consultar_geografia=False)
    assert isinstance(payload, bytes) and len(payload) > 1000
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert archive.testzip() is None
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "RELATÓRIO DE INTELIGÊNCIA IMOBILIÁRIA" in xml
    assert "TESTE-001" in xml
    assert "TESTE-002" in xml
    assert "Dados do imóvel" in xml
    assert "Tipo de imóvel" in xml
    assert "Segurança pública e violência letal" in xml
    assert "12,5 por 100 mil habitantes" in xml


def test_python_sources_compile():
    import pathlib
    for path in [pathlib.Path("app.py"), pathlib.Path("relatorios/gerador_relatorio_html.py"),
                 pathlib.Path("relatorios/gerador_relatorio_abir.py"),
                 pathlib.Path("relatorios/inteligencia_economica_ibge.py"),
                 pathlib.Path("relatorios/inteligencia_territorial.py"),
                 pathlib.Path("relatorios/inteligencia_criminalidade.py"),
                 pathlib.Path("relatorios/publicador_html_github.py")]:
        compile(path.read_text(encoding="utf-8-sig"), str(path), "exec")


def test_cache_ibge_expired_is_kept_as_fallback_when_api_fails(monkeypatch, tmp_path):
    chave = "ibge_pib_municipal:2910800"
    agora = [2_000_000_000.0]
    antigo = {"ano": "2023", "pib_mil_reais": 123456.7}
    monkeypatch.setattr(ibge.time, "time", lambda: agora[0])
    monkeypatch.setattr(ibge, "CACHE_ARQUIVO", tmp_path / "cache_ibge.json")
    monkeypatch.setattr(ibge, "_CACHE_CARREGADO", True)
    ibge._CACHE_IBGE.clear()
    ibge._CACHE_IBGE[chave] = {
        "consultado_em": agora[0] - ibge.CACHE_TTL_SEGUNDOS - 10,
        "valor": antigo,
    }
    assert ibge._cache_obter(chave) is None
    assert ibge._cache_obter(chave, permitir_vencido=True) == antigo
    monkeypatch.setattr(
        ibge.requests, "get",
        Mock(side_effect=__import__("requests").Timeout("IBGE indisponível"))
    )
    assert ibge.buscar_pib("2910800", {}) == antigo


def test_cache_ibge_does_not_store_empty_results():
    chave = "teste_resultado_vazio_abir"
    ibge._CACHE_IBGE.pop(chave, None)
    ibge._cache_salvar(chave, None, {})
    assert chave not in ibge._CACHE_IBGE


def test_base_consolidada_carregada_pelo_app_tem_campos_essenciais():
    from pathlib import Path
    base = Path("coleta/base_consolidada_com_caixa.csv")
    app_source = Path("app.py").read_text(encoding="utf-8-sig")
    assert 'ARQUIVO_BASE = PASTA / "coleta" / "base_consolidada_com_caixa.csv"' in app_source
    assert base.exists(), "O arquivo apontado pelo app.py não existe no repositório."
    df = pd.read_csv(base, encoding="utf-8-sig", dtype=str).fillna("")
    obrigatorias = {"Site_Origem", "Estado", "Municipio", "Link", "Codigo_Imovel"}
    assert obrigatorias.issubset(df.columns)
    assert len(df) > 0
    estados = df["Estado"].str.strip().ne("")
    municipios = df["Municipio"].str.strip().ne("")
    links = df["Link"].str.strip().str.startswith(("http://", "https://"))
    print({
        "total_registros": len(df),
        "fontes": df["Site_Origem"].value_counts().to_dict(),
        "com_uf": int(estados.sum()),
        "com_municipio": int(municipios.sum()),
        "com_link_http": int(links.sum()),
        "localizacao_completa_pct": round((estados & municipios).mean() * 100, 2),
        "link_http_pct": round(links.mean() * 100, 2),
        "classificacao": df["Classificacao"].value_counts().to_dict() if "Classificacao" in df else {},
        "ufs_distintas": sorted(df["Estado"].dropna().astype(str).str.strip().unique().tolist()),
        "duplicatas_exatas": int(df.duplicated().sum()),
        "duplicatas_fonte_codigo_nao_vazio": int(
            df.loc[df["Codigo_Imovel"].astype(str).str.strip().ne("")]
              .duplicated(subset=["Site_Origem", "Codigo_Imovel"]).sum()
        ),
        "codigos_imovel_vazios": int(df["Codigo_Imovel"].astype(str).str.strip().eq("").sum()),
        "data_captura_preenchida": int(df["Data_Captura"].astype(str).str.strip().ne("").sum()) if "Data_Captura" in df else None,
    })
    ufs_validas = {"AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO"}
    ufs_invalidas = df.loc[
        df["Estado"].astype(str).str.strip().ne("")
        & ~df["Estado"].astype(str).str.strip().isin(ufs_validas),
        ["Site_Origem", "Codigo_Imovel", "Estado", "Municipio", "Link"]
    ]
    duplicados = df.loc[
        df.duplicated(subset=["Site_Origem", "Codigo_Imovel"], keep=False),
        ["Site_Origem", "Codigo_Imovel", "Tipo_Imovel", "Estado", "Municipio", "Link"]
    ]
    sem_localizacao = df.loc[
        ~df["Estado"].astype(str).str.strip().isin(ufs_validas)
        | df["Municipio"].astype(str).str.strip().eq(""),
        ["Site_Origem", "Codigo_Imovel", "Estado", "Municipio", "Link"]
    ]
    duplicados_nao_vazios = duplicados.loc[duplicados["Codigo_Imovel"].astype(str).str.strip().ne("")]
    print("UFs não reconhecidas (amostra):", ufs_invalidas.head(20).to_dict(orient="records"))
    print("Registros sem UF válida e/ou município (amostra):", sem_localizacao.head(40).to_dict(orient="records"))
    print("Chaves fonte+código não vazias repetidas (amostra):", duplicados_nao_vazios.head(30).to_dict(orient="records"))


def test_informacao_cache_informa_data_e_vencimento(monkeypatch, tmp_path):
    chave = "teste_data_cache_abir"
    agora = [2_000_000_000.0]
    monkeypatch.setattr(ibge.time, "time", lambda: agora[0])
    monkeypatch.setattr(ibge, "CACHE_ARQUIVO", tmp_path / "cache_ibge.json")
    monkeypatch.setattr(ibge, "_CACHE_CARREGADO", True)
    ibge._CACHE_IBGE.clear()
    ibge._cache_salvar(chave, {"valor": 1}, {})
    info = ibge.informacao_cache(chave)
    assert info and info["data"]
    assert info["dias"] == 0 and info["vencido"] is False
    agora[0] += ibge.CACHE_TTL_SEGUNDOS + 1
    info = ibge.informacao_cache(chave)
    assert info["vencido"] is True


def test_resposta_vazia_nao_renova_data_do_cache_antigo(monkeypatch, tmp_path):
    chave = "ibge_pib_municipal:2910800"
    agora = [2_000_000_000.0]
    consultado_em = agora[0] - ibge.CACHE_TTL_SEGUNDOS - 100
    antigo = {"ano": "2023", "pib_mil_reais": 123456.7}
    monkeypatch.setattr(ibge.time, "time", lambda: agora[0])
    monkeypatch.setattr(ibge, "CACHE_ARQUIVO", tmp_path / "cache_ibge.json")
    monkeypatch.setattr(ibge, "_CACHE_CARREGADO", True)
    ibge._CACHE_IBGE.clear()
    ibge._CACHE_IBGE[chave] = {"consultado_em": consultado_em, "valor": antigo}
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = [{"NC": "cabeçalho", "V": "Valor"}]
    monkeypatch.setattr(ibge.requests, "get", Mock(return_value=response))
    assert ibge.buscar_pib("2910800", {}) == antigo
    assert ibge._CACHE_IBGE[chave]["consultado_em"] == consultado_em



def test_publicador_html_exige_token(monkeypatch):
    with pytest.raises(RuntimeError, match="github_token"):
        publicador.publicar_relatorio_html("<!doctype html><html></html>", token="")


def test_publicador_html_cria_link_limitado_e_armazena_conteudo_cifrado(monkeypatch):
    from cryptography.fernet import Fernet
    resposta = Mock(status_code=201)
    resposta.json.return_value = {"content": {"sha": "sha-teste"}}
    put = Mock(return_value=resposta)
    monkeypatch.setattr(publicador.requests, "put", put)
    chave = Fernet.generate_key().decode("ascii")
    link = publicador.publicar_relatorio_html(
        "<!doctype html><html><body>Teste</body></html>",
        token="token-de-teste",
        encryption_key=chave,
        app_url="https://abir-ti-leiloes-imobiliarios-dt2e5dm7ftryzzsv8w32uh.streamlit.app",
    )
    assert put.call_count == 2
    chamada_arquivo, chamada_controle = put.call_args_list
    assert chamada_arquivo.args[0].startswith("https://api.github.com/repos/AvnerAbir/")
    assert chamada_arquivo.kwargs["headers"]["Authorization"] == "Bearer token-de-teste"
    assert chamada_arquivo.kwargs["json"]["message"].startswith("Armazena relatório cifrado")
    cifrado = __import__("base64").b64decode(chamada_arquivo.kwargs["json"]["content"])
    assert Fernet(chave.encode()).decrypt(cifrado) == b"<!doctype html><html><body>Teste</body></html>"
    controle = __import__("json").loads(__import__("base64").b64decode(
        chamada_controle.kwargs["json"]["content"]
    ))
    assert controle["limite"] == 3 and controle["acessos"] == 0
    assert controle["revogado"] is False
    assert "?compartilhar=" in link
    assert re.search(r"[a-f0-9]{48}$", link)


def test_classificacao_criminalidade_faixas_abir():
    assert criminalidade.classificar_taxa(0) == "Baixo"
    assert criminalidade.classificar_taxa(10) == "Baixo"
    assert criminalidade.classificar_taxa(10.1) == "Médio"
    assert criminalidade.classificar_taxa(30) == "Médio"
    assert criminalidade.classificar_taxa(30.1) == "Alto"
    assert criminalidade.classificar_taxa(None) == "Indisponível"


def test_parser_ipea_preserva_taxa_zero_e_ano_mais_recente():
    mapa = {"2910800": {"municipio": "Feira de Santana", "uf": "BA"}}
    payload = [
        {"regiao_id": "2910800", "periodo": "2023", "valor": 0},
        {"regiao_id": "2910800", "periodo": "2024", "valor": 12.5},
    ]
    dados = criminalidade._extrair_observacoes(payload, mapa)
    assert dados == {"2910800": {"ano": 2024, "valor": 12.5}}


def test_parser_ipea_resolve_codigo_municipal_ipea_de_seis_digitos():
    mapa = {"2910800": {"municipio": "Feira de Santana", "uf": "BA"}}
    payload = [
        {"regiao_id": "291080", "periodo": "2024-01-15T00:00:00.000Z", "valor": 12.5}
    ]
    dados = criminalidade._extrair_observacoes(payload, mapa)
    assert dados == {"2910800": {"ano": 2024, "valor": 12.5}}


def test_parser_ipea_indice_legado_processa_muitos_municipios():
    mapa = {
        f"{codigo:06d}0": {"municipio": f"Município {codigo}", "uf": "SP"}
        for codigo in range(110000, 111500)
    }
    payload = [
        {"regiao_id": f"{codigo:06d}", "periodo": "2024-01-15T00:00:00.000Z", "valor": 12.5}
        for codigo in range(110000, 111500)
    ]
    dados = criminalidade._extrair_observacoes(payload, mapa)
    assert len(dados) == 1500
    assert dados["1100000"] == {"ano": 2024, "valor": 12.5}


def test_parser_ipea_aceita_observacoes_aninhadas():
    mapa = {"2910800": {"municipio": "Feira de Santana", "uf": "BA"}}
    payload = {
        "series": [{
            "regiao_id": "2910800",
            "observations": [
                {"ano": 2023, "valor": 10.0},
                {"ano": 2024, "valor": 0},
            ],
        }]
    }
    dados = criminalidade._extrair_observacoes(payload, mapa)
    assert dados == {"2910800": {"ano": 2024, "valor": 0.0}}

def test_historico_recupera_pracas_vencidas_sem_inventar_arrematacao(tmp_path):
    from historico.consulta_leiloes_encerrados import _historico_da_base_ativa

    pasta_coleta = tmp_path / "coleta"
    pasta_coleta.mkdir()
    base = pd.DataFrame([
        {
            "Site_Origem": "Portal Zuk", "Modalidade": "Judicial",
            "Codigo_Imovel": "VENCIDO-1", "Codigo_Leilao": "L-1",
            "Estado": "BA", "Municipio": "Feira de Santana",
            "Data_Primeira_Praca": "09/11/26 às 10h50",
            "Data_Segunda_Praca": "01/12/26 às 10h50",
            "Link": "https://example.com/imovel/1",
        },
        {
            "Site_Origem": "Portal Zuk", "Modalidade": "Judicial",
            "Codigo_Imovel": "FUTURO-1", "Estado": "SP",
            "Municipio": "São Paulo",
            "Data_Primeira_Praca": "15/12/26 às 10h00",
            "Data_Segunda_Praca": "",
            "Link": "https://example.com/imovel/2",
        },
        {
            "Site_Origem": "Banco", "Modalidade": "Venda direta online",
            "Codigo_Imovel": "NAO-LEILAO-1", "Estado": "RJ",
            "Municipio": "Rio de Janeiro",
            "Data_Primeira_Praca": "01/11/26 às 10h00",
            "Data_Segunda_Praca": "",
            "Link": "https://example.com/imovel/3",
        },
        {
            "Site_Origem": "Banco", "Modalidade": "Leilão SFI",
            "Codigo_Imovel": "SFI-ENCERRADO", "Estado": "DF",
            "Municipio": "Brasília",
            "Data_Primeira_Praca": "20/10/2026 às 10h00",
            "Data_Segunda_Praca": "",
            "Link": "https://example.com/imovel/4",
        },
    ])
    base.to_csv(pasta_coleta / "base_consolidada_com_caixa.csv", index=False)

    resultado = _historico_da_base_ativa(tmp_path, pd.Timestamp("2026-12-07"))

    assert len(resultado) == 2
    assert set(resultado["Codigo_Imovel"]) == {"VENCIDO-1", "SFI-ENCERRADO"}
    registro = resultado.loc[resultado["Codigo_Imovel"] == "VENCIDO-1"].iloc[0]
    assert registro["Data_Encerramento"] == "01/12/2026"
    assert registro["Resultado"] == "Encerrado — resultado não verificado"
    assert registro["Link_Anuncio"] == "https://example.com/imovel/1"
    assert "não há comprovação de arrematação" in registro["Observacoes"].casefold()

def test_data_de_praca_com_horario_e_interpretada_corretamente():
    from historico.consulta_leiloes_encerrados import _data_evento

    assert _data_evento("01/12/26 às 10h50") == pd.Timestamp("2026-12-01")
    assert _data_evento("2026-12-01") == pd.Timestamp("2026-12-01")
    assert pd.isna(_data_evento("data não informada"))



def test_link_compartilhado_limita_tres_sessoes_e_refresh_nao_consumo(monkeypatch):
    from cryptography.fernet import Fernet

    report_id = "a" * 48
    chave = Fernet.generate_key()
    html = b"<!doctype html><html><body>Relatorio protegido</body></html>"
    cifrado = Fernet(chave).encrypt(html)
    estado = {
        "metadata": {
            "id": report_id, "limite": 3, "acessos": 0,
            "revogado": False,
            "arquivo": f"relatorios_compartilhados/{report_id}.enc",
        },
        "sha": "sha-0",
    }
    monkeypatch.setattr(publicador, "_headers", lambda token: {})
    monkeypatch.setattr(publicador, "_ler_metadata",
                        lambda *args: (dict(estado["metadata"]), estado["sha"]))
    monkeypatch.setattr(publicador, "_get",
                        lambda *args: (cifrado, "blob-sha"))
    def put(token, owner, repo, path, content, branch, message, sha=None):
        assert sha == estado["sha"]
        estado["metadata"] = __import__("json").loads(content.decode("utf-8"))
        estado["sha"] = f"sha-{estado['metadata']['acessos']}"
    monkeypatch.setattr(publicador, "_put", put)

    sessao = {}
    monkeypatch.setattr(publicador.st, "session_state", sessao)
    primeira = publicador.abrir_relatorio_compartilhado(
        report_id, token="token", encryption_key=chave.decode()
    )
    assert primeira["ok"] and estado["metadata"]["acessos"] == 1

    # Atualizar a página na mesma sessão não consome outra abertura.
    segunda = publicador.abrir_relatorio_compartilhado(
        report_id, token="token", encryption_key=chave.decode()
    )
    assert segunda["ok"] and estado["metadata"]["acessos"] == 1

    # Duas novas sessões podem abrir; a quarta sessão é bloqueada.
    for esperado in (2, 3):
        monkeypatch.setattr(publicador.st, "session_state", {})
        resultado = publicador.abrir_relatorio_compartilhado(
            report_id, token="token", encryption_key=chave.decode()
        )
        assert resultado["ok"] and estado["metadata"]["acessos"] == esperado

    monkeypatch.setattr(publicador.st, "session_state", {})
    bloqueado = publicador.abrir_relatorio_compartilhado(
        report_id, token="token", encryption_key=chave.decode()
    )
    assert not bloqueado["ok"]
    assert "limite de 3" in bloqueado["mensagem"]
    assert estado["metadata"]["acessos"] == 3


def test_link_compartilhado_nao_consume_acesso_se_arquivo_invalido(monkeypatch):
    from cryptography.fernet import Fernet

    report_id = "b" * 48
    chave = Fernet.generate_key()
    estado = {
        "id": report_id, "limite": 3, "acessos": 0,
        "revogado": False,
        "arquivo": f"relatorios_compartilhados/{report_id}.enc",
    }
    monkeypatch.setattr(publicador, "_headers", lambda token: {})
    monkeypatch.setattr(publicador, "_ler_metadata", lambda *args: (dict(estado), "sha-0"))
    monkeypatch.setattr(publicador, "_get", lambda *args: (b"conteudo-corrompido", "blob"))
    put = Mock()
    monkeypatch.setattr(publicador, "_put", put)
    monkeypatch.setattr(publicador.st, "session_state", {})

    resultado = publicador.abrir_relatorio_compartilhado(
        report_id, token="token", encryption_key=chave.decode()
    )
    assert not resultado["ok"]
    assert put.call_count == 0
    assert estado["acessos"] == 0



def test_app_usa_link_individual_do_registro_nos_dois_pontos_de_abertura():
    from pathlib import Path
    source = Path("app.py").read_text(encoding="utf-8-sig")
    assert source.count("link = link_individual_do_registro(registro)") == 2
    assert 'link = str(registro["Link"]).strip()' not in source
    assert "nunca usa o catálogo genérico do bradesco como anúncio" in source.casefold()


def test_controle_consultas_renova_por_usuario_a_cada_24_horas(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import controle_consultas as controle

    agora = [datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)]
    estado = {"versao": 1, "consultas": {}, "ciclos": {}}
    monkeypatch.setattr(controle, "_config", lambda: ("token", None, "owner", "repo", "main"))
    monkeypatch.setattr(controle, "_agora_utc", lambda: agora[0])
    monkeypatch.setattr(controle, "_ler", lambda *args: (__import__("copy").deepcopy(estado), "sha"))
    def gravar(*args):
        estado.clear()
        estado.update(__import__("copy").deepcopy(args[5]))
        return True
    monkeypatch.setattr(controle, "_gravar", gravar)

    for _ in range(10):
        ok, total = controle.registrar_consulta("colaborador1")
        assert ok
    assert total == 10
    assert controle.registrar_consulta("colaborador1") == (False, 10)

    # Outro colaborador tem ciclo e saldo independentes.
    assert controle.registrar_consulta("colaborador2") == (True, 1)
    assert controle.obter_consultas("colaborador2") == 1

    # Atingidas 24 horas desde o início do ciclo do colaborador 1, o saldo renova.
    agora[0] += timedelta(hours=24)
    assert controle.registrar_consulta("colaborador1") == (True, 1)
    assert controle.obter_consultas("colaborador1") == 1


def test_controle_consultas_migra_contador_antigo_sem_creditos_extras():
    from datetime import datetime, timezone
    import controle_consultas as controle
    dados = {"versao": 1, "consultas": {"colaborador3": 7}}
    agora = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    usado, alterado = controle._uso_e_normalizar_ciclo(dados, "colaborador3", agora)
    assert usado == 7
    assert alterado is True
    assert dados["consultas"]["colaborador3"] == 7
    assert dados["ciclos"]["colaborador3"] == agora.isoformat()
