"""Publica relatórios HTML individuais no repositório público do ABIR TI.

O token deve ser armazenado em Streamlit Community Cloud > App settings > Secrets.
Nunca colocar o token neste arquivo nem no repositório.
"""
from __future__ import annotations

import base64
import re
import uuid

import requests


def publicar_relatorio_html(
    html: str,
    *,
    token: str,
    owner: str = "AvnerAbir",
    repo: str = "abir-ti-leiloes-imobiliarios",
    branch: str = "main",
) -> str:
    """Grava um HTML com nome aleatório e retorna um endereço público de visualização."""
    if not token or not str(token).strip():
        raise RuntimeError(
            "Falta configurar o segredo github_token no Streamlit Cloud. "
            "Crie um token do GitHub com acesso somente ao conteúdo deste repositório "
            "e permissão Contents: Read and write."
        )
    if not isinstance(html, str) or "<!doctype html>" not in html[:200].lower():
        raise ValueError("O conteúdo recebido não é um relatório HTML válido.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner or ""):
        raise ValueError("Proprietário do repositório inválido.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", repo or ""):
        raise ValueError("Nome do repositório inválido.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", branch or ""):
        raise ValueError("Branch inválida.")

    report_id = uuid.uuid4().hex
    path = f"relatorios_publicos/relatorio_{report_id}.html"
    api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
    encoded = base64.b64encode(html.encode("utf-8")).decode("ascii")
    response = requests.put(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={
            "message": f"Publica relatório HTML compartilhável {report_id[:12]}",
            "content": encoded,
            "branch": branch,
        },
        timeout=(10, 60),
    )
    if response.status_code not in (200, 201):
        if response.status_code in (401, 403):
            raise RuntimeError(
                "O GitHub recusou a publicação. Confira se o token está válido "
                "e possui permissão Contents: Read and write neste repositório."
            )
        raise RuntimeError(
            f"GitHub não aceitou a publicação (HTTP {response.status_code}). "
            "Verifique a conexão e as permissões do repositório."
        )

    # O serviço raw.githack.com apresenta o arquivo HTML diretamente no navegador.
    return f"https://raw.githack.com/{owner}/{repo}/{branch}/{path}"
