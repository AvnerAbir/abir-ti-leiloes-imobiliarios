# ABIR TI — Plataforma de Inteligência em Leilões Imobiliários

Plataforma tecnológica para centralização, organização, consulta e análise de oportunidades imobiliárias provenientes de diferentes fontes.

**Aplicação:** https://abir-ti-leiloes-imobiliarios-dt2e5dm7ftryzzsv8w32uh.streamlit.app/

**Repositório:** https://github.com/AvnerAbir/abir-ti-leiloes-imobiliarios

**Branch principal:** `main`

**Guia técnico:** [docs/CONTINUIDADE_TECNICA.md](docs/CONTINUIDADE_TECNICA.md)

**Referência documental:** 24/11/2026.

---

## 1. Objetivo

O ABIR TI tem como objetivo reunir dados de imóveis de diferentes fontes, padronizar informações e oferecer ferramentas de pesquisa e identificação de oportunidades.

A plataforma está em desenvolvimento contínuo e deve evoluir para incorporar novas fontes, histórico de preços, indicadores e recursos de inteligência imobiliária.

## 2. Tecnologias

- Python
- Streamlit
- Pandas
- Playwright
- Requests
- Git e GitHub
- GitHub Actions
- Streamlit Community Cloud

## 3. Situação atual

Última base consolidada documentada:

- 26.804 registros.
- 35 colunas.
- 25.222 registros históricos da Caixa.
- 438 registros novos incorporados do Lance.
- 1.144 registros de outras fontes históricas.

A aplicação oferece consulta, filtros e exportação de dados.

Esses números representam o último estado confirmado, não uma atualização em tempo real.

## 4. Fontes de dados

### Lance

Coletor desenvolvido em Python com Playwright.

Arquivos:
- `coleta/coletar_lance.py`
- `coleta/enviar_lance_github.py`
- `coleta/integrar_lance.py`

Última integração confirmada:
- 653 registros coletados.
- 438 novos registros.
- 215 duplicados.
- Base final com 26.804 registros.

A coleta é local. O envio ao GitHub e o workflow de integração estão implementados.

### Caixa

Foi desenvolvido e executado localmente um coletor para consulta de um serviço de terceiro:

`https://www.imoveisleilaobrasil.com.br/api/imoveis`

Não foi comprovado que esse serviço seja uma API oficial da Caixa.

Coleta realizada em 24/11/2026:
- 18.276 registros.
- 183 páginas.
- 35 colunas.
- 18.276 IDs únicos.
- Nenhum ID vazio.

Teste de integração em cópia da base:
- 18.276 registros coletados.
- 18.276 duplicados.
- Nenhum registro novo.

O teste não atualizou a base principal.

O integrador atual adiciona registros novos, mas não atualiza os campos dos imóveis existentes.

O coletor Caixa permanece como desenvolvimento local. Sua publicação não é prioridade nesta etapa.

### Bradesco

Existe desenvolvimento experimental local em `coleta/coletor_bradesco.py`.

Ainda não está habilitado para operação regular.

### PAN / D1LANCE

Fonte identificada, mas pendente de autorização e integração.

Não presumir que todos os lotes da plataforma sejam imóveis disponíveis diretamente pelo Banco PAN.

## 5. Aplicação

Arquivo principal: `app.py`.

A aplicação é publicada no Streamlit Community Cloud.

A base consolidada documentada é:

`coleta/base_consolidada_com_caixa.csv`

Atenção: o caminho efetivamente utilizado pelo `app.py` deve ser conferido antes de qualquer alteração, pois existe também `coleta/base_consolidada_leiloes.csv`, com estrutura diferente.

## 6. Integração e automação existente

O workflow:

`.github/workflows/coleta_diaria.yml`

Executa a integração do Lance quando acionado pelos eventos configurados ou manualmente.

Não existe automação geral de coleta de todas as fontes.

A automação da Caixa está fora do escopo atual.

## 7. Segurança

Nunca publicar:
- Senhas.
- Tokens.
- `secrets.toml`.
- `usuarios.json`.
- Credenciais.
- Arquivos de configuração sensíveis.

A autenticação utiliza configurações protegidas no Streamlit Cloud.

Revisar os arquivos antes de cada commit. Não utilizar `git add .` indiscriminadamente.

## 8. Prioridades de continuidade

1. Documentar e compreender a aplicação publicada.
2. Confirmar o caminho da base realmente utilizado.
3. Entender a estrutura e a origem dos dados.
4. Documentar o funcionamento dos coletores e integradores existentes.
5. Preservar o histórico da base.
6. Melhorar a atualização de registros existentes.
7. Validar novas fontes antes de ativá-las.
8. Planejar evoluções de inteligência imobiliária.

## 9. Orientação ao novo desenvolvedor

Começar pela leitura do [Guia de Continuidade Técnica](docs/CONTINUIDADE_TECNICA.md).

Consultar o histórico de commits, conferir os arquivos efetivamente publicados e reproduzir o ambiente antes de modificar o projeto.

O código e o histórico do GitHub prevalecem em caso de divergência com esta documentação.

Funcionalidades planejadas não devem ser apresentadas como concluídas.

## 10. Compartilhamento controlado de relatórios HTML

O aplicativo gera relatórios HTML e pode criar links individuais com limite de **3 aberturas por link**. O relatório é criptografado antes de ser armazenado no repositório; o link aponta para a aplicação Streamlit, que valida o código, registra o acesso e só então libera o conteúdo. O contador é persistente no GitHub e não depende do navegador.

### Secrets obrigatórios no Streamlit Community Cloud

Em **Manage app → Settings → Secrets**, manter os secrets atuais e acrescentar:

```toml
github_token = "TOKEN_FINE_GRAINED_COM_CONTENTS_READ_WRITE"
github_owner = "AvnerAbir"
github_repo = "abir-ti-leiloes-imobiliarios"
github_branch = "main"
app_url = "https://abir-ti-leiloes-imobiliarios-dt2e5dm7ftryzzsv8w32uh.streamlit.app"
share_encryption_key = "GERAR_CHAVE_FERNET_FORA_DO_REPOSITORIO"
```

Não substituir nem apagar os demais secrets já existentes, especialmente `usuarios_json`. A chave `share_encryption_key` deve ser mantida exclusivamente nos Secrets do Streamlit, nunca no código ou no GitHub. O token Fine-grained deve estar limitado ao repositório `AvnerAbir/abir-ti-leiloes-imobiliarios`, com permissão **Contents: Read and write**.

### Visibilidade da aplicação

A aplicação Streamlit precisa estar acessível publicamente na camada do Streamlit Community Cloud para que destinatários externos abram os links. A autenticação própria da ABIR TI continua ativa para entrar na plataforma; o link de relatório usa uma rota separada, protegida pelo código aleatório e pelo limite de acessos.

### Limites e observações

- Cada sessão de navegador consome no máximo uma abertura por link; atualizações dentro da mesma sessão não consomem novas aberturas.
- O limite padrão é três sessões de acesso no total por link. Ao atingir o limite, o link é bloqueado.
- Um novo compartilhamento cria outro código e contador.
- Os arquivos `.enc` armazenados no repositório são cifrados; a chave de descriptografia permanece apenas nos Secrets.
- O limite controla a abertura pelo link. Não impede que alguém que já visualizou o conteúdo faça capturas de tela ou copie informações.
- Links antigos publicados diretamente como HTML público, se existirem, não passam por esse controle e devem ser revogados separadamente.
- Para retirar um compartilhamento antes do limite, marcar seus metadados como revogados no armazenamento. A remoção de conteúdo público pode não invalidar cópias temporárias de CDN/navegadores.

## 11. Indicadores municipais de criminalidade nos relatórios

Os relatórios HTML e Word apresentam um resumo visual de segurança pública por município, com ícones pequenos, taxa de homicídios por 100 mil habitantes, quantidade registrada quando disponível, ano de referência e fonte.

### Fonte e abrangência

- Ipea / Atlas da Violência: séries municipais de homicídios registrados (série 20: taxa; série 328: quantidade), com base no Sistema de Informações sobre Mortalidade (SIM/MS).
- SINESP/VDE: outros indicadores municipais somente quando já estiverem disponíveis na base territorial local integrada.
- O cache do módulo `relatorios/inteligencia_criminalidade.py` tem validade de até 90 dias e mantém o último snapshot válido se a consulta falhar.

### Classificação analítica ABIR TI

A classificação é uma faixa de triagem criada para o relatório, não um rótulo oficial do Ipea ou do MJSP:

- **Baixo:** até 10 homicídios registrados por 100 mil habitantes.
- **Médio:** acima de 10 até 30 por 100 mil.
- **Alto:** acima de 30 por 100 mil.

A classificação se refere exclusivamente à violência letal medida por homicídios registrados. Não representa toda a criminalidade, não mede ocorrências no bairro ou no endereço do imóvel e não substitui análise local. Quando não há dado municipal válido, o relatório informa a indisponibilidade e não atribui classificação.

O Atlas da Violência 2026 também apresenta estimativas de homicídios ocultos em suas análises e alerta para limitações dos registros oficiais. A série municipal integrada pelo ABIR TI nesta versão utiliza a série de homicídios registrados; não deve ser confundida com a estimativa de homicídios registrados + ocultos.

Fontes:
- Ipea — [Atlas da Violência](https://www.ipea.gov.br/atlasviolencia/)
- Ipea / FBSP — [Atlas da Violência 2026](https://forumseguranca.org.br/wp-content/uploads/2026/05/atlas-violencia-2026-relatorio-completo.pdf)
- MJSP — [Mapa da Segurança Pública 2026](https://www.gov.br/mj/pt-br/assuntos/noticias/mapa-da-seguranca-publica-2026-traz-30-indicadores-nacionais-sobre-criminalidade/)
