from __future__ import annotations
import importlib.util
from datetime import date, datetime
from pathlib import Path
_spec = importlib.util.spec_from_file_location('_status_base', Path(__file__).resolve().parent.parent / 'status_leilao.py')
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)
def parse_data(s):
    if s is None or s == '':
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    txt = str(s).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d'):
        try:
            return datetime.strptime(txt[:10], fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(txt.replace('Z', '+00:00')).date()
    except ValueError:
        return None
def classificar(data_1a=None, data_2a=None, status_fonte='', presente=True, hoje=None):
    reg = {'data_1a_praca': data_1a or '', 'data_2a_praca': data_2a or '', 'status_fonte': status_fonte or '', 'presente_na_fonte': presente}
    r = _base.classificar(reg, hoje or date.today())
    if isinstance(r, dict):
        return r.get('status', ''), r.get('motivo', '')
    return r
def aviso_para(status):
    return {'encerrado': 'Leilao encerrado; conferir resultado na fonte.', 'suspenso': 'Leilao suspenso; conferir na fonte.', 'cancelado': 'Leilao cancelado; conferir na fonte.'}.get(str(status).lower(), '')
