"""Armazenamento criptografado de sobrescritas de senha da ABIR TI."""
from __future__ import annotations

import base64
import hashlib
import json
from urllib.parse import quote

import requests
import streamlit as st
from cryptography.fernet import Fernet, InvalidToken

API = "https://api.github.com"
ARQUIVO = "controle_acessos/senhas.enc"


def _config():
    token = str(st.secrets.get("github_token", "")).strip()
    segredo = str(st.secrets.get("share_encryption_key", "")).strip()
    owner = str(st.secrets.get("github_owner", "AvnerAbir")).strip()
    repo = str(st.secrets.get("github_repo", "abir-ti-leiloes-imobiliarios")).strip()
    branch = str(st.secrets.get("github_branch", "main")).strip()
    if not token or not segredo:
        raise RuntimeError("A configuração segura de armazenamento não está disponível.")
    # Deriva uma chave exclusiva para este uso, sem reutilizar diretamente a chave original.
    chave = base64.urlsafe_b64encode(
        hashlib.sha256(("abir-ti-password-store-v1:" + segredo).encode("utf-8")).digest()
    )
    return token, Fernet(chave), owner, repo, branch


def _url(owner, repo):
    caminho = "/".join(quote(p, safe="") for p in ARQUIVO.split("/"))
    return f"{API}/repos/{owner}/{repo}/contents/{caminho}"


def _headers(token):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _ler(token, cipher, owner, repo, branch):
    resposta = requests.get(_url(owner, repo), headers=_headers(token),
                            params={"ref": branch}, timeout=(10, 25))
    if resposta.status_code == 404:
        return {"versao": 1, "senhas": {}}, None
    if resposta.status_code != 200:
        raise RuntimeError("Não foi possível acessar o armazenamento seguro de senhas.")
    item = resposta.json()
    try:
        bruto = base64.b64decode(item.get("content", ""))
        dados = json.loads(cipher.decrypt(bruto).decode("utf-8"))
    except (InvalidToken, ValueError, KeyError) as exc:
        raise RuntimeError("O armazenamento criptografado de senhas não pôde ser validado.") from exc
    if not isinstance(dados, dict) or not isinstance(dados.get("senhas"), dict):
        raise RuntimeError("Estrutura do armazenamento de senhas inválida.")
    return dados, item.get("sha")


def obter_sobrescrita(usuario):
    token, cipher, owner, repo, branch = _config()
    dados, _ = _ler(token, cipher, owner, repo, branch)
    return dados.get("senhas", {}).get(str(usuario).casefold())


def salvar_sobrescrita(usuario, salt, senha_hash):
    token, cipher, owner, repo, branch = _config()
    chave_usuario = str(usuario).casefold()
    for _ in range(5):
        dados, sha = _ler(token, cipher, owner, repo, branch)
        dados.setdefault("senhas", {})[chave_usuario] = {
            "salt": salt,
            "senha_hash": senha_hash,
        }
        cifrado = cipher.encrypt(
            json.dumps(dados, ensure_ascii=False, sort_keys=True).encode("utf-8")
        )
        corpo = {
            "message": "Atualiza credencial protegida da conta ABIR TI",
            "content": base64.b64encode(cifrado).decode("ascii"),
            "branch": branch,
        }
        if sha:
            corpo["sha"] = sha
        resposta = requests.put(_url(owner, repo), headers=_headers(token),
                                json=corpo, timeout=(10, 35))
        if resposta.status_code in (200, 201):
            return True
        if resposta.status_code not in (409, 422):
            raise RuntimeError("Não foi possível salvar a nova senha com segurança.")
    raise RuntimeError("Houve conflito ao salvar a senha. Tente novamente.")
