## Expansão Banrisul — 10/12/2026

- A consulta oficial **Vendas Imóveis — Andamento** apresenta 126 documentos em três páginas. A navegação pública cobre editais com códigos de 2021, 2022, 2023, 2024, 2025 e 2026.
- Cada item aponta para aviso individual; os avisos podem disponibilizar o PDF do edital. Foi validado manualmente o edital 0013028/2022: contém imóvel individualizado em Igrejinha/RS, endereço, matrícula, valores de primeira e segunda praça e datas. O edital documenta oferta, mas não informa por si só o resultado final.
- Criado `historico/coletar_banrisul_editais.py` para percorrer as três páginas públicas, baixar avisos e PDFs e gerar inventário separado `historico/banrisul_editais_imoveis.csv`. O inventário fica separado da base principal até que os imóveis e resultados sejam individualizados e validados; não classificar edital como arrematação.
- O workflow `Consolidar histórico de leilões encerrados` foi atualizado para executar o coletor sem bloquear a consolidação principal. Execução iniciada em 10/12/2026 (run ID 48647390535); aguardar conclusão e auditar o CSV gerado.
- Fonte oficial: `https://www.banrisul.com.br/bob/site/data/licitacoes/bmxz00bt_AndamentoVendasImoveis_pag1.html` (126 documentos; páginas 1–3).

## Auditoria pós-consolidação — 10/12/2026 às 19:18 UTC

A execução mais recente do workflow **Consolidar histórico de leilões encerrados** (run #45) terminou com sucesso e gravou a atualização no branch `main`.

- Arquivo principal: `historico/base_leiloes_encerrados.csv` — **836 registros, 24 colunas, 0 IDs duplicados**.
- Distribuição por data efetivamente preenchida: 2021 = 41; 2022 = 47; 2023 = 5; 2024 = 2; 2025 = 8; 2026 = 725; sem data = 8.
- Os 8 registros sem data exata são de certames de 2024 identificados por código/documento; manter o ano do certame separado da data da sessão.
- Situações na base: 69 arrematados; 12 encerrados sem arrematação confirmada; 10 praças encerradas com resultado não confirmado; 9 encerrados sem arrematação/desertos; 11 resultados não verificados em registros complementares; 725 registros derivados de datas vencidas, ainda com resultado não verificado.
- Origens na base: Banco do Brasil (75); SPU/VendasGov (5); BuscAI Leilões (10); Fazenda do Estado de São Paulo (10); Banrisul (11); Portal Zuk (461); Lance no Leilão (246); Mega Leilões (16); Portal Seu Imóvel BB (2).
- O coletor BB reportou 78 registros importados na execução, enquanto o CSV final lista 75 registros com origem Banco do Brasil. Essa diferença de 3 registros precisa de reconciliação por ID antes de declarar a importação integral.
- O workflow registrou 725 anúncios com datas vencidas derivados da base ativa de 27.171 registros. **Esses 725 não são resultados históricos comprovados nem arrematações**; devem permanecer claramente marcados como resultado não verificado.
- O workflow #45 concluiu as etapas de coleta BB, consolidação e gravação. A atualização do CSV foi commitada no GitHub. Não foram publicados artifacts de auditoria nessa execução.

**Conclusão atualizada:** a consolidação técnica foi executada e a base de 836 linhas está gravada no GitHub, mas a cobertura nacional de resultados históricos 2021–2025 continua parcial. A concentração de 725 linhas em 2026 decorre de anúncios vencidos derivados da base ativa. A etapa seguinte é ampliar a coleta retrospectiva comprovada, priorizando Caixa, BB, Santander, Itaú, Bradesco, Banrisul, Sicoob e Sicredi, e reconciliar os 3 registros BB divergentes. Não apresentar a base como histórico nacional completo.

---

# ABIR TI — Plano de execução da base histórica de leilões (2021–2026)

**Status em 09/12/2026:** planejamento operacional registrado. A coleta histórica individualizada ainda NÃO foi concluída. A base atual de encerrados não deve ser apresentada como histórico nacional completo.

## Auditoria objetiva — 10/12/2026 (ampliação e correção de integração)

- `coleta/base_consolidada_leiloes.csv`: **1.158 imóveis** na base ativa; 14 registros do Eu Leilão foram integrados nesta fase, com cidade, UF e URL.
- `historico/base_leiloes_encerrados.csv`: **825 registros**. Distribuição por ano do certame/data de encerramento: 2021 = 40; 2022 = 37; 2023 = 5; 2024 = 10; 2025 = 8; 2026 = 725. Para 2024, 8 registros oficiais têm o ano identificado pelo código do leilão, mas a data exata da sessão não foi localizada; `Data_Encerramento` permanece vazia nesses casos.
- `historico/base_leiloes_encerrados_complementar.csv`: **100 registros**, todos os 100 também presentes na base histórica principal. Distribuição por ano do certame/data conhecida: 2021 = 40; 2022 = 37; 2023 = 5; 2024 = 10; 2025 = 8.
- Origens do complementar: Banco do Brasil (75), SPU/VendasGov (5), BuscAI Leilões (10) e Governo do Estado de São Paulo/SGGD (10).
- **Correção técnica importante:** a rotina de consolidação usava a mesma URL geral do catálogo BuscAI como chave para todos os registros e acabava fundindo 9 dos 10 imóveis. A função `key_for` foi corrigida para preservar os IDs de origem BuscAI; os 9 registros faltantes foram incorporados à base histórica principal.
- A integração SGGD/SP acrescentou 10 imóveis identificados em atos oficiais e planilha pública: **1 arrematado por R$ 4.115.000,00 e 9 declarados desertos**. Dois registros têm data da sessão confirmada em 2025; oito imóveis são de certames 2024, mas o extrato não informa a data exata da sessão, portanto a data ficou vazia e o ano foi preservado pelo código do leilão.
- Três imóveis retirados por liminar foram excluídos, pois não são leilões concluídos. Um SGI 43.361 com status conflitante em dois processos diferentes também foi excluído até resolver a divergência.
- A amostra BuscAI contém 10 imóveis com praças entre 2021 e 2025, todos classificados como **“Praças encerradas — resultado não confirmado”**; nenhum foi declarado vendido.
- A amostra Eu Leilão na base ativa acrescentou 14 registros históricos qualificados: 2022 = 4; 2023 = 1; 2024 = 7; 2025 = 2.
- Auditoria estrutural anterior à integração Banrisul: base histórica principal com **825 registros, 24 colunas, zero linhas malformadas e zero IDs duplicados**; complementar com **100 registros, 24 colunas, zero linhas malformadas e zero IDs duplicados**. Os 100 IDs complementares estão presentes na base histórica principal.
- CAIXA: documentação oficial confirma consulta de resultados homologados por UF, modalidade e ano desde maio de 2019; o portal oficial está identificado, mas o acesso automatizado apresentou bloqueio/desafio neste ambiente. Não contornar a proteção; obter arquivos oficiais acessíveis ou atas dos leiloeiros parceiros.
- Banco do Brasil: resposta oficial ao RIC 624/2023 informa 82 leilões, 200 imóveis ofertados e 185 vendas, com relação individualizada no anexo; o importador atual cobre parcialmente 2021–2023. A fonte não fornece cobertura 2024–2025.
- SGGD/SP: planilha oficial de imóveis desertos/fracassados e atos de homologação/adjudicação foram integrados. A fonte está cadastrada em `fontes_historicas.json`.
- Leilão Aqui: resultados individualizados visíveis em amostra recente, mas o filtro histórico exige cadastro; não importado.
- Hasta: coleta permanece pausada conforme solicitação anterior; não foi retomada nesta ampliação.
- Martelo Batido: dados abertos agregados (por estado/cidade/banco/ano), não individualizam imóveis; usar para estatística de cobertura, não para inserir imóveis individuais.
- Workflow de consolidação: a coleta BB foi tornada não bloqueante; se a Câmara estiver indisponível, mantém os 75 registros BB existentes e continua consolidando as outras fontes. A última execução consolidou 8 registros oficiais SGGD com ano de certame sem data de sessão.

**Conclusão da auditoria:** a base histórica principal chegou a 825 registros e inclui os 100 registros da base complementar. A fase histórica permanece aberta; não afirmar que todos os anos de 2021–2025 estão cobertos, não classificar praças vencidas como arrematações e não usar datas de homologação como datas de sessão.

## Diretriz operacional revisada — prioridade a bancos e instituições financeiras

A partir de 10/12/2026, a expansão deve priorizar **fontes oficiais de bancos, financeiras e cooperativas que financiam imóveis ou comercializam ativos retomados/BNDU**, antes de ampliar agregadores genéricos.

Ordem de execução:
1. **CAIXA e Banco do Brasil** — obter resultados homologados, atas e editais 2021–2025 por UF/ano/modalidade. Não inferir venda por anúncio retirado.
2. **Santander e Itaú** — catálogos oficiais com fichas individualizadas e códigos de imóvel; mapear paginação/IDs e recuperar atas dos leiloeiros parceiros para resultados históricos.
3. **Bradesco** — vitrine oficial que encaminha às plataformas dos leiloeiros; reconstruir histórico a partir de editais, atas e resultados por parceiro.
4. **Banrisul** — página oficial de bens à venda e andamento de licitações com editais; incluir condições de venda direta e financiamento apenas como metadados, não como resultado de leilão.
5. **Sicoob e Sicredi** — investigar editais de cooperativas singulares e bens não de uso (BNDU); mapear por cooperativa/UF porque não há garantia de catálogo nacional único.
6. **BRB, Inter e Safra** — mapear canais oficiais, parceiros e arquivos públicos depois das fontes acima.

Critérios de inclusão:
- Preferir domínio oficial da instituição ou documento oficial (edital, ata, homologação, resultado).
- Cada imóvel deve ter ID/código ou referência documental, descrição, município/UF e link de evidência; se a data exata da sessão não estiver disponível, manter data vazia e registrar o ano do certame separadamente.
- Separar status: anunciado, praça encerrada sem resultado, deserto, arrematado/homologado, venda direta e cancelado/retirado.
- Não confundir imóvel financiável com imóvel vendido; registrar condições de financiamento em campos próprios quando disponíveis.
- Usar leiloeiros parceiros como fonte de prova do resultado, mantendo banco proprietário como origem institucional.
- Não contornar CAPTCHA, login, bloqueios ou controles de acesso. Procurar arquivos públicos, APIs documentadas e páginas oficiais alternativas.

Fontes bancárias e financeiras adicionadas/atualizadas em `historico/fontes_historicas.json`: Santander Imóveis, Itaú Imóveis, Bradesco Leilões, Banrisul Bens à Venda, Sicoob e Sicredi. Os catálogos atuais estão confirmados em fontes oficiais; a cobertura histórica de 2021–2025 ainda precisa ser medida e não deve ser presumida.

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

## Atualização de execução — Banrisul, extração ampliada, 10/12/2026

- Foram extraídos mais dois editais oficiais em PDF: 0013022/2021 e 0013023/2022.
- O edital 0013022/2021 acrescentou 1 casa em Passo Fundo/RS, matrícula 14.561, com primeira praça em 20/12/2021 e segunda em 04/01/2022.
- O edital 0013023/2022 acrescentou 9 imóveis em Porto Alegre/RS (apartamentos, casa e unidades com boxes), com matrículas, endereços, datas e valores das duas praças individualizados.
- Somados ao registro anterior do edital 0013028/2022, o Banrisul agora contribui com **11 imóveis individualizados** na base histórica. Todos permanecem como **Resultado não verificado**, pois os editais não são atas de resultado.
- Base histórica publicada: **836 registros**; referência anual atualizada: 2021 = 41; 2022 = 47; 2023 = 5; 2024 = 10; 2025 = 8; 2026 = 725. As datas e os anos foram preservados conforme o certame; a casa do edital 2021 mantém 20/12/2021 como primeira sessão, registrando a segunda em 04/01/2022 nas observações.
- Próximo passo: recuperar atas/resultados dos leiloeiros dos editais Banrisul e extrair os demais PDFs do arquivo de 126 documentos, priorizando 2021–2025.
