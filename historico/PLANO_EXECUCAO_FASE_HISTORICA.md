# ABIR TI — Plano de execução da base histórica de leilões (2021–2026)

**Status em 09/12/2026:** planejamento operacional registrado. A coleta histórica individualizada ainda NÃO foi concluída. A base atual de encerrados não deve ser apresentada como histórico nacional completo.

## Auditoria objetiva — 10/12/2026

- `historico/base_leiloes_encerrados.csv`: 701 registros publicados.
- Distribuição: 2026 = 701; 2021–2025 = zero registros.
- Origens: Portal Zuk 443; Lance no Leilão 246; Mega Leilões 10; Portal Seu Imóvel BB 2.
- Resultado: os 701 registros estão classificados como **“Encerrado — resultado não verificado”**. Portanto, nenhum deles comprova arrematação.
- `coleta/base_consolidada_com_caixa.csv`: 27.171 registros ativos; a base ativa não substitui o histórico individualizado de resultados.
- A coleta Hasta está em execução no GitHub Actions (run `48538861383`); na última conferência, o CSV complementar ainda não havia sido publicado. Não contabilizar dados novos até aparecerem no repositório.
- Workflow: timeout de 350 minutos, agenda a cada 6 horas e `cancel-in-progress: false` para preservar a execução ativa e permitir retomadas sequenciais.

**Conclusão da auditoria:** a fase histórica permanece aberta. A cobertura de 2021–2025 ainda não foi entregue e a base atual não pode ser divulgada como histórico nacional completo.

## Objetivo desta fase

Construir e integrar ao ABIR TI uma base nacional de imóveis de leilões encerrados entre **01/01/2021 e 09/12/2026**, cobrindo leilões judiciais e extrajudiciais, imóveis residenciais, comerciais, terrenos, rurais e demais tipos.

A coleta deve abranger todos os anos do intervalo. Não considerar ausência de registros na base atual como prova de que não houve leilões.

## Diagnóstico confirmado

- A rotina atual `historico/consolidar_historico.py` deriva registros vencidos da base de anúncios atuais.
- Essa rotina não constitui, por si só, coleta histórica de resultados de 2021–2025.
- A base `historico/base_leiloes_encerrados.csv` precisa ser tratada como parcial até que haja coleta retrospectiva por fonte.
- A interface `historico/consulta_leiloes_encerrados.py` já oferece a área de consulta, mas a prioridade agora é alimentar a base real, não apenas alterar a apresentação.
- Registros derivados de datas vencidas devem continuar identificados como **“encerrado — resultado não verificado”**, nunca como arrematados.

## Fontes a pesquisar e integrar

Ordem inicial de execução (expandir a lista sem interromper a coleta):

1. BuscAI Leilões — consulta de encerrados e links dos anúncios/resultados.
2. Portais já usados pelo ABIR TI: Zuk Judicial e Extrajudicial, Lance no Leilão, Mega Leilões e Frazão.
3. Portais bancários e institucionais: Caixa, Seu Imóvel BB, Santander, Itaú, Bradesco, Banco Inter, BRB e Safra.
4. Outros portais já mapeados no projeto: Start Leilão, Hasta, LeilãoAqui, Pestana e demais fontes de leilões encerrados.
5. Imóveis da União e bases estatísticas abertas, como fontes complementares de validação e contexto. Estatísticas agregadas não substituem registros individualizados.

Para cada fonte, registrar: URL, método de acesso (API, CSV, página pública ou consulta manual), intervalo de datas disponível, data da coleta, paginação/limites, campos obtidos e limitações. Respeitar os termos e limites técnicos dos portais; não contornar bloqueios de acesso.

## Classificação obrigatória

Cada evento deve receber uma destas situações, com evidência:

- **Arrematado** — há resultado ou confirmação de arrematação.
- **Encerrado sem arrematação confirmada** — evento terminou, sem evidência de venda.
- **Cancelado** — cancelamento documentado.
- **Suspenso** — suspensão documentada.
- **Resultado não verificado** — data passou, mas não há evidência suficiente para afirmar o resultado.

Não inferir arrematação, cancelamento ou suspensão apenas porque a data do leilão passou.

## Campos mínimos por registro

Preservar o esquema existente e preencher, quando disponíveis:

- identificador do imóvel/evento/lote;
- portal, leiloeiro e modalidade (judicial/extrajudicial);
- tipo de imóvel;
- UF, município, bairro e endereço;
- data do encerramento/evento e ano de referência;
- avaliação, lance inicial/valores de praça e valor de arrematação;
- resultado/classificação;
- URL do anúncio e URL da página de resultado;
- fonte de verificação, data da verificação e observações.

Dados incompletos podem ser mantidos se houver ao menos identificação suficiente, município/UF ou localização equivalente e link de origem. Não descartar bons registros apenas por campos secundários ausentes.

## Consolidação e qualidade

1. Coletar por fonte e por ano, mantendo arquivos brutos/artefatos de origem quando possível.
2. Normalizar datas, UF, município, modalidade, tipo e valores.
3. Deduplicar por identificadores do portal; na ausência deles, usar combinação conservadora de URL, lote, endereço/localização e data. Não fundir imóveis apenas por endereço semelhante.
4. Preservar URLs originais e registrar a fonte de cada dado.
5. Separar registros individualizados de estatísticas agregadas.
6. Gerar relatório de cobertura por fonte e ano: quantidade coletada, duplicidades, registros com link, registros com localização, resultados comprovados e falhas.
7. Não preencher lacunas com números estimados nem inventar datas/resultados.

## Entregáveis desta fase

- Base consolidada histórica em `historico/base_leiloes_encerrados.csv`, com todos os anos de 2021 a 2026 representados quando houver dados-fonte.
- Arquivos/artefatos por fonte para permitir auditoria e reprocessamento.
- Resumo de cobertura por ano e portal, inclusive anos/fontes sem acesso ou sem dados localizados.
- Consulta no Streamlit com agrupamento/filtro por ano, UF, município, portal, modalidade e resultado.
- Separação visual explícita entre resultados comprovados e “resultado não verificado”.
- Testes de datas, duplicidade, links, classificação e leitura da base pelo Streamlit.

## Critérios para encerrar a fase e avançar

A fase só será considerada concluída quando:

- houver tentativa documentada de coleta em cada fonte prioritária;
- os seis anos (2021, 2022, 2023, 2024, 2025 e 2026) tiverem cobertura apurada, sem tratar ano vazio como inexistência de leilões;
- os registros importados tiverem origem e link rastreáveis sempre que a fonte disponibilizar;
- duplicidades forem tratadas e resultados não comprovados permanecerem claramente identificados;
- o CSV consolidado for lido corretamente pela aplicação e os filtros anuais funcionarem;
- um resumo quantitativo real for apresentado, com limitações declaradas.

## Próxima sequência de trabalho

1. Auditar o CSV histórico atual e medir a cobertura real por ano e portal.
2. Implementar/adaptar coletores retrospectivos começando pelas fontes com consulta de encerrados/API/exportação pública.
3. Rodar coleta por ano e fonte; salvar resultados parciais a cada fonte para não perder progresso.
4. Consolidar, deduplicar e validar.
5. Integrar a base ao Streamlit e testar.
6. Só então avançar para a próxima etapa do produto.

**Regra de gestão:** priorizar volume útil e rastreabilidade, seguindo o princípio MVP do ABIR TI. Não bloquear a entrega por campos secundários ausentes; aperfeiçoar conforme retorno dos usuários. Nunca declarar coleta, teste, publicação ou cobertura concluídos sem evidência verificável.

## Atualização de execução — 10/12/2026 12:37 UTC

**Primeira fonte histórica individualizada efetivamente integrada: Banco do Brasil (RIC 624/2023).**

- Fonte pública: https://www.camara.leg.br/proposicoesWeb/prop_mostrarintegra?codteor=2283443
- O documento do BB informa 200 imóveis ofertados em 82 leilões oficiais e 185 vendas no período de 2019 até 29/03/2023.
- O coletor `historico/coletar_bb_ric624.py` foi criado e executado com sucesso no GitHub Actions.
- Na primeira execução, o PDF teve 198 linhas tabulares identificadas; 78 registros estavam no intervalo 2021–2023 e 75 foram mantidos no CSV complementar após deduplicação por identificador de origem.
- A primeira consolidação reteve 72 registros BB (60 arrematados e 12 encerrados sem arrematação confirmada). A auditoria identificou colisões na chave genérica, pois o BB lista várias matrículas sob o mesmo código bancário/leilão. A chave foi corrigida para preservar o identificador composto de origem (código + matrícula + leilão + data).
- A execução seguinte foi concluída com sucesso e confirmou **75 registros BB únicos**: 63 arrematados e 12 encerrados sem arrematação confirmada. Foram preservados os 75 identificadores compostos do CSV complementar.
- Base publicada após a correção: **800 registros**; 2021 = 38, 2022 = 35, 2023 = 2, 2024 = 0, 2025 = 0 e 2026 = 725. Os 725 registros de 2026 continuam sendo apenas “resultado não verificado” derivados de datas vencidas.
- O coletor BB não fornece URL individual de anúncio; mantém a URL do documento oficial como evidência e registra o identificador bancário, matrícula, leilão, data, lance mínimo, arremate e leiloeiro.
- A cobertura BB recuperada até aqui é parcial: este documento não cobre 2024–2025 e não representa os 7 mil imóveis agregados anunciados pelo BB desde 2021.

**Próximas ações:** (1) confirmar a nova contagem após a correção de chave; (2) implementar a extração retrospectiva CAIXA a partir do Resultado das Licitações (consulta pública por UF/modalidade/ano, com arquivos de resultado); (3) obter fontes individualizadas para 2024–2025 e demais portais; (4) auditar duplicidades e links antes de considerar a fase concluída.

## Limitações técnicas identificadas — 10/12/2026 12:40 UTC

- CAIXA: a navegação automatizada para a página institucional retornou HTTP 403 (Azion); o domínio de vendas retornou desafio Radware. A consulta oficial de resultados está documentada por UF/modalidade/ano, mas não foi possível obter seu formulário/API em acesso automatizado neste ambiente. Não contornar os bloqueios.
- Banco do Brasil: Seu Imóvel BB respondeu HTTP 403 (Cloudflare) na investigação automatizada; consulta ao Diário Oficial também foi bloqueada neste ambiente. O conjunto oficial RIC 624/2023 já integrado permanece uma fonte independente e válida para parte de 2021–2023.
- Leilão Aqui: a página pública de resultados apresenta amostra dos 30 dias anteriores e informa que filtros por período exigem conta. Não automatizar área autenticada; buscar feed/exportação pública ou autorização.
- As investigações Reverse API Engineer da CAIXA e BB terminaram com falha de execução do agente, não com prova de inexistência dos dados. Os artefatos registram bloqueios de acesso e pesquisa parcial; não devem ser tratados como coletores prontos.

**Decisão operacional:** não gastar novas execuções repetindo tentativas contra os mesmos bloqueios. Priorizar fontes públicas acessíveis, PDFs/atas de leiloeiros e documentos oficiais já indexados; registrar as lacunas quando não houver fonte individualizada disponível.
