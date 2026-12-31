#!/usr/bin/env python3
"""Núcleo respeitoso dos coletores ABIR TI Leilões (só biblioteca padrão).

Gates inegociáveis:
- robots.txt conferido antes da 1ª requisição ao domínio; robots
  inacessível ou Disallow = não coleta (fail-closed).
- 1 requisição/segundo por domínio (ou Crawl-delay maior), concorrência 1.
- User-Agent identificado da ABIR com contato.
- 403/429/captcha = pausa a fonte neste processo; nunca contorna
  (sem rotação de IP, sem solver, sem login emprestado).
- Cache condicional simples (ETag/Last-Modified) p/ revalidação barata.
- Só fatos + link do lote exato; CPF nunca entra no registro.
"""
from __future__ import annotations

import re
import time
import unicodedata
import urllib.error
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlparse

try:  # import como pacote ou como script solto no repo
    from . import status_leilao
except ImportError:  # pragma: no cover
    import status_leilao

UA = "ABIR-TI-Leiloes-Coletor/1.0 (contato: avnerabir@protonmail.com)"
INTERVALO_MIN_S = 1.0
MAX_BYTES = 2_000_000
MARCADORES_CAPTCHA = ("g-recaptcha", "h-captcha", "cf-challenge",
                      "are you a robot", "verifique que você é humano")

SCHEMA = [
    "fonte", "lote_id", "url_lote", "url_edital", "leiloeiro", "comitente",
    "titulo", "endereco", "cidade", "uf", "avaliacao", "lance_minimo",
    "data_1a", "data_2a", "status", "coletado_em",
    # extras úteis, opcionais p/ quem consome
    "lance_minimo_1a", "lance_minimo_2a", "matricula", "status_fonte",
    "motivo_status", "aviso_status",
]

_RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")


class RobotsBloqueia(Exception):
    """robots.txt proíbe ou está inacessível: não coletar esta URL."""


class FontePausada(Exception):
    """403/429/captcha: fonte pausada; não repetir nesta rodada."""


def sem_cpf(texto):
    return _RE_CPF.sub("[removido]", texto or "")


def normalizar_texto(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def parse_valor_brl(s):
    """'R$ 1.234.567,89' -> 1234567.89 ; '810920.78' -> 810920.78 ; '' -> None."""
    if s is None or s == "":
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = re.sub(r"[^\d.,]", "", str(s))
    if not t:
        return None
    if "," in t:  # formato brasileiro: ponto = milhar, vírgula = decimal
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def parse_data_br(s):
    """Devolve ISO 'AAAA-MM-DD' ou 'AAAA-MM-DDTHH:MM' (hora da fonte,
    America/Sao_Paulo presumido só na exibição; aqui não converte fuso)."""
    if not s:
        return ""
    d = status_leilao.parse_data(s)
    if d is None:
        return ""
    m = re.search(r"(\d{1,2}):(\d{2})", str(s))
    if m and int(m.group(1)) < 24:
        return f"{d.isoformat()}T{int(m.group(1)):02d}:{m.group(2)}"
    return d.isoformat()


def novo_registro(fonte, lote_id, url_lote, coletado_em=None, **kw):
    """Registro no schema ABIR; campo faltante fica ''/None, nunca inventado."""
    r = {c: "" for c in SCHEMA}
    r.update({"avaliacao": None, "lance_minimo": None,
              "lance_minimo_1a": None, "lance_minimo_2a": None})
    r.update({k: v for k, v in kw.items() if k in SCHEMA})
    r["fonte"] = fonte
    r["lote_id"] = str(lote_id or "").strip()
    r["url_lote"] = (url_lote or "").strip()
    r["uf"] = (r.get("uf") or "").strip().upper()[:2]
    for c in ("titulo", "endereco", "comitente", "leiloeiro", "cidade"):
        r[c] = sem_cpf(re.sub(r"\s+", " ", str(r.get(c) or "")).strip())
    for c in ("avaliacao", "lance_minimo", "lance_minimo_1a", "lance_minimo_2a"):
        r[c] = parse_valor_brl(r.get(c))
    if r["lance_minimo"] is None:
        r["lance_minimo"] = r["lance_minimo_2a"] or r["lance_minimo_1a"]
    r["data_1a"] = parse_data_br(r.get("data_1a"))
    r["data_2a"] = parse_data_br(r.get("data_2a"))
    r["matricula"] = re.sub(r"\D", "", str(r.get("matricula") or ""))
    r["coletado_em"] = coletado_em or datetime.now(timezone.utc).isoformat()
    return r


def dedup(registros):
    """Chave 1: fonte+lote_id. Chave 2: matrícula+UF (mesmo bem em duas
    fontes = um registro; campos vazios do 1º são completados pelo 2º)."""
    vistos_lote, vistos_mat, out = set(), set(), []
    for r in registros:
        k1 = (normalizar_texto(r.get("fonte")), str(r.get("lote_id") or ""))
        mat = re.sub(r"\D", "", str(r.get("matricula") or ""))
        k2 = (mat, (r.get("uf") or "").upper()) if mat else None
        if (k1[1] and k1 in vistos_lote) or (k2 and k2 in vistos_mat):
            alvo = next((o for o in out
                         if (normalizar_texto(o.get("fonte")), str(o.get("lote_id"))) == k1
                         or (k2 and re.sub(r"\D", "", str(o.get("matricula") or "")) == mat
                             and (o.get("uf") or "").upper() == k2[1])), None)
            if alvo is not None:
                for c in SCHEMA:
                    if alvo.get(c) in ("", None) and r.get(c) not in ("", None):
                        alvo[c] = r[c]
            continue
        if k1[1]:
            vistos_lote.add(k1)
        if k2:
            vistos_mat.add(k2)
        out.append(r)
    return out


def aplicar_status(registros, hoje=None, presentes_por_fonte=None):
    """presentes_por_fonte: {fonte: {(fonte, lote_id), ...}} da coleta nova,
    ou None. Só julga ausência nas fontes efetivamente reimportadas."""
    for r in registros:
        presente = None
        if presentes_por_fonte and r.get("fonte") in presentes_por_fonte:
            presente = (r.get("fonte"), str(r.get("lote_id"))) in \
                presentes_por_fonte[r["fonte"]]
        status, motivo = status_leilao.classificar(
            r.get("data_1a"), r.get("data_2a"), r.get("status_fonte", ""),
            presente, hoje)
        r["status"] = status
        r["motivo_status"] = motivo
        r["aviso_status"] = status_leilao.aviso_para(status)
    return registros


@dataclass
class Resposta:
    url: str
    status: int
    corpo: str
    do_cache: bool = False


@dataclass
class Fetcher:
    """Fetch respeitoso. opener/robots/clock/sleep injetáveis p/ teste."""
    opener: object = None          # callable(Request) -> resp .status/.headers/.read()
    robots_checker: object = None  # callable(url) -> (permitido, crawl_delay|None)
    clock: object = time.monotonic
    sleep: object = time.sleep
    intervalo_min: float = INTERVALO_MIN_S
    _ultima: dict = field(default_factory=dict)
    _pausados: set = field(default_factory=set)
    _cache: dict = field(default_factory=dict)      # url -> (etag, lastmod, corpo)
    _robots: dict = field(default_factory=dict)     # dominio -> (ok_por_url fn, delay)

    def _robots_ok(self, url):
        if self.robots_checker is not None:
            return self.robots_checker(url)
        p = urlparse(url)
        dominio = f"{p.scheme}://{p.netloc}"
        if dominio not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            rp.set_url(f"{dominio}/robots.txt")
            try:
                req = urllib.request.Request(f"{dominio}/robots.txt", headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    rp.parse(resp.read().decode("utf-8", "ignore").splitlines())
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    rp.parse([]); self._robots[dominio] = rp
                else:
                    self._robots[dominio] = None
            except Exception:
                self._robots[dominio] = None
            else:
                self._robots[dominio] = rp
        rp = self._robots[dominio]
        if rp is None:
            return False, None
        try:
            delay = rp.crawl_delay(UA)
        except Exception:
            delay = None
        return rp.can_fetch(UA, url), delay

    def buscar(self, url):
        dominio = urlparse(url).netloc
        if dominio in self._pausados:
            raise FontePausada(f"{dominio} pausado nesta rodada (403/429/captcha)")
        permitido, crawl_delay = self._robots_ok(url)
        if not permitido:
            raise RobotsBloqueia(f"robots.txt não permite {url}")
        intervalo = max(self.intervalo_min, crawl_delay or 0)
        espera = intervalo - (self.clock() - self._ultima.get(dominio, -1e9))
        if espera > 0:
            self.sleep(espera)
        headers = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"}
        etag, lastmod, corpo_cache = self._cache.get(url, ("", "", ""))
        if etag:
            headers["If-None-Match"] = etag
        if lastmod:
            headers["If-Modified-Since"] = lastmod
        req = urllib.request.Request(url, headers=headers)
        abrir = self.opener or (lambda r: urllib.request.urlopen(r, timeout=30))
        self._ultima[dominio] = self.clock()
        try:
            resp = abrir(req)
            status = getattr(resp, "status", 200) or 200
            hdrs = getattr(resp, "headers", {}) or {}
            bruto = resp.read(MAX_BYTES) if status != 304 else b""
        except urllib.error.HTTPError as e:
            status, hdrs, bruto = e.code, e.headers or {}, b""
        if status in (403, 429):
            self._pausados.add(dominio)
            raise FontePausada(f"{dominio} HTTP {status}: fonte pausada, sem contornar")
        if status == 304 and corpo_cache:
            return Resposta(url, 304, corpo_cache, do_cache=True)
        if status >= 400:
            raise FontePausada(f"{dominio} HTTP {status}")
        corpo = bruto.decode("utf-8", "ignore") if isinstance(bruto, bytes) else str(bruto)
        if any(m in corpo.lower() for m in MARCADORES_CAPTCHA):
            self._pausados.add(dominio)
            raise FontePausada(f"{dominio} apresentou captcha: fonte pausada")
        self._cache[url] = (hdrs.get("ETag", ""), hdrs.get("Last-Modified", ""), corpo)
        return Resposta(url, status, corpo)
