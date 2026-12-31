#!/usr/bin/env python3
"""Mais leiloeiros ABIR: dry-run padrão, robots fail-closed (Fetcher).
Uso: python3 -m coletores.pesquisar_mais [--fonte kron_leiloes] [--saida mais.json]
PNCP/DJEN são APIs públicas: montar URL de consulta filtrada antes de rodar
em produção (ver MAIS-LEILOEIROS.md); aqui a URL registrada é a referência."""
import argparse,json,sys
try:
    from .nucleo import Fetcher,FontePausada,RobotsBloqueia,dedup
    from .parsers_mais import FONTES_MAIS
except ImportError:
    from nucleo import Fetcher,FontePausada,RobotsBloqueia,dedup
    from parsers_mais import FONTES_MAIS

def pesquisar_mais(fontes=None,fetcher=None):
    fetcher=fetcher or Fetcher(); regs=[]; relatorio={}
    for nome in (fontes or list(FONTES_MAIS)):
        url,parser=FONTES_MAIS[nome]
        try:
            resp=fetcher.buscar(url); novos=parser(resp.corpo,resp.url)
            regs.extend(novos); relatorio[nome]={'ok':True,'registros':len(novos),'url':url}
        except (RobotsBloqueia,FontePausada) as e:
            relatorio[nome]={'ok':False,'registros':0,'url':url,'motivo':str(e)}
    return dedup(regs),relatorio

def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('--fonte',action='append',choices=list(FONTES_MAIS)); p.add_argument('--saida')
    a=p.parse_args(argv); regs,rel=pesquisar_mais(a.fonte)
    print(json.dumps({'relatorio':rel,'total_apos_dedup':len(regs)},ensure_ascii=False,indent=2))
    if a.saida:
        with open(a.saida,'w',encoding='utf-8') as f: json.dump(regs,f,ensure_ascii=False,indent=2)
    return 0
if __name__=='__main__': sys.exit(main())
