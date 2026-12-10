# Reverse API Engineer na ABIR TI

Integração experimental do [Reverse API Engineer](https://github.com/kalil0321/reverse-api-engineer) para descobrir endpoints usados por páginas públicas, gerar clientes Python e avaliar alternativas aos coletores HTML.

## Como executar

1. No GitHub, abra **Settings → Secrets and variables → Actions → New repository secret**.
2. Crie o secret `ANTHROPIC_API_KEY` com uma chave válida da Anthropic. Não coloque o valor no código, nos arquivos do repositório ou em logs.
3. Abra **Actions → Reverse API Engineer - descobrir APIs públicas → Run workflow**.
4. Escolha Hasta, Leilão Aqui ou Busca Leilões e execute.
5. Baixe o artefato gerado. Revise o cliente e o exemplo antes de integrar qualquer endpoint ao coletor.

## O que a automação faz

- Instala Reverse API Engineer, Playwright e Chromium em runner isolado do GitHub Actions.
- Usa o modo agent com navegador Playwright headless e gera código Python.
- Investiga somente a página pública escolhida no formulário.
- Guarda os arquivos como artefato por 14 dias.
- Não grava automaticamente código gerado na branch principal nem altera CSVs.

## Segurança e limites

- Não contorna CAPTCHA, autenticação, paywall, 403/429 ou controles de acesso.
- Respeita termos de uso e limites de requisição dos portais.
- Descobrir tráfego do navegador não garante que exista histórico completo de 2021–2025 disponível.
- Leilão encerrado não é automaticamente classificado como arrematado.
- Código gerado deve ser revisado e testado antes de uso.
- O workflow tem permissão somente de leitura no repositório.

## Estado desta integração

O workflow foi preparado em branch separada para não interromper a coleta histórica já em andamento. A execução depende do secret `ANTHROPIC_API_KEY`. A existência do workflow não significa que a descoberta já foi executada ou que novos imóveis foram incorporados à base.
