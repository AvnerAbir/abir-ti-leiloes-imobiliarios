# Auditoria da primeira entrega — ABIR TI
Data: 14/12/2026

## Escopo
Auditoria estática do arquivo `coleta/base_consolidada_com_caixa.csv`, inspeção do fluxo de links do `app.py`, cadastro central `coleta/fontes.json` e testes automatizados. Nenhuma consulta de usuário foi executada e nenhuma raspagem externa foi disparada.

## Base consolidada
- Registros: **27.171**
- Fontes: Caixa 25.222; Portal Zuk 871; Lance no Leilão 684; Banco do Brasil 231; Vitrine Bradesco 101; Banco PAN/D1LANCE 35; Mega Leilões 27.
- Links HTTP: **27.171/27.171**.
- Links distintos: **27.171**.
- Duplicidades exatas: **0**.
- Duplicidades por fonte + código não vazio: **0**.
- Códigos de imóvel vazios: **36** (35 PAN/D1LANCE e 1 Zuk).
- Registros sem UF/município: **34**; mais 2 registros com UF não reconhecida. O app sinaliza esses registros como erro na camada de apresentação.

## Verificações específicas
- **Caixa:** 25.222 links oficiais individualizados com o código do imóvel. A base também contém 25.222 links alternativos do integrador, todos com o mesmo código do imóvel no caminho. O app agora oferece a ficha alternativa individual quando o portal oficial falhar, além da busca oficial.
- **Bradesco:** 101 registros, 101 URLs distintas no formato individual `/auctions/<slug>`. A resolução de links foi endurecida para nunca devolver o catálogo genérico `/auctions?type=realstate`; sem slug/ficha individual, o botão é omitido.
- **Banco do Brasil:** 231 registros, 231 URLs distintas no formato `/imovel/id/<código>`.
- **Zuk, Lance no Leilão e Mega Leilões:** todos os registros da base têm link HTTP e os links são distintos dentro de cada fonte.

## Correções aplicadas
1. Criado `coleta/links_anuncios.py` para centralizar e validar URLs individuais por origem.
2. O app usa a ficha alternativa individual da Caixa apenas quando o host e o código do imóvel correspondem.
3. O Bradesco não usa mais URL genérica como anúncio; somente URL individual ou slug válido.
4. Registros sem classificação e sem código são exibidos como **Parcial**; links inválidos são exibidos como **Erro**, evitando que cadastros incompletos desapareçam dos indicadores.
5. Criados testes unitários para Caixa, Bradesco e Banco do Brasil.

## Limites da validação
- A auditoria dos 27.171 registros foi feita sobre os dados e formatos de URL armazenados. Não significa que cada portal externo tenha sido aberto e validado ao vivo.
- O histórico técnico registra bloqueios externos/CAPTCHA na Caixa e HTTP 403 no portal do BB. Não foi tentado contornar essas proteções.
- O cadastro de fontes mantém a coleta automática desabilitada até validação de termos/acesso. O workflow `coleta_diaria.yml` atual integra um CSV de entrada quando enviado manualmente; não é um coletor agendado que busque anúncios novos por si só. Portanto, a renovação automática diária da base ainda precisa de uma fonte de entrada/agendamento efetivamente operacional.
- A primeira entrega pode ser validada quanto à consulta da base existente e aos links individualizados; a atualização diária de estoque e a ampliação de fontes ficam como pendências explícitas, não como funcionalidades já comprovadas.

## Testes
Os testes unitários da suíte GitHub Actions foram executados para as novas regras de links e passaram. A execução integrada completa da interface/compilação permanece aguardando conclusão do workflow associado ao commit de 14/12/2026.
