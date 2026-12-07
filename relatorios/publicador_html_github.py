"""Publicação protegida de relatórios HTML ABIR TI.

Os relatórios são criptografados antes de serem armazenados no GitHub.
O acesso é servido pelo Streamlit e contado de forma persistente no GitHub.
"""
from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

import requests
import streamlit as st
from cryptography.fernet import Fernet, InvalidToken

API = "https://api.github.com"
LIMITE_ACESSOS = 3
ID_RE = re.compile(r"^[a-f0-9]{48}$")


def _headers(token: str) -> dict:
    if not token or not str(token).strip():
        raise RuntimeError("Falta configurar github_token nos Secrets do Streamlit.")
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _url(owner: str, repo: str, path: str) -> str:
    safe_path = "/".join(quote(part, safe="") for part in path.split("/"))
    return f"{API}/repos/{owner}/{repo}/contents/{safe_path}"


def _get(token: str, owner: str, repo: str, path: str, branch: str):
    response = requests.get(
        _url(owner, repo, path), headers=_headers(token),
        params={"ref": branch}, timeout=(10, 30)
    )
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise RuntimeError(f"Falha ao consultar armazenamento do relatório (HTTP {response.status_code}).")
    item = response.json()
    conteudo = (item.get("content") or "").strip()
    if conteudo:
        raw = base64.b64decode(conteudo)
    else:
        # A API Contents omite o campo content em arquivos maiores que 1 MB.
        # Como o repositório é público, baixa somente o ciphertext pelo raw URL.
        download_url = item.get("download_url")
        if not download_url:
            raise RuntimeError("O armazenamento não retornou o conteúdo do relatório.")
        download = requests.get(download_url, headers=_headers(token), timeout=(10, 60))
        if download.status_code != 200:
            raise RuntimeError(f"Falha ao baixar o arquivo criptografado (HTTP {download.status_code}).")
        raw = download.content
    return raw, item["sha"]


def _put(token: str, owner: str, repo: str, path: str, content: bytes,
         branch: str, message: str, sha: str | None = None):
    body = {
        "message": message,
        "content": base64.b64encode(content).decode("ascii"),
        "branch": branch,
    }
    if sha:
        body["sha"] = sha
    response = requests.put(
        _url(owner, repo, path), headers=_headers(token),
        json=body, timeout=(10, 45)
    )
    if response.status_code not in (200, 201):
        raise RuntimeError(f"Falha ao atualizar controle do link (HTTP {response.status_code}).")
    return response.json()


def _fernet(key: str) -> Fernet:
    if not key:
        raise RuntimeError("Falta configurar share_encryption_key nos Secrets do Streamlit.")
    try:
        return Fernet(key.encode("ascii"))
    except Exception as exc:
        raise RuntimeError("share_encryption_key inválida. Use uma chave Fernet válida.") from exc


def publicar_relatorio_html(
    html: str, *, token: str, owner: str = "AvnerAbir",
    repo: str = "abir-ti-leiloes-imobiliarios", branch: str = "main",
    encryption_key: str = "", app_url: str = "",
) -> str:
    """Armazena HTML cifrado e retorna link com limite de três aberturas."""
    if not isinstance(html, str) or "<!doctype html>" not in html[:200].lower():
        raise ValueError("O conteúdo recebido não é um relatório HTML válido.")
    _headers(token)
    cipher = _fernet(encryption_key)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner or "") or not re.fullmatch(r"[A-Za-z0-9_.-]+", repo or ""):
        raise ValueError("Configuração do repositório inválida.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", branch or ""):
        raise ValueError("Branch inválida.")
    if not (app_url or "").strip().startswith("https://"):
        raise RuntimeError("Configure app_url com o endereço HTTPS da aplicação Streamlit.")

    report_id = uuid.uuid4().hex + uuid.uuid4().hex[:16]
    root = f"relatorios_compartilhados/{report_id}"
    encrypted_path = root + ".enc"
    metadata_path = root + ".json"
    encrypted = cipher.encrypt(html.encode("utf-8"))
    metadata = {
        "id": report_id, "limite": LIMITE_ACESSOS, "acessos": 0,
        "revogado": False, "arquivo": encrypted_path,
        "criado_em": datetime.now(timezone.utc).isoformat(),
    }
    _put(token, owner, repo, encrypted_path, encrypted, branch,
         f"Armazena relatório cifrado {report_id[:12]}")
    _put(token, owner, repo, metadata_path,
         json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"),
         branch, f"Cria controle de acesso {report_id[:12]}")
    return f"{app_url.rstrip('/')}/?compartilhar={report_id}"


def _ler_metadata(token: str, owner: str, repo: str, path: str, branch: str):
    item = _get(token, owner, repo, path, branch)
    if not item:
        return None, None
    raw, sha = item
    try:
        return json.loads(raw.decode("utf-8")), sha
    except Exception as exc:
        raise RuntimeError("Metadados do compartilhamento inválidos.") from exc


def abrir_relatorio_compartilhado(
    report_id: str, *, token: str, encryption_key: str,
    owner: str = "AvnerAbir", repo: str = "abir-ti-leiloes-imobiliarios",
    branch: str = "main",
) -> dict:
    """Valida o conteúdo e registra no máximo uma abertura por sessão."""
    if not ID_RE.fullmatch(report_id or ""):
        return {"ok": False, "mensagem": "Link inválido."}
    _headers(token)
    cipher = _fernet(encryption_key)
    meta_path = f"relatorios_compartilhados/{report_id}.json"
    session_key = f"abir_share_consumido_{report_id}"

    # Primeiro valida e descriptografa o relatório. Assim, falhas de arquivo,
    # chave ou conteúdo não consomem uma das três aberturas.
    metadata, _ = _ler_metadata(token, owner, repo, meta_path, branch)
    if not metadata or metadata.get("revogado"):
        return {"ok": False, "mensagem": "Este link foi revogado ou não existe."}
    file_path = metadata.get("arquivo", "")
    if file_path != f"relatorios_compartilhados/{report_id}.enc":
        return {"ok": False, "mensagem": "Referência do relatório inválida."}
    item = _get(token, owner, repo, file_path, branch)
    if not item:
        return {"ok": False, "mensagem": "O relatório não está disponível."}
    encrypted, _ = item
    try:
        html = cipher.decrypt(encrypted).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        return {"ok": False, "mensagem": "Não foi possível validar o conteúdo deste relatório."}
    if "<!doctype html>" not in html[:200].lower():
        return {"ok": False, "mensagem": "O conteúdo do relatório é inválido."}

    # A mesma sessão pode atualizar a página sem consumir outra abertura.
    if st.session_state.get(session_key, False):
        return {"ok": True, "html": html}

    # Atualização condicional pelo SHA evita ultrapassar o limite em acessos
    # simultâneos: em conflito, relê o contador e tenta novamente.
    for tentativa in range(4):
        metadata, sha = _ler_metadata(token, owner, repo, meta_path, branch)
        if not metadata or metadata.get("revogado"):
            return {"ok": False, "mensagem": "Este link foi revogado ou não existe."}
        if metadata.get("arquivo") != file_path:
            return {"ok": False, "mensagem": "Referência do relatório inválida."}
        try:
            limite = int(metadata.get("limite", LIMITE_ACESSOS))
            acessos = int(metadata.get("acessos", 0))
        except (TypeError, ValueError):
            return {"ok": False, "mensagem": "Controle de acesso inválido."}
        if limite != LIMITE_ACESSOS or acessos < 0:
            return {"ok": False, "mensagem": "Controle de acesso inválido."}
        if acessos >= limite:
            return {"ok": False, "mensagem": "Este link atingiu o limite de 3 aberturas."}
        metadata["acessos"] = acessos + 1
        try:
            _put(
                token, owner, repo, meta_path,
                json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"),
                branch, f"Registra acesso {report_id[:12]}", sha=sha
            )
            st.session_state[session_key] = True
            return {"ok": True, "html": html}
        except RuntimeError:
            if tentativa == 3:
                return {"ok": False, "mensagem": "Não foi possível confirmar o acesso. Tente novamente."}

    return {"ok": False, "mensagem": "Não foi possível confirmar o acesso. Tente novamente."}
