# Reverse API Engineer na ABIR TI

Integração experimental do [Reverse API Engineer](https://github.com/kalil0321/reverse-api-engineer) para descobrir endpoints usados por páginas públicas, gerar clientes Python e avaliar alternativas aos coletores HTML.

## Como executar

1. No GitHub, abra **Actions → Reverse API Engineer - descobrir APIs públicas → Run workflow**.
2. Escolha Hasta, Leilão Aqui ou Busca Leilões e execute.
3. Baixe o artefato gerado. Revise o cliente e o exemplo antes de integrar qualquer endpoint ao coletor.

O workflow está configurado para usar o SDK OpenCode e o modelo gratuito padrão `opencode/big-pickle`. Assim, não exige `ANTHROPIC_API_KEY` nem outra chave de API paga. A disponibilidade do modelo gratuito, limites do serviço e eventuais alterações do provedor podem afetar a execução.

## O que a automação faz

- Instala Reverse API Engineer no runner isolado do GitHub Actions.
- Usa o modo agent com navegador headless e gera código Python.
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

O workflow foi atualizado para OpenCode gratuito. A integração ainda precisa de uma execução bem-sucedida no GitHub Actions; a existência do workflow não significa que a descoberta já foi executada ou que novos imóveis foram incorporados à base.
