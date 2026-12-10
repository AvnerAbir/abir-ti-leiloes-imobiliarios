# ABIR TI — Diagnóstico e plano de expansão de fontes bancárias
**Data da auditoria:** 10/12/2026  
**Escopo:** imóveis retomados, venda de ativos próprios, leilões extrajudiciais e resultados históricos públicos.  
**Regra de integridade:** catálogo identificado não equivale a registro importado; anúncio expirado não comprova venda; resultado só é classificado como arrematado quando há evidência documental.

## 1. Situação verificada no repositório

Arquivo `coleta/base_consolidada_com_caixa.csv`: 27.171 registros, com a seguinte distribuição por origem:
- CAIXA: 25.222
- Portal Zuk: 871
- Lance no Leilão: 684
- Portal Seu Imóvel BB: 231
- Vitrine Bradesco: 101
- Banco PAN / D1LANCE: 35
- Mega Leilões: 27

Arquivo `historico/base_leiloes_encerrados.csv`: 836 registros:
- 725 derivados de datas de praça vencidas, classificados como resultado não verificado;
- 69 arrematados;
- 9 desertos;
- 12 encerrados sem arrematação confirmada;
- 10 praças encerradas com resultado não confirmado;
- 11 outros registros históricos de fontes documentais.
  
Distribuição anual da base histórica gravada: 2021: 41; 2022: 47; 2023: 5; 2024: 10; 2025: 8; 2026: 725. A concentração em 2026 decorre dos registros derivados da base ativa e não significa que haja 725 vendas em 2026.

A execução GitHub Actions #45 (10/12/2026) terminou com sucesso. O log confirma que a base ativa processada pelo workflow tinha 27.171 linhas; foram atualizados 78 registros do BB no ciclo, 66 marcados como arrematados e 12 sem arrematação confirmada. A consolidação gravou 836 linhas no histórico.

## 2. Canais bancários e institucionais prioritários

| Instituição/canal | Fonte pública | Situação / próxima ação |
|---|---|---|
| CAIXA | https://venda-imoveis.caixa.gov.br/ e https://www.caixa.gov.br/voce/habitacao/imoveis-venda/Paginas/default.aspx | 25.222 registros já aparecem na base ampliada. A área oficial de resultados permite filtrar UF, modalidade e ano e baixar o resultado completo da licitação. Prioridade máxima: extrair resultados oficiais 2021–2025 por UF/modalidade e relacionar cada linha ao imóvel. |
| Banco do Brasil | https://www.seuimovelbb.com.br/ | 231 registros na base ampliada; 78 linhas da relação RIC 624/2023 extraídas no último ciclo (66 arrematadas, 12 sem arrematação confirmada). O portal pode bloquear automação; preservar coleta por documentos oficiais e parceiros, sem contornar bloqueios. |
| Bradesco | https://www.vitrinebradesco.com.br/auctions?type=realstate | 101 registros na base ampliada. Catálogo permite filtros por UF, cidade, bairro, ocupação, faixa de valor, área, alienação fiduciária e dívidas. Próxima ação: verificar histórico e arquivos públicos por leiloeiro/comitente. |
| Santander | https://www.santanderimoveis.com.br/ | Não identificado no consolidado atual. Mapear portal, parceiros e arquivos históricos públicos; não misturar contagem de estoque externo com registros individualizados. |
| Itaú | https://www.itau.com.br/imoveis-itau?leilao=true | Portal oficial oferece leilão, venda direta e imóveis com pontos. Sem contagem individual atribuída ao banco no consolidado atual. Mapear páginas de imóveis e leiloeiros parceiros. |
| Banrisul | https://www.banrisul.com.br/bob/site/data/licitacoes/bmxz00bt_AndamentoVendasImoveis_pag1.html | 11 registros históricos no consolidado. Foram localizados editais oficiais de 2021, 2025 e 2026; o portal publica edital e documentos/atas. Próxima ação: percorrer páginas de andamento e baixar editais e atas, incluindo venda direta. |
| Sicoob | https://www.sicoob.com.br/web/sicoob/leilao | Nova fonte oficial identificada. O Sicoob mantém vitrine de imóveis e calendário de leilões, com parceiros como Leilão Sicoob, GP Leilões e Zuk. Próxima ação: coletar calendário/editais e separar imóveis de cada cooperativa para evitar duplicidade. |
| Banco do Nordeste | https://bnb.gov.br/acesso-a-informacao/licitacoes-e-contratos/bens-a-venda | Página oficial de bens à venda, com relação de bens em PDF e atualização indicada em 30/11/2026. Próxima ação: baixar relação, extrair imóveis e procurar documentos/atas históricas. |
| BRB | https://feiraobrb.com.br/ | Canal identificado; histórico 2021–2025 ainda não comprovado. Validar publicações oficiais, leiloeiros contratados e atas. |
| Banco PAN | https://www.d1lance.com.br/banco-pan | 35 registros na base ampliada. Auditar individualização, resultados e histórico com o parceiro. |
| EMGEA | https://www.emgeaimoveis.com.br/ | Empresa pública com catálogo próprio; validar termos, estrutura e histórico antes da coleta em lote. |
| União / SPU | https://imoveis.economia.gov.br/ | Fonte pública institucional já representada por 5 registros históricos; ampliar editais e resultados por ano. |

## 3. Inteligência de mercado — referência externa, não carga de imóveis

O Mapa Resale 2T2026 informa 27.004 imóveis anunciados nos portais analisados (data-base 30/06/2026): CAIXA 24.572, Santander 1.365, BB 633 e Bradesco 434. O estudo estima R$ 10,1 bilhões como componente imobiliária de ativos mantidos para venda, com premissas próprias. Esses números são indicadores de mercado, não devem ser somados à base ABIR nem tratados como registros individualizados.

Fonte: https://mapa.resale.com.br/  
Contexto: https://www.registrodeimoveis.org.br/bancos-mantem-cerca-de-r-10-bi-em-imoveis-retomados

## 4. Ordem operacional recomendada

1. CAIXA: priorizar arquivos oficiais de resultados 2021–2025 por UF/modalidade; vincular número do item, edital, ata, valor mínimo, valor vendido e data.
2. BB: manter a extração RIC 624/2023 e buscar documentos oficiais/relatórios e parceiros para completar 2024–2026.
3. Banrisul e Sicoob: usar editais e atas públicas, com extração individualizada por imóvel/lote.
4. Bradesco, PAN e Santander: ampliar o catálogo por parceiros e pesquisar arquivos de leiloeiros; registrar a instituição credora separadamente do leiloeiro.
5. Itaú, BRB, Banco do Nordeste e EMGEA: validar a disponibilidade de dados e iniciar por PDFs, editais, planilhas e APIs públicas autorizadas.
6. Cooperativas (Sicredi, Cresol, Unicred e Ailos): pesquisar cooperativa por cooperativa; não presumir um portal central único.

## 5. Campos mínimos e controles

Campos mínimos para importar: instituição/comitente, identificador do imóvel/lote, UF, município, endereço ou bairro quando disponível, modalidade, data da praça, valor mínimo/lance inicial, URL do anúncio, URL do edital/resultado e situação de extração.

Preservar os estados: `Disponível`, `Praças encerradas — resultado não confirmado`, `Arrematado`, `Deserto`, `Cancelado/Suspenso` e `Resultado não verificado`. Não inferir venda por anúncio removido.

Deduplicar por instituição + matrícula/código bancário + lote + leilão + data, preservando matrículas distintas mesmo quando compartilham um código de catálogo.

## 6. Limitações desta etapa

Este documento registra auditoria e fontes verificadas. Ele não declara que os históricos de Santander, Itaú, BRB ou Banco do Nordeste já foram extraídos. Não houve importação de imóveis a partir de estatísticas agregadas. Bloqueios HTTP, CAPTCHA ou autenticação devem pausar a fonte e direcionar o trabalho para documentos públicos, parceiros ou solicitação formal de dados.
