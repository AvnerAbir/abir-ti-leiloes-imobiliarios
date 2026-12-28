"""Redefinição de senha por e-mail — ABIR TI Leilões Imobiliários.

Sem dependências novas (só stdlib). Nenhum e-mail/senha fica no código:
tudo vem dos Secrets do Streamlit Cloud.

Secrets esperados:
- redefinicao_secret: chave longa e aleatória para assinar o token.
- usuarios_emails_json: '{"usuarios": {"<usuario>": "<email>"}}'
  (alternativa: campo "email" dentro de cada item de usuarios_json).
- smtp_host, smtp_port, smtp_usuario, smtp_senha_app, remetente_email.
- app_base_url: URL pública do app, sem barra final.
"""
import base64
import hashlib
import hmac
import json
import smtplib
import time
from email.message import EmailMessage

VALIDADE_SEGUNDOS = 30 * 60


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode().rstrip("=")


def _unb64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def impressao_credencial(salt: str, senha_hash: str) -> str:
    """Impressão da credencial vigente: muda quando a senha muda,
    o que torna o link de uso único na prática."""
    return hashlib.sha256(f"{salt}:{senha_hash}".encode()).hexdigest()[:32]


def gerar_token(usuario: str, salt: str, senha_hash: str, segredo: str,
                agora: float | None = None) -> str:
    payload = {
        "u": usuario,
        "exp": int((agora if agora is not None else time.time()) + VALIDADE_SEGUNDOS),
        "imp": impressao_credencial(salt, senha_hash),
    }
    corpo = _b64(json.dumps(payload, separators=(",", ":")).encode())
    assinatura = hmac.new(segredo.encode(), corpo.encode(), hashlib.sha256).hexdigest()
    return f"{corpo}.{assinatura}"


def validar_token(token: str, segredo: str, agora: float | None = None):
    """Retorna o payload se assinatura e validade conferem; senão None.
    Quem chama ainda deve conferir payload['imp'] contra a credencial atual."""
    try:
        corpo, assinatura = token.split(".", 1)
        esperada = hmac.new(segredo.encode(), corpo.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(assinatura, esperada):
            return None
        payload = json.loads(_unb64(corpo))
        if int(payload["exp"]) < (agora if agora is not None else time.time()):
            return None
        return payload
    except Exception:
        return None


def mapa_emails(secrets) -> dict:
    """usuario.casefold() -> email, só dos Secrets."""
    mapa = {}
    try:
        bruto = secrets.get("usuarios_emails_json")
        if bruto:
            for usuario, email in json.loads(bruto).get("usuarios", {}).items():
                if usuario and email:
                    mapa[str(usuario).casefold()] = str(email).strip()
    except Exception:
        pass
    try:
        bruto = secrets.get("usuarios_json")
        if bruto:
            for cadastro in json.loads(bruto).get("usuarios", []):
                usuario, email = cadastro.get("usuario"), cadastro.get("email")
                if usuario and email:
                    mapa.setdefault(str(usuario).casefold(), str(email).strip())
    except Exception:
        pass
    return mapa


def enviar_link(secrets, destinatario: str, link: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "ABIR TI Leilões — redefinir sua senha"
    msg["From"] = secrets.get("remetente_email") or secrets.get("smtp_usuario")
    msg["To"] = destinatario
    msg.set_content(
        "Olá,\n\n"
        "Recebemos um pedido para redefinir a senha da sua conta na "
        "ABIR TI Leilões Imobiliários.\n\n"
        f"Crie uma nova senha neste link (vale por 30 minutos, uso único):\n{link}\n\n"
        "Se não foi você, ignore este e-mail: sua senha continua a mesma.\n"
    )
    host = secrets.get("smtp_host", "smtp.gmail.com")
    porta = int(secrets.get("smtp_port", 587))
    with smtplib.SMTP(host, porta, timeout=20) as smtp:
        smtp.starttls()
        smtp.login(secrets.get("smtp_usuario"), secrets.get("smtp_senha_app"))
        smtp.send_message(msg)
