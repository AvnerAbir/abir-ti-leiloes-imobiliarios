#!/usr/bin/env python3
"""Pesquisa novos leiloeiros ABIR: dry-run padrão, robots fail-closed.
Uso: python3 -m coletores.pesquisar_novos [--fonte alfa_leiloes] [--saida novos.json]
Sem --saida nada é gravado/publicado. Erro/robots/403 de uma fonte não derruba as outras nem muda status antigo."""
import argparse,json,sys
from .nucleo import Fetcher,FontePausada,RobotsBloqueia,dedup
from .parsers import FONTES_NOVAS

def pesquisar(fontes=None,fetcher=None):
    fetcher=fetcher or Fetcher(); regs=[]; relatorio={}
    for nome in (fontes or list(FONTES_NOVAS)):
        url,parser=FONTES_NOVAS[nome]
        try:
            resp=fetcher.buscar(url); novos=parser(resp.corpo,resp.url)
            regs.extend(novos); relatorio[nome]={'ok':True,'registros':len(novos),'url':url}
        except (RobotsBloqueia,FontePausada) as e:
            relatorio[nome]={'ok':False,'registros':0,'url':url,'motivo':str(e)}
    regs=dedup(regs)
    return regs,relatorio

def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('--fonte',action='append',choices=list(FONTES_NOVAS)); p.add_argument('--saida')
    a=p.parse_args(argv); regs,rel=pesquisar(a.fonte)
    print(json.dumps({'relatorio':rel,'total_apos_dedup':len(regs)},ensure_ascii=False,indent=2))
    if a.saida:
        with open(a.saida,'w',encoding='utf-8') as f: json.dump(regs,f,ensure_ascii=False,indent=2)
    return 0
if __name__=='__main__': sys.exit(main())
