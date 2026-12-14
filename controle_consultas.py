"""Controle persistente e criptografado do limite de consultas dos colaboradores."""
from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests
import streamlit as st
from cryptography.fernet import Fernet, InvalidToken

API = "https://api.github.com"
LIMITE_CONSULTAS = 10
PERIODO_CONSULTAS = timedelta(hours=24)
ARQUIVO_CONTROLE = "controle_acessos/consultas.enc"


def _config():
    token = str(st.secrets.get("github_token", "")).strip()
    chave = str(st.secrets.get("share_encryption_key", "")).strip()
    owner = str(st.secrets.get("github_owner", "AvnerAbir")).strip()
    repo = str(st.secrets.get("github_repo", "abir-ti-leiloes-imobiliarios")).strip()
    branch = str(st.secrets.get("github_branch", "main")).strip()
    if not token:
        raise RuntimeError("Falta configurar github_token nos Secrets do Streamlit.")
    if not chave:
        raise RuntimeError("Falta configurar share_encryption_key nos Secrets do Streamlit.")
    try:
        cipher = Fernet(chave.encode("ascii"))
    except Exception as exc:
        raise RuntimeError("share_encryption_key inválida.") from exc
    return token, cipher, owner, repo, branch


def _url(owner, repo):
    caminho = "/".join(quote(p, safe="") for p in ARQUIVO_CONTROLE.split("/"))
    return f"{API}/repos/{owner}/{repo}/contents/{caminho}"


def _headers(token):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _ler(token, cipher, owner, repo, branch):
    resposta = requests.get(
        _url(owner, repo), headers=_headers(token),
        params={"ref": branch}, timeout=(10, 30)
    )
    if resposta.status_code == 404:
        return {"versao": 1, "consultas": {}, "ciclos": {}}, None
    if resposta.status_code != 200:
        raise RuntimeError(f"Não foi possível consultar o controle de uso (HTTP {resposta.status_code}).")
    item = resposta.json()
    try:
        bruto = base64.b64decode(item.get("content", ""))
        dados = json.loads(cipher.decrypt(bruto).decode("utf-8"))
    except (InvalidToken, ValueError, KeyError) as exc:
        raise RuntimeError("O controle criptografado de consultas está inválido.") from exc
    if not isinstance(dados, dict) or not isinstance(dados.get("consultas"), dict):
        raise RuntimeError("Estrutura do controle de consultas inválida.")
    if not isinstance(dados.get("ciclos", {}), dict):
        raise RuntimeError("Estrutura dos ciclos de renovação inválida.")
    dados.setdefault("ciclos", {})
    return dados, item.get("sha")


def _gravar(token, cipher, owner, repo, branch, dados, sha):
    cifrado = cipher.encrypt(
        json.dumps(dados, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    corpo = {
        "message": "Atualiza limite de consultas de colaboradores",
        "content": base64.b64encode(cifrado).decode("ascii"),
        "branch": branch,
    }
    if sha:
        corpo["sha"] = sha
    resposta = requests.put(
        _url(owner, repo), headers=_headers(token),
        json=corpo, timeout=(10, 45)
    )
    if resposta.status_code in (200, 201):
        return True
    if resposta.status_code in (409, 422):
        return False
    raise RuntimeError(f"Não foi possível salvar o controle de consultas (HTTP {resposta.status_code}).")


def _agora_utc():
    return datetime.now(timezone.utc)


def _uso_e_normalizar_ciclo(dados: dict, chave_usuario: str, agora):
    """Migra contadores antigos e zera ciclos vencidos sem perder o isolamento por usuário."""
    consultas = dados["consultas"]
    ciclos = dados.setdefault("ciclos", {})
    try:
        atual = int(consultas.get(chave_usuario, 0))
    except (TypeError, ValueError):
        raise RuntimeError("Contador de consultas inválido.")

    inicio = ciclos.get(chave_usuario)
    alterado = False
    if inicio:
        try:
            inicio_dt = datetime.fromisoformat(inicio)
            if inicio_dt.tzinfo is None:
                inicio_dt = inicio_dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            raise RuntimeError("Data de renovação do ciclo inválida.")
        if agora >= inicio_dt + PERIODO_CONSULTAS:
            atual = 0
            consultas[chave_usuario] = 0
            ciclos.pop(chave_usuario, None)
            alterado = True
    elif atual > 0:
        # Migração segura: mantém o saldo já consumido e inicia o primeiro ciclo
        # de 24 horas a partir da implantação, sem conceder créditos extras.
        ciclos[chave_usuario] = agora.isoformat()
        alterado = True
    return atual, alterado


def obter_consultas(usuario: str) -> int:
    token, cipher, owner, repo, branch = _config()
    chave_usuario = usuario.casefold()
    for _ in range(6):
        dados, sha = _ler(token, cipher, owner, repo, branch)
        atual, alterado = _uso_e_normalizar_ciclo(dados, chave_usuario, _agora_utc())
        if not alterado or _gravar(token, cipher, owner, repo, branch, dados, sha):
            return atual
    raise RuntimeError("Não foi possível atualizar o ciclo de consultas por conflito simultâneo. Tente novamente.")


def registrar_consulta(usuario: str) -> tuple[bool, int]:
    """Consome uma consulta; cada colaborador recebe 10 créditos por ciclo de 24 horas."""
    token, cipher, owner, repo, branch = _config()
    chave_usuario = usuario.casefold()
    for _ in range(6):
        dados, sha = _ler(token, cipher, owner, repo, branch)
        agora = _agora_utc()
        atual, _ = _uso_e_normalizar_ciclo(dados, chave_usuario, agora)
        if atual >= LIMITE_CONSULTAS:
            return False, atual
        if not dados["ciclos"].get(chave_usuario):
            dados["ciclos"][chave_usuario] = agora.isoformat()
        dados["consultas"][chave_usuario] = atual + 1
        if _gravar(token, cipher, owner, repo, branch, dados, sha):
            return True, atual + 1
    raise RuntimeError("Não foi possível reservar a consulta por conflito simultâneo. Tente novamente.")

def exigir_consulta(usuario: str, parametros: dict, area: str = "imoveis") -> None:
    """Exige confirmação e consome uma consulta por envio, não por rerun do Streamlit."""
    if not usuario or not usuario.casefold().startswith("colaborador"):
        return
    fingerprint = hashlib.sha256(
        json.dumps(parametros, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    chave = f"abir_consulta_confirmada_{area}_{usuario.casefold()}"
    try:
        usado = obter_consultas(usuario)
    except Exception as exc:
        st.error(f"Consultas temporariamente indisponíveis. Por segurança, o acesso está bloqueado: {exc}")
        st.stop()

    if st.session_state.get(chave) == fingerprint:
        st.info(f"Consultas utilizadas: **{usado}/{LIMITE_CONSULTAS}**. Esta pesquisa já foi contabilizada.")
        if st.button("Nova consulta (consumirá 1 crédito)", key=f"nova_consulta_{area}_{usuario}"):
            st.session_state.pop(chave, None)
            st.rerun()
        return

    st.warning(f"Esta consulta consumirá 1 crédito. Você utilizou **{usado} de {LIMITE_CONSULTAS}**. A renovação é individual, a cada 24 horas.")
    if usado >= LIMITE_CONSULTAS:
        st.error("Limite de 10 consultas atingido. Os créditos serão renovados automaticamente após 24 horas do início do seu ciclo.")
        st.stop()
    if st.button("Confirmar consulta", type="primary", key=f"confirmar_consulta_{area}_{usuario}"):
        try:
            sucesso, total = registrar_consulta(usuario)
            if not sucesso:
                st.error("Limite de 10 consultas atingido.")
                st.stop()
            st.session_state[chave] = fingerprint
            st.success(f"Consulta autorizada. Uso: {total}/{LIMITE_CONSULTAS}.")
            st.rerun()
        except Exception as exc:
            st.error(f"Não foi possível registrar a consulta. O acesso permanece bloqueado: {exc}")
    st.stop()
