"""Status de leilão ABIR — vencido/retirado SEM apagar e SEM afirmar arrematação.

Módulo puro (stdlib). Destino sugerido no repo: coleta/status_leilao.py
Campos gravados no registro (CSV/base):
  Status_Leilao | Data_Ultima_Praca | Data_Deteccao | Motivo | Ultima_Confirmacao_Fonte
Status: disponivel | vencido_aguardando_confirmacao | retirado_da_fonte | encerrado_confirmado
Motivo: '' | praca_vencida | sumiu_da_fonte | link_404 | captura_antiga_sem_data | confirmado_na_fonte
Regras:
- última praça < hoje (data, America/Sao_Paulo no chamador) -> vencido_aguardando_confirmacao.
  Praça HOJE continua disponível (pode estar acontecendo).
- Data_Lance_Inicial NÃO vence sozinha (significado não confirmado p/ Zuk/BB): só sinaliza.
- sem data de praça: continua disponivel + selo; rebaixa por idade só se dias_sem_data for passado
  (decisão pendente; padrão None = nunca rebaixa em bloco).
- encerrado_confirmado só com confirmação explícita na fonte; nunca inferido.
- reapareceu / nova praça futura -> volta a disponivel (histórico fica com o chamador).
"""
from __future__ import annotations
import re
from datetime import date, datetime

CAMPOS = ["Status_Leilao", "Data_Ultima_Praca", "Data_Deteccao", "Motivo", "Ultima_Confirmacao_Fonte"]
AVISO_RETIRADO = ("Este imóvel foi retirado da base de dados. Pode ser por ter sido arrematado, "
                  "ou por leilão cancelado ou suspenso — requer confirmação na fonte.")
SELO_SEM_DATA = "Sem data de leilão — confirmar na fonte"
_MESES = {m: i for i, m in enumerate(
    ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"], 1)}

def parse_data(valor) -> date | None:
    """Aceita os formatos reais da base: 09/11/26 às 10h50 · 11/Dez/2026, a partir das 10h00
    · 23/11/2026 às 10h00 · 02/12/2026 às 14:30 · 2026-12-17 · 30/11/2026."""
    s = str(valor or "").strip()
    if not s or s.lower() in {"nan", "none", "-"}:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try: return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError: return None
    m = re.search(r"(\d{1,2})/([A-Za-zçÇ]{3,})/(\d{4})", s)
    if m and m[2][:3].lower() in _MESES:
        try: return date(int(m[3]), _MESES[m[2][:3].lower()], int(m[1]))
        except ValueError: return None
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    if m:
        ano = int(m[3]); ano = 2000 + ano if ano < 100 else ano
        try: return date(ano, int(m[2]), int(m[1]))
        except ValueError: return None
    return None

def ultima_praca(reg: dict) -> date | None:
    datas = [d for d in (parse_data(reg.get("Data_Primeira_Praca")),
                         parse_data(reg.get("Data_Segunda_Praca"))) if d]
    return max(datas) if datas else None

def classificar(reg: dict, hoje: date | None = None, dias_sem_data: int | None = None) -> dict:
    """Devolve dict com os 5 campos + selos de exibição. Não altera `reg`."""
    hoje = hoje or date.today(); up = ultima_praca(reg)
    anterior = str(reg.get("Status_Leilao") or "").strip()
    out = {"Status_Leilao": "disponivel", "Data_Ultima_Praca": up.isoformat() if up else "",
           "Data_Deteccao": "", "Motivo": "",
           "Ultima_Confirmacao_Fonte": str(reg.get("Ultima_Confirmacao_Fonte") or ""),
           "Selo_Sem_Data": up is None,
           "Lance_Passado_Sem_Praca": bool(up is None and (d := parse_data(reg.get("Data_Lance_Inicial"))) and d < hoje)}
    if anterior == "encerrado_confirmado":  # só sai com nova praça futura confirmada
        if not (up and up >= hoje):
            out.update(Status_Leilao=anterior, Motivo=str(reg.get("Motivo") or "confirmado_na_fonte"),
                       Data_Deteccao=str(reg.get("Data_Deteccao") or ""))
            return out
    if anterior == "retirado_da_fonte":
        out.update(Status_Leilao=anterior, Motivo=str(reg.get("Motivo") or "retirado_requer_confirmacao"),
                   Data_Deteccao=str(reg.get("Data_Deteccao") or ""))
        return out
    if up and up < hoje:
        out.update(Status_Leilao="vencido_aguardando_confirmacao", Motivo="praca_vencida",
                   Data_Deteccao=str(reg.get("Data_Deteccao") or "") if anterior == "vencido_aguardando_confirmacao"
                                 else hoje.isoformat())
    elif up is None and dias_sem_data is not None:
        cap = parse_data(reg.get("Data_Captura"))
        if cap and (hoje - cap).days > dias_sem_data:
            out.update(Status_Leilao="vencido_aguardando_confirmacao", Motivo="captura_antiga_sem_data",
                       Data_Deteccao=hoje.isoformat())
    elif anterior == "retirado_da_fonte" and not (up and up >= hoje):
        # sumiu/link morto: só volta quando reaparecer na fonte (chamador limpa o status
        # na nova coleta) ou ganhar praça futura. Sem isso, Caixa sem data "ressuscitaria".
        out.update(Status_Leilao=anterior, Motivo=str(reg.get("Motivo") or "sumiu_da_fonte"),
                   Data_Deteccao=str(reg.get("Data_Deteccao") or ""))
    # vencido com nova praça futura / retirado com praça futura: volta a disponivel
    return out

def marcar_retirado(reg: dict, hoje: date, motivo: str) -> dict:
    """sumiu_da_fonte | link_404 (404 confirmado 2x em dias diferentes, no chamador)."""
    assert motivo in {"sumiu_da_fonte", "link_404"}
    r = dict(reg); r.update(Status_Leilao="retirado_da_fonte", Motivo=motivo,
                            Data_Deteccao=hoje.isoformat(),
                            Data_Ultima_Praca=(ultima_praca(reg).isoformat() if ultima_praca(reg) else ""))
    return r

def confirmar_encerrado(reg: dict, hoje: date) -> dict:
    """ÚNICA via para encerrado_confirmado: confirmação humana/na fonte. Nunca automática."""
    r = dict(reg); r.update(Status_Leilao="encerrado_confirmado", Motivo="confirmado_na_fonte",
                            Data_Deteccao=hoje.isoformat(), Ultima_Confirmacao_Fonte=hoje.isoformat())
    return r

def aplicar(registros, hoje: date, dias_sem_data: int | None = None) -> list[dict]:
    novos = []
    for reg in registros:
        r = dict(reg); r.update({k: v for k, v in classificar(reg, hoje, dias_sem_data).items()
                                 if k in CAMPOS})
        novos.append(r)
    return novos

def contadores(registros, hoje: date, dias_sem_data: int | None = None) -> dict:
    c = {"total": 0, "disponiveis": 0, "disponiveis_sem_data": 0,
         "vencidos_aguardando_confirmacao": 0, "retirados_da_fonte": 0,
         "encerrados_confirmados": 0, "lance_passado_sem_praca": 0}
    for reg in registros:
        s = classificar(reg, hoje, dias_sem_data); c["total"] += 1
        c[{"disponivel": "disponiveis",
           "vencido_aguardando_confirmacao": "vencidos_aguardando_confirmacao",
           "retirado_da_fonte": "retirados_da_fonte",
           "encerrado_confirmado": "encerrados_confirmados"}[s["Status_Leilao"]]] += 1
        if s["Status_Leilao"] == "disponivel" and s["Selo_Sem_Data"]:
            c["disponiveis_sem_data"] += 1
        if s["Lance_Passado_Sem_Praca"]:
            c["lance_passado_sem_praca"] += 1
    return c

def filtrar(registros, hoje: date, incluir_retirados: bool = False,
            dias_sem_data: int | None = None) -> list[dict]:
    """Padrão da vitrine/relatório: só disponiveis."""
    return [r for r in registros if incluir_retirados
            or classificar(r, hoje, dias_sem_data)["Status_Leilao"] == "disponivel"]
