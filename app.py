
import json
import hashlib
import hmac
import unicodedata
import math
from pathlib import Path

import pandas as pd
import streamlit as st

from coleta.links_anuncios import (
    link_individual_do_registro as _resolver_link_individual,
    link_alternativo_do_registro,
)


# ==========================================================
# CONFIGURACOES
# ==========================================================

PASTA = Path(__file__).parent
ARQUIVO_BASE = PASTA / "coleta" / "base_consolidada_com_caixa.csv"
ARQUIVO_USUARIOS = PASTA / "usuarios.json"

# Acesso restrito: autenticação individual obrigatória.
# Os usuários são carregados de st.secrets["usuarios_json"] no Streamlit Cloud.
# Se a configuração estiver ausente, o aplicativo bloqueia o acesso (fail closed).
MODO_TESTE_SEM_LOGIN = False

st.set_page_config(
    page_title="ABIR TI | Leilões Imobiliários",
    page_icon="🏠",
    layout="wide"
)


# Links externos de relatórios: acesso limitado e independente do login.
# O conteúdo é criptografado antes de ser armazenado no GitHub público.
_share_id = st.query_params.get("compartilhar")
if _share_id:
    try:
        from relatorios.publicador_html_github import abrir_relatorio_compartilhado
        _resultado_share = abrir_relatorio_compartilhado(
            str(_share_id),
            token=st.secrets.get("github_token", ""),
            encryption_key=st.secrets.get("share_encryption_key", ""),
            owner=st.secrets.get("github_owner", "AvnerAbir"),
            repo=st.secrets.get("github_repo", "abir-ti-leiloes-imobiliarios"),
            branch=st.secrets.get("github_branch", "main"),
        )
        if _resultado_share.get("ok"):
            st.components.v1.html(_resultado_share["html"], height=1100, scrolling=True)
        else:
            st.title("ABIR TI · Relatório compartilhado")
            st.warning(_resultado_share.get("mensagem", "Este link não está disponível."))
            st.caption("Solicite ao responsável um novo link de compartilhamento.")
    except Exception:
        st.title("ABIR TI · Relatório compartilhado")
        st.error("Não foi possível validar este link. Ele pode estar expirado ou indisponível.")
    st.stop()


# ==========================================================
# IDENTIDADE VISUAL
# ==========================================================

st.markdown("""
<style>

.stApp {
    background-color: #F4F6F9;
}

.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
    max-width: 1450px;
}

.abir-header {
    background: #142B46;
    padding: 28px 32px;
    border-radius: 12px;
    margin-bottom: 25px;
    color: white;
}

.abir-logo {
    font-size: 32px;
    font-weight: 800;
    letter-spacing: 2px;
    margin-bottom: 3px;
}

.abir-subtitle {
    color: #D6E2EF;
    font-size: 13px;
    letter-spacing: 1px;
}

.abir-description {
    color: white;
    font-size: 15px;
    margin-top: 20px;
}

.metric-card {
    background: white;
    border: 1px solid #E1E7EF;
    border-radius: 10px;
    padding: 18px;
    text-align: center;
}

.metric-label {
    color: #65758A;
    font-size: 13px;
}

.metric-value {
    color: #142B46;
    font-size: 27px;
    font-weight: 750;
}

.section-title {
    color: #142B46;
    font-weight: 700;
}

.property-title {
    color: #142B46;
    font-size: 19px;
    font-weight: 700;
}

.property-info {
    color: #536579;
    font-size: 14px;
}


.stButton > button,
.stDownloadButton > button,
button[data-testid="stBaseButton-primary"],
button[data-testid="stBaseButton-secondary"] {
    background-color: #006B70 !important;
    color: #FFFFFF !important;
    border: 1px solid #006B70 !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
}

.stButton > button:hover,
.stDownloadButton > button:hover,
button[data-testid="stBaseButton-primary"]:hover,
button[data-testid="stBaseButton-secondary"]:hover {
    background-color: #004F54 !important;
    color: #FFFFFF !important;
    border-color: #004F54 !important;
}

.stButton > button:focus,
.stDownloadButton > button:focus,
button[data-testid="stBaseButton-primary"]:focus,
button[data-testid="stBaseButton-secondary"]:focus {
    box-shadow: 0 0 0 2px #80B8BA !important;
}
footer {
    visibility: hidden;
}

/* A consulta permanece visualizável, mas a impressão do navegador é bloqueada
   visualmente. Isto não substitui controle de acesso aos arquivos exportáveis. */
@media print {
    body, .stApp {
        display: none !important;
    }
}

</style>
""", unsafe_allow_html=True)


# ==========================================================
# FUNCOES DE AUTENTICACAO
# ==========================================================

def calcular_hash_senha(senha, salt):
    return hashlib.pbkdf2_hmac(
        "sha256",
        senha.encode("utf-8"),
        salt.encode("utf-8"),
        600000
    ).hex()

def carregar_usuarios():
    # Combina contas administrativas dos Secrets com contas locais protegidas
    # por hash. Os Secrets prevalecem em caso de nome de usuário duplicado.
    por_usuario = {}
    if ARQUIVO_USUARIOS.exists():
        try:
            with open(ARQUIVO_USUARIOS, "r", encoding="utf-8") as arquivo:
                locais = json.load(arquivo).get("usuarios", [])
            for cadastro in locais:
                nome = str(cadastro.get("usuario", "")).casefold()
                if nome:
                    por_usuario[nome] = cadastro
        except Exception:
            pass
    try:
        usuarios_json = st.secrets.get("usuarios_json")
        if usuarios_json:
            remotos = json.loads(usuarios_json).get("usuarios", [])
            for cadastro in remotos:
                nome = str(cadastro.get("usuario", "")).casefold()
                if nome:
                    por_usuario[nome] = cadastro
    except Exception:
        pass
    return list(por_usuario.values())


def validar_login(usuario, senha):

    usuarios = carregar_usuarios()

    if not usuarios:
        return False, None, None

    for cadastro in usuarios:

        usuario_cadastrado = cadastro.get("usuario", "")
        salt = cadastro.get("salt", "")
        hash_armazenado = cadastro.get("senha_hash", "")

        if usuario.casefold() == usuario_cadastrado.casefold():

            # Sobrescritas ficam em arquivo criptografado no GitHub; quando
            # existentes, prevalecem sobre o hash inicial dos Secrets.
            from seguranca.senhas_contas import obter_sobrescrita
            sobrescrita = obter_sobrescrita(usuario_cadastrado)
            if sobrescrita:
                salt = sobrescrita.get("salt", "")
                hash_armazenado = sobrescrita.get("senha_hash", "")

            hash_digitado = calcular_hash_senha(senha, salt)

            if salt and hash_armazenado and hmac.compare_digest(hash_digitado, hash_armazenado):
                return True, cadastro.get("perfil", "usuario"), usuario_cadastrado

    return False, None, None


def _credencial_atual(usuario):
    for cadastro in carregar_usuarios():
        if str(cadastro.get("usuario", "")).casefold() == str(usuario).casefold():
            salt = cadastro.get("salt", "")
            senha_hash = cadastro.get("senha_hash", "")
            try:
                from seguranca.senhas_contas import obter_sobrescrita
                sobrescrita = obter_sobrescrita(cadastro.get("usuario", ""))
                if sobrescrita:
                    salt = sobrescrita.get("salt", "")
                    senha_hash = sobrescrita.get("senha_hash", "")
            except Exception:
                pass
            return cadastro.get("usuario", ""), salt, senha_hash
    return None, "", ""


def tratar_link_redefinicao():
    token = st.query_params.get("reset")
    if not token:
        return
    from seguranca.redefinicao_senha import validar_token, impressao_credencial
    segredo = st.secrets.get("redefinicao_secret", "")
    payload = validar_token(str(token), segredo) if segredo else None
    usuario, salt, senha_hash = (None, "", "")
    if payload:
        usuario, salt, senha_hash = _credencial_atual(payload.get("u", ""))
    if (not payload or not usuario
            or payload.get("imp") != impressao_credencial(salt, senha_hash)):
        st.error("Link inválido ou expirado. Peça um novo em “Redefinir senha”.")
        st.stop()
    st.subheader("Criar nova senha")
    with st.form("form_nova_senha"):
        nova = st.text_input("Nova senha (mínimo 12 caracteres)", type="password")
        confirmar = st.text_input("Confirmar nova senha", type="password")
        salvar = st.form_submit_button("Salvar nova senha", use_container_width=True)
    if salvar:
        if len(nova) < 12:
            st.error("Use uma senha com pelo menos 12 caracteres.")
        elif nova != confirmar:
            st.error("A confirmação não confere.")
        else:
            import secrets as _secrets
            from seguranca.senhas_contas import salvar_sobrescrita
            novo_salt = _secrets.token_hex(16)
            salvar_sobrescrita(usuario, novo_salt, calcular_hash_senha(nova, novo_salt))
            st.query_params.clear()
            st.success("Senha redefinida. Entre com a nova senha.")
    st.stop()


def _aba_redefinir_senha():
    import time as _time
    st.caption("Informe seu usuário. Se houver e-mail cadastrado, "
               "enviaremos um link para criar uma nova senha.")
    with st.form("form_redefinir"):
        usuario = st.text_input("Usuário", key="reset_usuario")
        pedir = st.form_submit_button("Enviar link de redefinição",
                                      use_container_width=True)
    if not pedir:
        return
    ultimo = st.session_state.get("reset_ultimo_pedido", 0)
    if _time.time() - ultimo < 60:
        st.info("Aguarde um minuto antes de pedir outro link.")
        return
    st.session_state["reset_ultimo_pedido"] = _time.time()
    try:
        from seguranca.redefinicao_senha import gerar_token, mapa_emails, enviar_link
        segredo = st.secrets.get("redefinicao_secret", "")
        cadastrado, salt, senha_hash = _credencial_atual(usuario.strip())
        email = mapa_emails(st.secrets).get(str(cadastrado or "").casefold())
        if segredo and cadastrado and email:
            token = gerar_token(cadastrado, salt, senha_hash, segredo)
            base = str(st.secrets.get("app_base_url", "")).rstrip("/")
            enviar_link(st.secrets, email, f"{base}/?reset={token}")
    except Exception:
        pass
    st.success("Se houver uma conta com e-mail cadastrado para esse usuário, "
               "o link de redefinição foi enviado. Confira também o spam.")


def verificar_acesso():

    if MODO_TESTE_SEM_LOGIN:
        st.session_state["autenticado"] = True
        st.session_state["perfil_atual"] = "Acesso temporário"
        return True

    usuarios = carregar_usuarios()

    if not usuarios:

        st.error(
            "Acesso indisponível. A configuração dos usuários "
            "precisa ser realizada."
        )
        st.stop()

    if st.session_state.get("autenticado", False):
        return True

    tratar_link_redefinicao()

    st.markdown("""
    <div class="abir-header">
        <div class="abir-logo">ABIR TI</div>
        <div class="abir-subtitle">
            INTELIGÊNCIA EM LEILÕES IMOBILIÁRIOS
        </div>
    </div>
    """, unsafe_allow_html=True)

    aba_entrar, aba_reset = st.tabs(["Entrar", "Redefinir senha"])

    with aba_entrar:
        st.subheader("Acesso à plataforma")
        st.caption("Área restrita para usuários autorizados.")

        with st.form("form_login"):

            usuario = st.text_input("Usuário")
            senha = st.text_input("Senha", type="password")

            entrar = st.form_submit_button(
                "Entrar",
                use_container_width=True
            )

        if entrar:

            sucesso, perfil, usuario_autenticado = validar_login(usuario.strip(), senha)

            if sucesso:

                st.session_state["autenticado"] = True
                st.session_state["perfil_atual"] = perfil
                st.session_state["usuario_atual"] = usuario_autenticado
                try:
                    from auditoria.auditoria import registrar_evento
                    registrar_evento(usuario_autenticado, perfil, "login")
                except Exception as exc:
                    st.warning(f"Login realizado, mas não foi possível gravar a auditoria: {exc}")

                st.rerun()

            else:
                st.error("Usuário ou senha inválidos.")

    with aba_reset:
        _aba_redefinir_senha()

    st.stop()


# ==========================================================
# CARREGAMENTO DA BASE
# ==========================================================

@st.cache_data(ttl=60)
def carregar_imoveis():

    if not ARQUIVO_BASE.exists():
        return pd.DataFrame()

    df = pd.read_csv(
        ARQUIVO_BASE,
        encoding="utf-8-sig",
        dtype=str
    )

    return df.fillna("")


# ==========================================================
# FUNCOES AUXILIARES
# ==========================================================

def opcoes_coluna(df, coluna):

    if coluna not in df.columns:
        return []

    valores = df[coluna].astype(str).str.strip()

    valores = valores[
        (valores != "") &
        (valores.str.lower() != "nan")
    ]

    return sorted(
        valores.unique().tolist(),
        key=str.casefold
    )


def mostrar_valor(valor):

    if pd.isna(valor):
        return "Não informado"

    valor = str(valor).strip()

    if not valor or valor.lower() == "nan":
        return "Não informado"

    return valor


def link_individual_do_registro(registro):
    """Nunca usa o catálogo genérico do Bradesco como anúncio; delega por fonte."""
    return _resolver_link_individual(registro)


def renderizar_link_anuncio(link, rotulo="Abrir anúncio", link_alternativo=""):
    """Mostra o anúncio individual e uma alternativa individual quando disponível."""
    link = str(link or "").strip()
    if not link.startswith(("http://", "https://")):
        return

    st.link_button(rotulo, link, use_container_width=True)

    alternativo = str(link_alternativo or "").strip()
    if alternativo.startswith(("http://", "https://")) and alternativo != link:
        st.caption(
            "Se o portal oficial não abrir, consulte a ficha individual alternativa "
            "do mesmo imóvel."
        )
        st.link_button(
            "Abrir ficha direta deste imóvel na Caixa",
            alternativo,
            use_container_width=True
        )


def normalizar_texto(texto):

    texto = str(texto).strip().casefold()

    return "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caractere) != "Mn"
    )


def _identidade_atual():
    return (
        normalizar_texto(st.session_state.get("usuario_atual", "")),
        normalizar_texto(st.session_state.get("perfil_atual", "")),
    )


def usuario_e_admin():
    usuario, perfil = _identidade_atual()
    return usuario in {"admin", "administrador"} or perfil in {"admin", "administrador", "administrativo"}


# Grafias reconhecidas da Dra. Vanessa Cavalcanti (inclui a grafia
# "cavancanti", como o nome dela já foi escrito). A comparação é feita
# sobre texto normalizado: sem acentos, sem caixa e sem separadores,
# para casar logins como "vanessa.cavalcanti", "dra_vanessa",
# "VanessaCavalcanti" ou perfil "Dra. Vanessa".
_MARCADORES_VANESSA = ("vanessa", "cavalcanti", "cavancanti")


def _texto_identidade(valor):
    return "".join(
        caractere
        for caractere in normalizar_texto(valor)
        if caractere.isalnum()
    )


def usuario_e_vanessa():
    """Dra. Vanessa Cavalcanti: acesso ilimitado e relatórios liberados.

    Reconhece a conta por usuário, perfil ou nome da sessão, em qualquer
    grafia conhecida do nome dela. É a única porta de identificação:
    limite_consultas_usuario() e usuario_pode_acessar_relatorios()
    dependem desta função, então corrigir aqui libera consultas sem
    limite, download CSV, relatório Word, relatório HTML e auditoria.
    """
    candidatos = (
        st.session_state.get("usuario_atual", ""),
        st.session_state.get("perfil_atual", ""),
        st.session_state.get("nome_atual", ""),
        st.session_state.get("nome", ""),
    )
    for candidato in candidatos:
        texto = _texto_identidade(candidato)
        if texto and any(marcador in texto for marcador in _MARCADORES_VANESSA):
            return True
    return False


def usuario_e_tassiana():
    usuario, perfil = _identidade_atual()
    return "tassiana" in usuario or "tassiana" in perfil


def limite_consultas_usuario():
    """Admin e Dra. Vanessa são ilimitados; Dra. Tassiana tem 30; demais 10."""
    _, perfil = _identidade_atual()
    if MODO_TESTE_SEM_LOGIN and perfil == "acesso temporario":
        return None
    if usuario_e_admin() or usuario_e_vanessa():
        return None
    if usuario_e_tassiana():
        return 30
    return 10


def usuario_pode_acessar_relatorios():
    """Somente o administrador e a Dra. Vanessa podem gerar/exportar relatórios."""
    _, perfil = _identidade_atual()
    if MODO_TESTE_SEM_LOGIN and perfil == "acesso temporario":
        return True
    return usuario_e_admin() or usuario_e_vanessa()


def classificar_registro(valor):

    valor = normalizar_texto(valor)
    valor = valor.replace("?", "a")

    if valor in ["valido", "valida"]:
        return "V\u00e1lido"

    if valor == "parcial":
        return "Parcial"

    if valor == "erro":
        return "Erro"

    return "Parcial"



def classificar_modalidade(valor):

    valor = normalizar_texto(valor)

    if valor in ["leilao sfi", "extrajudicial", "judicial"]:
        return "Leil\u00e3o"

    if valor == "venda direta online":
        return "Venda direta"

    if valor == "venda online":
        return "Venda online"

    if valor == "licitacao aberta":
        return "Licita\u00e7\u00e3o"

    return "N\u00e3o identificada"


def numero_formatado(valor):

    return f"{valor:,}".replace(",", ".")


# ==========================================================
# AUTENTICACAO E MENU PRINCIPAL
# ==========================================================

verificar_acesso()

# Troca de senha da conta administrativa — o novo segredo nunca é exibido.
if usuario_e_admin():
    with st.sidebar.expander("🔐 Segurança — alterar senha"):
        st.caption("Altere a senha da sua própria conta administrativa. A nova senha será armazenada criptografada.")
        with st.form("form_alterar_senha_admin"):
            senha_atual_admin = st.text_input("Senha atual", type="password")
            nova_senha_admin = st.text_input("Nova senha", type="password")
            confirmar_senha_admin = st.text_input("Confirmar nova senha", type="password")
            salvar_senha_admin = st.form_submit_button("Salvar nova senha", use_container_width=True)
        if salvar_senha_admin:
            usuario_logado = str(st.session_state.get("usuario_atual", "")).strip()
            ok_atual, perfil_atual, _ = validar_login(usuario_logado, senha_atual_admin)
            if not ok_atual or not usuario_e_admin():
                st.error("A senha atual não confere.")
            elif len(nova_senha_admin) < 12:
                st.error("Use uma senha com pelo menos 12 caracteres.")
            elif nova_senha_admin != confirmar_senha_admin:
                st.error("A confirmação da nova senha não confere.")
            elif nova_senha_admin == senha_atual_admin:
                st.error("A nova senha precisa ser diferente da atual.")
            else:
                try:
                    import secrets
                    from seguranca.senhas_contas import salvar_sobrescrita
                    novo_salt = secrets.token_hex(16)
                    novo_hash = calcular_hash_senha(nova_senha_admin, novo_salt)
                    salvar_sobrescrita(usuario_logado, novo_salt, novo_hash)
                    st.success("Senha administrativa alterada. Use a nova senha no próximo acesso.")
                    st.session_state.pop("autenticado", None)
                    st.session_state.pop("usuario_atual", None)
                    st.session_state.pop("perfil_atual", None)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Não foi possível alterar a senha: {exc}")

# O modo de consulta precisa ser definido antes de qualquer referência
# a ele. A área histórica também não deve carregar a base ativa.
with st.sidebar:
    st.markdown("## ABIR TI")
    st.caption("Inteligência em leilões imobiliários")
    opcoes_area = ["Imóveis disponíveis", "Leilões encerrados — últimos 5 anos"]
    if usuario_e_admin() or usuario_e_vanessa():
        opcoes_area.append("Auditoria de utilização")
    modo_consulta = st.radio(
        "Área de consulta",
        opcoes_area,
        index=0,
        key="abir_modo_consulta"
    )
    st.divider()
    if not MODO_TESTE_SEM_LOGIN:
        if st.button("Sair da plataforma", use_container_width=True):
            st.session_state["autenticado"] = False
            st.session_state["perfil_atual"] = None
            st.session_state["usuario_atual"] = None
            st.rerun()

if modo_consulta == "Auditoria de utilização":
    if usuario_e_admin() or usuario_e_vanessa():
        from auditoria.auditoria import mostrar_painel_auditoria
        mostrar_painel_auditoria()
    else:
        st.error("Acesso não autorizado.")
    st.stop()

if modo_consulta == "Leilões encerrados — últimos 5 anos":
    from historico.consulta_leiloes_encerrados import mostrar_consulta_historica
    mostrar_consulta_historica(
        PASTA,
        permitir_exportacao=usuario_pode_acessar_relatorios(),
        limite_consultas=limite_consultas_usuario(),
    )
    st.stop()

# A base de oportunidades atuais só é carregada quando essa área é escolhida.
df = carregar_imoveis()

if df.empty:

    st.error("A base consolidada não foi encontrada ou está vazia.")

    st.info(
        "Verifique o arquivo "
        "coleta/base_consolidada_com_caixa.csv"
    )

    st.stop()


# ==========================================================
# VALIDACAO MINIMA DE LOCALIZACAO
# ==========================================================

# Não apresenta "NE" ou códigos numéricos como se fossem UF/município.
# A base original é preservada; a correção é aplicada somente na camada do app.
ufs_validas_abir = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO",
    "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
    "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"
}
estado_base = df["Estado"].astype(str).str.strip().str.upper()
municipio_base = df["Municipio"].astype(str).str.strip()
uf_invalida = ~estado_base.isin(ufs_validas_abir)
municipio_vazio = municipio_base.eq("")
municipio_numerico_sem_uf = uf_invalida & municipio_base.str.fullmatch(r"\d+").fillna(False)
localizacao_invalida = uf_invalida | municipio_vazio

df.loc[uf_invalida, "Estado"] = ""
df.loc[municipio_numerico_sem_uf, "Municipio"] = ""
if "Classificacao" in df.columns:
    df.loc[localizacao_invalida, "Classificacao"] = "Erro"

QUANTIDADE_LOCALIZACAO_INVALIDA = int(localizacao_invalida.sum())


# ==========================================================
# GARANTIR COLUNAS
# ==========================================================

colunas_necessarias = [
    "Site_Origem",
    "Modalidade",
    "Codigo_Imovel",
    "Codigo_Leilao",
    "Numero_Lote",
    "Tipo_Imovel",
    "Estado",
    "Municipio",
    "Bairro",
    "Endereco",
    "Area_Terreno",
    "Area_Construida",
    "Valor_Avaliacao",
    "Data_Primeira_Praca",
    "Valor_Primeira_Praca",
    "Data_Segunda_Praca",
    "Valor_Segunda_Praca",
    "Lance_Inicial",
    "Data_Lance_Inicial",
    "Incremento",
    "Matricula",
    "Processo",
    "Ocupacao",
    "Link",
    "Link_Relacao_Leilao",
    "Situacao_Extracao",
    "Classificacao"
]

for coluna in colunas_necessarias:

    if coluna not in df.columns:
        df[coluna] = ""


# Registros sem classificação recebida e sem código individual não devem
# aparecer como "válidos" nem desaparecer dos indicadores de qualidade.
classificacao_vazia = df["Classificacao"].astype(str).str.strip().eq("")
codigo_vazio = df["Codigo_Imovel"].astype(str).str.strip().eq("")
link_invalido = ~df["Link"].astype(str).str.strip().str.startswith(
    ("http://", "https://")
)
df.loc[classificacao_vazia | codigo_vazio, "Classificacao"] = "Parcial"
df.loc[link_invalido, "Classificacao"] = "Erro"


df["Classificacao_Exibicao"] = (
    df["Classificacao"].apply(classificar_registro)
)

if QUANTIDADE_LOCALIZACAO_INVALIDA:
    st.caption(
        f"Qualidade cadastral: {QUANTIDADE_LOCALIZACAO_INVALIDA} registros sem UF/município válido "
        "foram sinalizados como erro. Os anúncios originais permanecem disponíveis pelos links."
    )

df["Categoria_Modalidade"] = (
    df["Modalidade"].apply(classificar_modalidade)
)


# ==========================================================
# CABECALHO
# ==========================================================


st.markdown(
    """
    <div class="abir-header">
        <div class="abir-logo">ABIR TI</div>
        <div class="abir-subtitle">
            INTELIGÊNCIA EM LEILÕES IMOBILIÁRIOS
        </div>
        <div class="abir-description">
            Encontre oportunidades imobiliárias.<br>
            Consulte imóveis de leilões judiciais e extrajudiciais
            em diferentes portais, em um só lugar.
        </div>
    </div>
    """,
    unsafe_allow_html=True
)


if st.session_state.get("perfil_atual"):

    st.caption(
        f"Usuário conectado: {st.session_state['perfil_atual']}"
    )


# ==========================================================
# FILTROS DA ÁREA DE IMÓVEIS DISPONÍVEIS
# ==========================================================

with st.sidebar:
    st.subheader("Filtros de pesquisa")


# ==========================================================
# INDICADORES
# ==========================================================

total = len(df)

validos = (
    df["Classificacao_Exibicao"] == "Válido"
).sum()

parciais = (
    df["Classificacao_Exibicao"] == "Parcial"
).sum()

erros = (
    df["Classificacao_Exibicao"] == "Erro"
).sum()


st.markdown(
    '<h3 class="section-title">Visão geral da base</h3>',
    unsafe_allow_html=True
)

col1, col2, col3, col4 = st.columns(4)

indicadores = [
    (col1, "Total de imóveis", total),
    (col2, "Cadastros válidos", validos),
    (col3, "Cadastros parciais", parciais),
    (col4, "Possíveis problemas", erros)
]

for coluna, titulo, valor in indicadores:

    with coluna:

        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-label">{titulo}</div>
            <div class="metric-value">
                {numero_formatado(valor)}
            </div>
        </div>
        """, unsafe_allow_html=True)


# ==========================================================
# FILTROS
# ==========================================================

st.divider()

st.markdown(
    '<h3 class="section-title">Localize seu imóvel</h3>',
    unsafe_allow_html=True
)


with st.sidebar:

    estados = ["Todos"] + opcoes_coluna(df, "Estado")

    try:
        from coleta.status_leilao import aplicar as _aplicar_status
        df = pd.DataFrame(_aplicar_status(df.to_dict('records'), __import__('datetime').date.today()))
    except Exception:
        if "Status_Leilao" not in df.columns:
            df["Status_Leilao"] = "disponivel"
    _rotulos_status = {"Disponíveis": "disponivel", "Vencidos aguardando confirmação": "vencido_aguardando_confirmacao", "Retirados da fonte": "retirado_da_fonte", "Encerrados confirmados": "encerrado_confirmado"}
    _contagens = df["Status_Leilao"].value_counts().to_dict() if "Status_Leilao" in df.columns else {}
    filtro_status = st.selectbox("Situação do leilão", list(_rotulos_status) + ["Todos (separados, com aviso)"], index=0, help="Padrão: somente disponíveis. Vencidos e retirados ficam separados e exigem confirmação na fonte.")
    st.caption("Disponíveis: " + str(_contagens.get("disponivel", 0)) + " · Vencidos aguardando confirmação: " + str(_contagens.get("vencido_aguardando_confirmacao", 0)) + " · Retirados: " + str(_contagens.get("retirado_da_fonte", 0)) + " · Encerrados: " + str(_contagens.get("encerrado_confirmado", 0)))
    if filtro_status != "Disponíveis":
        st.warning("Aviso: esta visão inclui imóveis vencidos, retirados ou encerrados, separados dos disponíveis. Confirme na fonte oficial antes de qualquer proposta.")
    if filtro_status in _rotulos_status:
        df = df[df["Status_Leilao"] == _rotulos_status[filtro_status]]
    estado = st.selectbox(
        "Estado (UF)",
        estados
    )

    base_municipios = df.copy()

    if estado != "Todos":

        base_municipios = base_municipios[
            base_municipios["Estado"] == estado
        ]

    municipios = ["Todos"] + opcoes_coluna(
        base_municipios,
        "Municipio"
    )

    municipio = st.selectbox(
        "Município",
        municipios
    )

    base_bairros = base_municipios.copy()

    if municipio != "Todos":

        base_bairros = base_bairros[
            base_bairros["Municipio"] == municipio
        ]

    bairros = ["Todos"] + opcoes_coluna(
        base_bairros,
        "Bairro"
    )

    bairro = st.selectbox(
        "Bairro",
        bairros
    )

    portais = ["Todos"] + opcoes_coluna(
        df,
        "Site_Origem"
    )

    portal = st.selectbox(
        "Portal",
        portais
    )

    tipos = ["Todos"] + opcoes_coluna(
        df,
        "Tipo_Imovel"
    )

    tipo = st.selectbox(
        "Tipo de imóvel",
        tipos
    )

    categorias = ["Todas"] + opcoes_coluna(
        df,
        "Categoria_Modalidade"
    )

    categoria_modalidade = st.selectbox(
        "Categoria da oportunidade",
        categorias
    )

    situacoes = [
        "Válidos e parciais",
        "Somente válidos",
        "Somente parciais",
        "Todos, incluindo erros"
    ]

    situacao = st.selectbox(
        "Classificação do cadastro",
        situacoes
    )


# ==========================================================
# APLICAR FILTROS
# ==========================================================

resultado = df.copy()

if estado != "Todos":

    resultado = resultado[
        resultado["Estado"] == estado
    ]

if municipio != "Todos":

    resultado = resultado[
        resultado["Municipio"] == municipio
    ]

if bairro != "Todos":

    resultado = resultado[
        resultado["Bairro"] == bairro
    ]

if portal != "Todos":

    resultado = resultado[
        resultado["Site_Origem"] == portal
    ]

if tipo != "Todos":

    resultado = resultado[
        resultado["Tipo_Imovel"] == tipo
    ]

if categoria_modalidade != "Todas":

    resultado = resultado[
        resultado["Categoria_Modalidade"] == categoria_modalidade
    ]


if situacao == "Válidos e parciais":

    resultado = resultado[
        resultado["Classificacao_Exibicao"].isin(
            ["Válido", "Parcial"]
        )
    ]

elif situacao == "Somente válidos":

    resultado = resultado[
        resultado["Classificacao_Exibicao"] == "Válido"
    ]

elif situacao == "Somente parciais":

    resultado = resultado[
        resultado["Classificacao_Exibicao"] == "Parcial"
    ]


# ==========================================================
# PESQUISA LIVRE
# ==========================================================

pesquisa = st.text_input(
    "Pesquisar por endereço, código, processo ou palavra-chave",
    placeholder="Ex.: apartamento, Brasília, 235138..."
)

if pesquisa.strip():

    termo = normalizar_texto(pesquisa)

    colunas_busca = [
        "Codigo_Imovel",
        "Codigo_Leilao",
        "Numero_Lote",
        "Tipo_Imovel",
        "Estado",
        "Municipio",
        "Bairro",
        "Endereco",
        "Processo",
        "Matricula",
        "Site_Origem",
        "Modalidade"
    ]

    mascara = pd.Series(
        False,
        index=resultado.index
    )

    for coluna in colunas_busca:

        mascara |= (
            resultado[coluna]
            .apply(normalizar_texto)
            .str.contains(
                termo,
                regex=False,
                na=False
            )
        )

    resultado = resultado[mascara]


# ==========================================================
# CONTROLE DE CONSULTAS DOS COLABORADORES
# ==========================================================

limite_atual = limite_consultas_usuario()
if limite_atual is not None:
    from controle_consultas import exigir_consulta
    exigir_consulta(
        st.session_state.get("usuario_atual", ""),
        {
            "estado": estado, "municipio": municipio, "bairro": bairro,
            "portal": portal, "tipo": tipo, "modalidade": categoria_modalidade,
            "situacao": situacao, "pesquisa": pesquisa.strip(),
        },
        area="imoveis",
        limite=limite_atual,
    )

# Registra uma pesquisa por combinação de filtros, uma única vez por sessão.
_parametros_auditoria = {
    "estado": estado, "municipio": municipio, "bairro": bairro,
    "portal": portal, "tipo": tipo, "modalidade": categoria_modalidade,
    "situacao": situacao, "termo": pesquisa.strip(),
}
_fingerprint_auditoria = hashlib.sha256(
    json.dumps(_parametros_auditoria, ensure_ascii=False, sort_keys=True).encode("utf-8")
).hexdigest()
_pesquisas_auditadas = st.session_state.setdefault("abir_auditoria_pesquisas", set())
if _fingerprint_auditoria not in _pesquisas_auditadas:
    try:
        from auditoria.auditoria import registrar_evento
        registrar_evento(
            st.session_state.get("usuario_atual", ""),
            st.session_state.get("perfil_atual", ""),
            "consulta_confirmada",
            _parametros_auditoria,
        )
        _pesquisas_auditadas.add(_fingerprint_auditoria)
    except Exception as exc:
        st.warning(f"Pesquisa realizada, mas não foi possível gravar a auditoria: {exc}")


# ==========================================================
# RESULTADOS
# ==========================================================

st.divider()

st.markdown(
    '<h3 class="section-title">Imóveis encontrados</h3>',
    unsafe_allow_html=True
)

total_resultados = len(resultado)

st.write(
    f"**{numero_formatado(total_resultados)} imóveis encontrados**"
)


# Identificação estável dos imóveis selecionados para o relatório.
if "abir_imoveis_selecionados" not in st.session_state:
    st.session_state["abir_imoveis_selecionados"] = set()

def _id_imovel_abir(registro):
    partes = [
        registro.get("Site_Origem", ""), registro.get("Codigo_Imovel", ""),
        registro.get("Codigo_Leilao", ""), registro.get("Numero_Lote", ""),
        registro.get("Estado", ""), registro.get("Municipio", ""),
        registro.get("Endereco", ""), registro.get("Link", "")
    ]
    normalizadas = [
        str(parte).strip().casefold() for parte in partes
        if str(parte).strip().casefold() not in ("", "nan", "none", "null")
    ]
    return hashlib.sha1("|".join(normalizadas).encode("utf-8")).hexdigest()

def _chave_selecao_abir(registro, indice=None):
    return "abir_selecionar_" + _id_imovel_abir(registro)


# RELATÓRIO WORD — acesso junto aos resultados da pesquisa.
ids_selecionados = st.session_state.get("abir_imoveis_selecionados", set())
mascara_selecionados = resultado.apply(
    lambda linha: _id_imovel_abir(linha) in ids_selecionados, axis=1
)
dados_selecionados = resultado.loc[mascara_selecionados].copy()
if not dados_selecionados.empty:
    dados_selecionados["_id_relatorio_abir"] = dados_selecionados.apply(_id_imovel_abir, axis=1)
    dados_selecionados = dados_selecionados.drop_duplicates(
        subset=["_id_relatorio_abir"], keep="first"
    ).drop(columns=["_id_relatorio_abir"])
quantidade_selecionada = len(dados_selecionados)




if resultado.empty:

    st.info("Nenhum imóvel corresponde aos filtros selecionados.")

else:

    resultado = resultado.reset_index(drop=True)

    # ------------------------------------------------------
    # DOWNLOAD
    # ------------------------------------------------------

    csv_resultado = resultado.drop(
        columns=["Classificacao_Exibicao"],
        errors="ignore"
    ).to_csv(
        index=False,
        sep=";"
    ).encode("utf-8-sig")

    if usuario_pode_acessar_relatorios():
        st.download_button(
            "📥 Baixar resultados da pesquisa",
            data=csv_resultado,
            file_name="resultado_leiloes.csv",
            mime="text/csv"
        )


    # ------------------------------------------------------
    # PAGINACAO
    # ------------------------------------------------------

    por_pagina = 20

    total_paginas = math.ceil(
        total_resultados / por_pagina
    )

    if total_paginas > 1:

        pagina = st.selectbox(
            "Página de resultados",
            list(range(1, total_paginas + 1)),
            key="pagina_resultados_abir"
        )

    else:
        pagina = 1

    inicio = (pagina - 1) * por_pagina
    fim = inicio + por_pagina

    resultados_pagina = resultado.iloc[inicio:fim]

    st.caption(
        f"Exibindo {inicio + 1} até "
        f"{min(fim, total_resultados)} "
        f"de {numero_formatado(total_resultados)} imóveis."
    )

    # ------------------------------------------------------
    # SELECAO PERSISTENTE ENTRE PAGINAS
    # ------------------------------------------------------

    if "abir_imoveis_selecionados" not in st.session_state:
        st.session_state["abir_imoveis_selecionados"] = set()

    def _id_imovel_abir(registro):
        # Link sozinho não é identificador: vários lotes podem compartilhar
        # a mesma página de leilão. Combina portal, código/lote e localização.
        partes = [
            registro.get("Site_Origem", ""),
            registro.get("Codigo_Imovel", ""),
            registro.get("Codigo_Leilao", ""),
            registro.get("Numero_Lote", ""),
            registro.get("Estado", ""),
            registro.get("Municipio", ""),
            registro.get("Endereco", ""),
            registro.get("Link", "")
        ]
        normalizadas = [
            str(parte).strip().casefold()
            for parte in partes
            if str(parte).strip().casefold() not in ("", "nan", "none", "null")
        ]
        identificador = "|".join(normalizadas)
        return hashlib.sha1(identificador.encode("utf-8")).hexdigest()

    def _chave_selecao_abir(registro, indice=None):
        return "abir_selecionar_" + _id_imovel_abir(registro)

    itens_pagina = []
    for indice_resultado, registro in resultados_pagina.iterrows():
        identificador = _id_imovel_abir(registro)
        chave = _chave_selecao_abir(registro)
        itens_pagina.append((identificador, chave))
        if chave not in st.session_state:
            st.session_state[chave] = (
                identificador in st.session_state["abir_imoveis_selecionados"]
            )

    def _atualizar_selecao_abir(identificador, chave):
        selecionados = set(
            st.session_state.get("abir_imoveis_selecionados", set())
        )
        if st.session_state.get(chave, False):
            selecionados.add(identificador)
        else:
            selecionados.discard(identificador)
        st.session_state["abir_imoveis_selecionados"] = selecionados

    def _marcar_pagina_abir():
        selecionados = set(
            st.session_state.get("abir_imoveis_selecionados", set())
        )
        for identificador, chave in itens_pagina:
            selecionados.add(identificador)
            st.session_state[chave] = True
        st.session_state["abir_imoveis_selecionados"] = selecionados

    def _limpar_pagina_abir():
        selecionados = set(
            st.session_state.get("abir_imoveis_selecionados", set())
        )
        for identificador, chave in itens_pagina:
            selecionados.discard(identificador)
            st.session_state[chave] = False
        st.session_state["abir_imoveis_selecionados"] = selecionados

    col_marcar, col_limpar = st.columns(2)

    with col_marcar:
        st.button(
            "Selecionar todos nesta página",
            key=f"abir_marcar_pagina_{pagina}",
            on_click=_marcar_pagina_abir,
            use_container_width=True
        )

    with col_limpar:
        st.button(
            "Limpar seleção desta página",
            key=f"abir_limpar_pagina_{pagina}",
            on_click=_limpar_pagina_abir,
            use_container_width=True
        )

    eventos_imoveis_pagina = []
    vistos_sessao = st.session_state.setdefault("abir_auditoria_imoveis_exibidos", set())

    for indice_resultado, registro in resultados_pagina.iterrows():

        identificador = _id_imovel_abir(registro)
        chave_selecao = _chave_selecao_abir(registro)

        with st.container(border=True):

            col_esquerda, col_direita = st.columns([3, 1])

            with col_esquerda:

                if usuario_pode_acessar_relatorios():
                    st.checkbox(
                        "Selecionar este imóvel para o relatório",
                        key=chave_selecao,
                        on_change=_atualizar_selecao_abir,
                        args=(identificador, chave_selecao)
                    )


            col_esquerda, col_direita = st.columns([3, 1])

            with col_esquerda:

                st.markdown(
                    f"**{mostrar_valor(registro['Tipo_Imovel'])}**"
                    f" — {mostrar_valor(registro['Municipio'])}/"
                    f"{mostrar_valor(registro['Estado'])}"
                )

                st.caption(
                    f"{mostrar_valor(registro['Site_Origem'])} "
                    f" | {mostrar_valor(registro['Modalidade'])}"
                )

                st.write(
                    f"**Bairro:** {mostrar_valor(registro['Bairro'])}"
                )

                st.write(
                    f"**Endereço:** {mostrar_valor(registro['Endereco'])}"
                )

                st.write(
                    f"**Código:** {mostrar_valor(registro['Codigo_Imovel'])}"
                )

            with col_direita:

                classificacao = mostrar_valor(
                    registro["Classificacao_Exibicao"]
                )

                st.write("**Cadastro**")

                st.write(classificacao)

                st.write("**Avaliação**")

                st.write(
                    mostrar_valor(registro["Valor_Avaliacao"])
                )

                link = link_individual_do_registro(registro)

                if link.startswith(("http://", "https://")):
                    renderizar_link_anuncio(link, "Abrir anúncio", link_alternativo_do_registro(registro))
                    if identificador not in vistos_sessao:
                        eventos_imoveis_pagina.append({
                            "evento": "imovel_exibido",
                            "detalhes": {
                                "codigo_imovel": mostrar_valor(registro.get("Codigo_Imovel", "")),
                                "portal": mostrar_valor(registro.get("Site_Origem", "")),
                                "municipio": mostrar_valor(registro.get("Municipio", "")),
                                "uf": mostrar_valor(registro.get("Estado", "")),
                            },
                        })
                        vistos_sessao.add(identificador)
    
    if eventos_imoveis_pagina:
        try:
            from auditoria.auditoria import registrar_eventos
            registrar_eventos(
                st.session_state.get("usuario_atual", ""),
                st.session_state.get("perfil_atual", ""),
                eventos_imoveis_pagina,
            )
        except Exception as exc:
            st.warning(f"Imóveis exibidos, mas não foi possível gravar a auditoria desta página: {exc}")


    # Seleção e geração de relatórios são exclusivas dos perfis autorizados.
    if usuario_pode_acessar_relatorios():
        # O painel fica depois das caixas de seleção, para que a contagem
        # e a disponibilidade do botão reflitam a seleção recém-realizada.
        ids_selecionados = st.session_state.get("abir_imoveis_selecionados", set())
        mascara_selecionados = resultado.apply(
            lambda linha: _id_imovel_abir(linha) in ids_selecionados, axis=1
        )
        dados_selecionados = resultado.loc[mascara_selecionados].copy()
        if not dados_selecionados.empty:
            dados_selecionados["_id_relatorio_abir"] = dados_selecionados.apply(_id_imovel_abir, axis=1)
            dados_selecionados = dados_selecionados.drop_duplicates(
                subset=["_id_relatorio_abir"], keep="first"
            ).drop(columns=["_id_relatorio_abir"])
        quantidade_selecionada = len(dados_selecionados)

        st.divider()
        with st.expander("📊 Relatório Word — Inteligência Imobiliária", expanded=True):
            st.write(f"Imóveis selecionados para o relatório: **{quantidade_selecionada}**")
            st.caption("Marque os imóveis nas caixas de seleção dos resultados abaixo.")
            incluir_geografia = st.checkbox(
                "Incluir pesquisa geográfica no OpenStreetMap",
                value=True, key="geografia_relatorio_abir_v4"
            )
            if incluir_geografia:
                st.caption("Equipamentos e serviços próximos serão pesquisados quando houver endereço ou bairro localizável. Segurança pública e Defesa Civil permanecem como estatísticas municipais.")
            if st.button(
                "Gerar relatório Word", key="gerar_relatorio_abir_v2",
                type="primary",
                use_container_width=True
            ):
                if quantidade_selecionada == 0:
                    st.warning("Selecione pelo menos um imóvel nas caixas de seleção dos resultados.")
                elif quantidade_selecionada > 100:
                    st.warning("O limite é de 100 imóveis por relatório. Reduza a seleção e tente novamente.")
                else:
                    try:
                        from relatorios.gerador_relatorio_abir import gerar_relatorio
                        with st.spinner("Gerando o relatório Word..."):
                            arquivo_docx = gerar_relatorio(
                                dados_selecionados, consultar_geografia=incluir_geografia,
                                limite_geografia=10 if incluir_geografia else None
                            )
                        if not arquivo_docx:
                            raise RuntimeError("O gerador não retornou um arquivo Word.")
                        st.success("Relatório gerado com sucesso!")
                        try:
                            from auditoria.auditoria import registrar_evento
                            registrar_evento(
                                st.session_state.get("usuario_atual", ""),
                                st.session_state.get("perfil_atual", ""),
                                "relatorio_word_gerado",
                                {"quantidade_imoveis": quantidade_selecionada},
                            )
                        except Exception as exc:
                            st.warning(f"Relatório pronto, mas a auditoria não foi gravada: {exc}")
                        st.download_button(
                            "📥 Baixar relatório Word", data=arquivo_docx,
                            file_name="relatorio_inteligencia_abir.docx",
                            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            key="download_relatorio_abir_v2", use_container_width=True
                        )
                    except Exception as exc:
                        st.error(f"Não foi possível gerar o relatório: {type(exc).__name__}: {exc}")
                        st.exception(exc)
    


        # ------------------------------------------------------
        # RELATÓRIO HTML — fluxo independente e leve
        # ------------------------------------------------------
        st.divider()
        with st.expander("🌐 Relatório HTML — modelo analítico ABIR TI", expanded=False):
            st.caption(
                "Geração a partir dos imóveis selecionados. Consulta indicadores econômicos municipais no IBGE e "
                "violência letal municipal no Ipea/Atlas; acrescenta registros SINESP quando a base local estiver disponível. "
                "Não executa geocodificação nem pesquisa de serviços no entorno. Inclui links para anúncio e mapa."
            )
            st.info(
                "O link compartilhado permite até 3 aberturas. O relatório é armazenado criptografado; "
                "o conteúdo só é liberado após validação do limite de acesso. "
                "Não inclua dados pessoais ou informações que não devam ser divulgadas."
            )
            if st.button(
                "Gerar relatório HTML",
                key="gerar_relatorio_html_abir_v1",
                type="primary",
                use_container_width=True
            ):
                if quantidade_selecionada == 0:
                    st.warning("Selecione pelo menos um imóvel nas caixas de seleção.")
                elif quantidade_selecionada > 100:
                    st.warning("O limite é de 100 imóveis por relatório.")
                else:
                    try:
                        from relatorios.gerador_relatorio_html import gerar_relatorio_html
                        with st.spinner("Montando o relatório HTML..."):
                            arquivo_html = gerar_relatorio_html(dados_selecionados)
                        if not arquivo_html or "<!doctype html>" not in arquivo_html[:100].lower():
                            raise RuntimeError("O gerador não retornou um HTML válido.")
                        st.session_state["abir_html_gerado"] = arquivo_html
                        st.session_state.pop("abir_html_link_publico", None)
                        try:
                            from auditoria.auditoria import registrar_evento
                            registrar_evento(
                                st.session_state.get("usuario_atual", ""),
                                st.session_state.get("perfil_atual", ""),
                                "relatorio_html_gerado",
                                {"quantidade_imoveis": quantidade_selecionada},
                            )
                        except Exception as exc:
                            st.warning(f"Relatório pronto, mas a auditoria não foi gravada: {exc}")
                        st.success("Relatório HTML gerado.")
                    except Exception as exc:
                        st.error(f"Não foi possível gerar o relatório HTML: {type(exc).__name__}: {exc}")
                        st.exception(exc)

            arquivo_html_atual = st.session_state.get("abir_html_gerado")
            if arquivo_html_atual:
                st.download_button(
                    "📥 Baixar relatório HTML",
                    data=arquivo_html_atual.encode("utf-8"),
                    file_name="relatorio_inteligencia_abir.html",
                    mime="text/html",
                    key="download_relatorio_html_abir_v2",
                    use_container_width=True
                )
                if st.button(
                    "🔗 Criar link público para compartilhar",
                    key="publicar_relatorio_html_abir_v1",
                    use_container_width=True
                ):
                    try:
                        from relatorios.publicador_html_github import publicar_relatorio_html
                        with st.spinner("Publicando relatório e criando link compartilhável..."):
                            link_publico = publicar_relatorio_html(
                                arquivo_html_atual,
                                token=st.secrets.get("github_token", ""),
                                owner=st.secrets.get("github_owner", "AvnerAbir"),
                                repo=st.secrets.get("github_repo", "abir-ti-leiloes-imobiliarios"),
                                branch=st.secrets.get("github_branch", "main"),
                                encryption_key=st.secrets.get("share_encryption_key", ""),
                                app_url=st.secrets.get(
                                    "app_url",
                                    "https://abir-ti-leiloes-imobiliarios-dt2e5dm7ftryzzsv8w32uh.streamlit.app/"
                                ),
                            )
                        st.session_state["abir_html_link_publico"] = link_publico
                        try:
                            from auditoria.auditoria import registrar_evento
                            registrar_evento(
                                st.session_state.get("usuario_atual", ""),
                                st.session_state.get("perfil_atual", ""),
                                "relatorio_compartilhado",
                                {"quantidade_imoveis": quantidade_selecionada},
                            )
                        except Exception as exc:
                            st.warning(f"Link criado, mas a auditoria não foi gravada: {exc}")
                        st.success("Link criado com limite de 3 aberturas. Compartilhe somente o endereço gerado.")
                    except Exception as exc:
                        st.error(f"Não foi possível publicar o relatório: {type(exc).__name__}: {exc}")
                link_publico_atual = st.session_state.get("abir_html_link_publico")
                if link_publico_atual:
                    st.text_input(
                        "Link público do relatório — copie e envie ao destinatário",
                        value=link_publico_atual,
                        key="campo_link_publico_relatorio_abir",
                    )
                    st.markdown(f"[Abrir relatório publicado]({link_publico_atual})")

    # ------------------------------------------------------
    # FICHA COMPLETA
    # ------------------------------------------------------

    st.divider()

    st.markdown(
        '<h3 class="section-title">Ficha completa do imóvel</h3>',
        unsafe_allow_html=True
    )

    opcoes_imoveis = []

    for indice, linha in resultado.iterrows():

        codigo = mostrar_valor(
            linha["Codigo_Imovel"]
        )

        municipio_item = mostrar_valor(
            linha["Municipio"]
        )

        estado_item = mostrar_valor(
            linha["Estado"]
        )

        tipo_item = mostrar_valor(
            linha["Tipo_Imovel"]
        )

        opcoes_imoveis.append(
            f"{indice + 1} - {codigo} | "
            f"{tipo_item} | {municipio_item}/{estado_item}"
        )

    selecionado = st.selectbox(
        "Selecione um imóvel para visualizar todos os detalhes",
        opcoes_imoveis
    )

    posicao = opcoes_imoveis.index(selecionado)

    registro = resultado.iloc[posicao]
    if st.button("Verificar status do leilão", key=f"btn_status_ficha_{_id_imovel_abir(registro)}", use_container_width=True):
        from coleta.status_leilao import classificar as _classificar_status
        _status_ficha = _classificar_status(dict(registro), pd.Timestamp.now(tz="America/Sao_Paulo").date())
        st.info(f"**Status do leilão:** {_status_ficha.get('Status_Leilao', '')} - {_status_ficha.get('Motivo', '')}")

    with st.container(border=True):

        st.subheader(
            mostrar_valor(registro["Tipo_Imovel"])
        )

        c1, c2 = st.columns(2)

        with c1:

            st.write(
                f"**Portal:** {mostrar_valor(registro['Site_Origem'])}"
            )

            st.write(
                f"**Modalidade:** {mostrar_valor(registro['Modalidade'])}"
            )

            st.write(
                f"**Código do imóvel:** {mostrar_valor(registro['Codigo_Imovel'])}"
            )

            st.write(
                f"**Código do leilão:** {mostrar_valor(registro['Codigo_Leilao'])}"
            )

            st.write(
                f"**Número do lote:** {mostrar_valor(registro['Numero_Lote'])}"
            )

            st.write(
                f"**Estado:** {mostrar_valor(registro['Estado'])}"
            )

            st.write(
                f"**Município:** {mostrar_valor(registro['Municipio'])}"
            )

            st.write(
                f"**Bairro:** {mostrar_valor(registro['Bairro'])}"
            )

            st.write(
                f"**Endereço:** {mostrar_valor(registro['Endereco'])}"
            )

        with c2:

            st.write(
                f"**Avaliação:** {mostrar_valor(registro['Valor_Avaliacao'])}"
            )

            st.write(
                f"**Primeira praça:** {mostrar_valor(registro['Valor_Primeira_Praca'])}"
            )

            st.write(
                f"**Data da primeira praça:** {mostrar_valor(registro['Data_Primeira_Praca'])}"
            )

            st.write(
                f"**Segunda praça:** {mostrar_valor(registro['Valor_Segunda_Praca'])}"
            )

            st.write(
                f"**Data da segunda praça:** {mostrar_valor(registro['Data_Segunda_Praca'])}"
            )

            st.write(
                f"**Lance inicial:** {mostrar_valor(registro['Lance_Inicial'])}"
            )

            st.write(
                f"**Incremento:** {mostrar_valor(registro['Incremento'])}"
            )

            st.write(
                f"**Área do terreno:** {mostrar_valor(registro['Area_Terreno'])}"
            )

            st.write(
                f"**Área construída:** {mostrar_valor(registro['Area_Construida'])}"
            )

        with st.expander("Informações adicionais"):

            st.write(
                f"**Matrícula:** {mostrar_valor(registro['Matricula'])}"
            )

            st.write(
                f"**Processo:** {mostrar_valor(registro['Processo'])}"
            )

            st.write(
                f"**Ocupação:** {mostrar_valor(registro['Ocupacao'])}"
            )

            st.write(
                f"**Situação da extração:** {mostrar_valor(registro['Situacao_Extracao'])}"
            )

            st.write(
                f"**Classificação:** {mostrar_valor(registro['Classificacao'])}"
            )

            st.write(
                f"**Link da relação do leilão:** "
                f"{mostrar_valor(registro['Link_Relacao_Leilao'])}"
            )

        link = link_individual_do_registro(registro)

        if link.startswith(("http://", "https://")):

            renderizar_link_anuncio(link, "🔗 Abrir anúncio original do imóvel", link_alternativo_do_registro(registro))


# ==========================================================
# RODAPE
# ==========================================================

st.divider()

st.markdown("""
<div style="
    text-align:center;
    color:#718096;
    padding:25px;
    font-size:13px;
">
    <strong>ABIR TI</strong><br>
    Inteligência em Leilões Imobiliários<br><br>
    Desenvolvido por: <a href="https://avnerabir.github.io/" target="_blank">ABIR Soluções de TI</a>
</div>
""", unsafe_allow_html=True)

