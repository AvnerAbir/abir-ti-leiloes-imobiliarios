"""Auditoria persistente e criptografada da plataforma ABIR TI.

Registra eventos operacionais sem armazenar senhas ou dados de autenticação.
O armazenamento usa GitHub Contents API e Fernet, com controle otimista de versão.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone, timedelta
from urllib.parse import quote

import pandas as pd
import requests
import streamlit as st
from cryptography.fernet import Fernet, InvalidToken

API = "https://api.github.com"
ARQUIVO = "controle_acessos/auditoria.enc"
MAX_TENTATIVAS = 8


def _config():
    token = str(st.secrets.get("github_token", "")).strip()
    chave = str(st.secrets.get("share_encryption_key", "")).strip()
    owner = str(st.secrets.get("github_owner", "AvnerAbir")).strip()
    repo = str(st.secrets.get("github_repo", "abir-ti-leiloes-imobiliarios")).strip()
    branch = str(st.secrets.get("github_branch", "main")).strip()
    if not token or not chave:
        raise RuntimeError("Auditoria indisponível: configure github_token e share_encryption_key nos Secrets.")
    try:
        cipher = Fernet(chave.encode("ascii"))
    except Exception as exc:
        raise RuntimeError("Chave de criptografia da auditoria inválida.") from exc
    return token, cipher, owner, repo, branch


def _url(owner, repo):
    path = "/".join(quote(p, safe="") for p in ARQUIVO.split("/"))
    return f"{API}/repos/{owner}/{repo}/contents/{path}"


def _headers(token):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _ler(token, cipher, owner, repo, branch):
    resp = requests.get(_url(owner, repo), headers=_headers(token),
                        params={"ref": branch}, timeout=(10, 30))
    if resp.status_code == 404:
        return {"versao": 1, "eventos": []}, None
    if resp.status_code != 200:
        raise RuntimeError(f"Falha ao ler auditoria (HTTP {resp.status_code}).")
    item = resp.json()
    try:
        raw = base64.b64decode(item.get("content", ""))
        data = json.loads(cipher.decrypt(raw).decode("utf-8"))
    except (InvalidToken, ValueError, KeyError) as exc:
        raise RuntimeError("Arquivo de auditoria inválido ou chave incompatível.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("eventos"), list):
        raise RuntimeError("Estrutura do arquivo de auditoria inválida.")
    return data, item.get("sha")


def registrar_eventos(usuario: str, perfil: str, eventos: list[dict]):
    """Grava vários eventos em uma única operação remota."""
    usuario = str(usuario or "").strip()
    if not usuario or not eventos:
        return False
    permitido = {"login", "consulta_confirmada", "imovel_exibido",
                 "relatorio_word_gerado", "relatorio_html_gerado",
                 "relatorio_compartilhado"}
    novos = []
    for evento in eventos:
        tipo = str(evento.get("evento", ""))
        if tipo not in permitido:
            raise ValueError("Tipo de evento de auditoria não permitido.")
        safe = {}
        for key, value in (evento.get("detalhes") or {}).items():
            if str(key).casefold() in {"senha", "password", "token", "authorization", "cookie"}:
                continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                safe[str(key)[:60]] = str(value)[:300] if isinstance(value, str) else value
        novos.append({
            "id": __import__("uuid").uuid4().hex,
            "data_hora_utc": datetime.now(timezone.utc).isoformat(),
            "usuario": usuario[:100],
            "perfil": str(perfil or "")[:100],
            "evento": tipo,
            "detalhes": safe,
        })
    token, cipher, owner, repo, branch = _config()
    for _ in range(MAX_TENTATIVAS):
        data, sha = _ler(token, cipher, owner, repo, branch)
        data["eventos"].extend(novos)
        encrypted = cipher.encrypt(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        body = {
            "message": f"Auditoria ABIR TI: {len(novos)} evento(s)",
            "content": base64.b64encode(encrypted).decode("ascii"),
            "branch": branch,
        }
        if sha:
            body["sha"] = sha
        resp = requests.put(_url(owner, repo), headers=_headers(token),
                            json=body, timeout=(10, 45))
        if resp.status_code in (200, 201):
            return True
        if resp.status_code not in (409, 422):
            raise RuntimeError(f"Falha ao gravar auditoria (HTTP {resp.status_code}).")
    raise RuntimeError("Auditoria com muitas gravações simultâneas. Tente novamente.")


def registrar_evento(usuario: str, perfil: str, evento: str, detalhes: dict | None = None):
    return registrar_eventos(usuario, perfil, [{"evento": evento, "detalhes": detalhes or {}}])

def carregar_eventos(dias: int = 30):
    token, cipher, owner, repo, branch = _config()
    data, _ = _ler(token, cipher, owner, repo, branch)
    limite = datetime.now(timezone.utc) - timedelta(days=max(1, min(int(dias), 365)))
    eventos = []
    for e in data["eventos"]:
        try:
            dt = datetime.fromisoformat(e["data_hora_utc"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= limite:
                item = dict(e)
                item["data_hora_utc"] = dt
                eventos.append(item)
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(eventos, key=lambda x: x["data_hora_utc"], reverse=True)


def mostrar_painel_auditoria():
    st.subheader("Auditoria de utilização")
    dias = st.selectbox("Período da auditoria", [7, 30, 90, 180, 365], index=1,
                        format_func=lambda x: f"Últimos {x} dias", key="abir_auditoria_dias")
    try:
        eventos = carregar_eventos(dias)
    except Exception as exc:
        st.error(f"Não foi possível carregar a auditoria: {exc}")
        return
    if not eventos:
        st.info("Ainda não há eventos registrados neste período. A auditoria passa a contar após sua implantação.")
        return
    df = pd.DataFrame([{
        "Data/hora (UTC)": e["data_hora_utc"].strftime("%d/%m/%Y %H:%M:%S"),
        "Usuário": e.get("usuario", ""),
        "Perfil": e.get("perfil", ""),
        "Evento": e.get("evento", ""),
        "Detalhes": json.dumps(e.get("detalhes", {}), ensure_ascii=False),
    } for e in eventos])
    c1, c2, c3 = st.columns(3)
    c1.metric("Eventos", len(eventos))
    c2.metric("Usuários", df["Usuário"].nunique())
    c3.metric("Relatórios gerados", int(df["Evento"].isin(
        ["relatorio_word_gerado", "relatorio_html_gerado", "relatorio_compartilhado"]
    ).sum()))
    st.dataframe(df, use_container_width=True, hide_index=True)
    resumo = (df.groupby(["Usuário", "Evento"]).size().unstack(fill_value=0).reset_index())
    st.markdown("**Resumo por usuário**")
    st.dataframe(resumo, use_container_width=True, hide_index=True)
    _botao_resumo_dia()


def resumo_dia_anterior(eventos):
    """Agrega usuário × evento do dia anterior (horário de Brasília, UTC-3).

    Retorna (data_iso, linhas) sem termo de pesquisa nem código de imóvel:
    só contagens de logins, consultas, imóveis exibidos e relatórios.
    """
    agora_brt = datetime.now(timezone.utc) - timedelta(hours=3)
    ontem = (agora_brt - timedelta(days=1)).date()
    categorias = {
        "login": "logins",
        "consulta_confirmada": "consultas",
        "imovel_exibido": "imoveis_exibidos",
        "relatorio_word_gerado": "relatorios",
        "relatorio_html_gerado": "relatorios",
        "relatorio_compartilhado": "relatorios",
    }
    por_usuario = {}
    for e in eventos:
        dt = e.get("data_hora_utc")
        if not isinstance(dt, datetime):
            continue
        if (dt - timedelta(hours=3)).date() != ontem:
            continue
        categoria = categorias.get(e.get("evento", ""))
        if not categoria:
            continue
        usuario = str(e.get("usuario", "") or "")
        linha = por_usuario.setdefault(usuario, {
            "usuario": usuario,
            "perfil": str(e.get("perfil", "") or ""),
            "logins": 0,
            "consultas": 0,
            "imoveis_exibidos": 0,
            "relatorios": 0,
        })
        linha[categoria] += 1
    linhas = [por_usuario[u] for u in sorted(por_usuario)]
    return ontem.isoformat(), linhas


def _botao_resumo_dia():
    """Botão 'Baixar resumo do dia' no painel admin (Opção A, aprovada em 16/12/2026)."""
    st.markdown("**Resumo do dia anterior (para o relatório das 8h)**")
    try:
        eventos = carregar_eventos(7)
    except Exception as exc:
        st.error(f"Não foi possível carregar a auditoria: {exc}")
        return
    data_iso, linhas = resumo_dia_anterior(eventos)
    if not linhas:
        st.info(f"Sem eventos de auditoria em {data_iso} (horário de Brasília).")
        return
    df = pd.DataFrame(linhas, columns=[
        "usuario", "perfil", "logins", "consultas", "imoveis_exibidos", "relatorios",
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)
    conteudo = json.dumps(
        {"data": data_iso, "fuso": "America/Sao_Paulo", "usuarios": linhas},
        ensure_ascii=False, indent=2,
    )
    st.download_button(
        "Baixar resumo do dia",
        data=conteudo.encode("utf-8"),
        file_name=f"auditoria-resumo-{data_iso}.json",
        mime="application/json",
        key="abir_auditoria_baixar_resumo_dia",
    )
