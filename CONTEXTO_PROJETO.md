# Fatura Insight — Contexto do Projeto e Diretrizes de Desenvolvimento

## 1. Visão geral

O Fatura Insight é um aplicativo desenvolvido em Django para gerenciamento e análise de faturas de cartão de crédito.

O objetivo é transformar o projeto em um produto digital comercial, com possibilidade de gerar renda recorrente por meio de assinaturas.

O projeto deverá evoluir de uma aplicação inicialmente individual/local para uma plataforma SaaS segura, preparada para atender múltiplos usuários.

Repositório:
https://github.com/joaomauricio22/fatura-insight

## 2. Objetivo comercial

O modelo de monetização escolhido é assinatura recorrente.

A prioridade inicial é oferecer um plano individual.

Futuramente, existe a intenção de disponibilizar um plano compartilhado/familiar, semelhante aos planos familiares de serviços como Spotify.

### Diretrizes comerciais

- Começar com um plano individual.
- Cada cliente deve possuir seus próprios dados financeiros.
- Preparar a arquitetura para planos compartilhados futuros.
- Compartilhar uma assinatura não significa compartilhar automaticamente dados financeiros.
- Cada pessoa deve possuir sua própria conta e autenticação.
- O compartilhamento de informações financeiras deverá ser opcional e depender de permissões explícitas.
- Não implementar pagamentos antes de estruturar corretamente contas, permissões e isolamento de dados.
- Validar a disposição dos usuários a pagar antes de assumir preços ou custos de infraestrutura.

O objetivo é construir uma fonte de renda extra recorrente, começando gradualmente e controlando os custos.

## 3. Estado atual do produto

O projeto já possui funcionalidades importantes:

- Importação de faturas em PDF.
- Extração de informações de faturas do Nubank e Itaú.
- Conferência dos lançamentos com o valor total da fatura.
- Revisão e confirmação dos dados importados.
- Categorização de despesas.
- Identificação de pessoas associadas aos gastos.
- Divisão de lançamentos por rateios.
- Regras automáticas de categorização.
- Painel de acompanhamento financeiro.
- Histórico de faturas.
- Registro de pagamentos.
- Estimativa de encargos por atraso.
- Armazenamento local dos documentos.
- Suporte a armazenamento S3-compatível, incluindo Cloudflare R2.

### Tecnologias utilizadas

- Python 3.13+
- Django 5.2
- SQLite no ambiente local.
- PostgreSQL opcional para produção.
- HTML, CSS e JavaScript.
- pdfplumber para extração de informações dos PDFs.
- cryptography/Fernet para criptografia de senhas de PDFs.
- WhiteNoise para arquivos estáticos.
- Gunicorn para execução em produção.
- pytest e pytest-django para testes.

As tecnologias e versões devem ser conferidas no código atual antes de qualquer alteração.

## 4. Arquitetura atual

Estrutura principal conhecida:

- `config/`: configurações do Django.
- `faturas/models.py`: modelos de dados.
- `faturas/views.py`: views e operações da aplicação.
- `faturas/forms.py`: formulários.
- `faturas/domain/`: regras de domínio, cálculos e valores.
- `faturas/parsers/`: interpretação de PDFs.
- `faturas/services/`: serviços de importação, armazenamento e categorização.
- `faturas/tests/`: testes automatizados.
- `templates/`: interfaces HTML.
- `static/`: CSS, JavaScript e recursos estáticos.

A aplicação utiliza autenticação padrão do Django e possui proteção global de login nas páginas principais.

Essa descrição é uma referência inicial. O código atual é sempre a fonte de verdade.

## 5. Auditoria de segurança realizada

Foi realizada uma primeira auditoria estática do código-fonte disponível no branch `main` do GitHub.

Nenhum arquivo foi alterado durante essa auditoria.

### Problema crítico: ausência de isolamento entre usuários

Os modelos atuais não possuem vínculo adequado com um usuário ou espaço de trabalho proprietário.

Entre os modelos identificados na auditoria estão:

- Fatura
- Cartao
- Pessoa
- Categoria
- Lancamento
- Rateio
- Regra
- SenhaBanco

As consultas das views também não realizam filtragem consistente por usuário.

Consequentemente, a autenticação existente não garante privacidade entre clientes.

Duas pessoas autenticadas na mesma instalação podem acessar os mesmos dados financeiros.

O problema também pode alcançar:

- PDFs importados.
- Senhas de PDFs salvas.
- Cartões cadastrados.
- Categorias e regras.
- Pagamentos.
- Relatórios e indicadores.

**Esse problema é um bloqueador para disponibilizar o produto como SaaS multiusuário.**

### Outros pontos identificados

1. Não foi identificado mecanismo de limitação de tentativas de login.
2. `DEBUG` assume `True` quando a variável `DJANGO_DEBUG` não é informada.
3. A arquitetura atual ainda não possui gerenciamento de assinaturas.
4. Não existe fluxo de cadastro público de usuários.
5. Não existe estrutura completa de exclusão de conta e gerenciamento de membros.

Esses achados devem ser revalidados na próxima auditoria. Não assumir que a análise anterior identificou todos os problemas ou que o código permaneceu inalterado.

### Pontos positivos identificados

- Login obrigatório nas páginas principais.
- Proteção CSRF ativa.
- Cookies de sessão HTTPOnly.
- Cookies seguros em produção.
- Redirecionamento HTTPS e HSTS configurados.
- Senhas de PDFs protegidas com Fernet.
- Chave de criptografia independente da SECRET_KEY do Django.
- Armazenamento privado dos PDFs.
- Download de documentos protegido por autenticação e token.
- Limite de tamanho de upload no formulário.
- Testes específicos para autenticação, armazenamento e importação.

Observação: a auditoria anterior foi estática. Os testes automatizados não foram executados naquela análise e não foi realizado teste de invasão.

## 6. Arquitetura futura desejada

A aplicação deverá ser preparada para funcionar com múltiplas contas independentes.

A decisão arquitetural inicial é utilizar o conceito de Workspace (espaço de trabalho).

### Modelos conceituais sugeridos

**User**

Representa a conta individual de cada pessoa.

Inicialmente, manter o sistema de usuários padrão do Django.

**Workspace**

Representa um espaço financeiro privado.

Cada usuário terá inicialmente seu próprio Workspace.

**WorkspaceMembership**

Relaciona usuários aos espaços de trabalho.

Deverá permitir definir permissões e papéis, preparando a aplicação para compartilhamento futuro.

**Subscription**

Representa a assinatura, seu plano, situação e informações de cobrança.

**SubscriptionGroup**

Representa um grupo de assinaturas, preparando o sistema para planos familiares ou compartilhados.

Esses nomes são propostas conceituais. Antes de implementar, avaliar a necessidade de cada modelo e evitar complexidade desnecessária.

### Relação esperada

Plano individual:

- Um usuário.
- Um Workspace privado.
- Uma assinatura individual.

Plano familiar futuro:

- Um grupo de assinatura.
- Um titular responsável pelo pagamento.
- Vários usuários independentes.
- Cada usuário mantém seu Workspace privado.

O compartilhamento de pagamento não deve conceder acesso automático aos dados financeiros dos demais membros.

Futuramente, poderá existir compartilhamento opcional de um Workspace, mediante convite e permissões explícitas.

## 7. Prioridades de desenvolvimento

### Fase 1 — Planejamento arquitetural

- Analisar toda a estrutura atual.
- Mapear todos os modelos e relacionamentos.
- Identificar todas as consultas e operações que acessam dados financeiros.
- Identificar dependências entre modelos.
- Planejar a migração do banco existente.
- Definir como PDFs e senhas serão associados aos Workspaces.
- Definir as regras de autorização.
- Avaliar quais agentes especializados realmente serão necessários.

Não implementar antes de concluir esse planejamento.

### Fase 2 — Isolamento multiusuário

- Criar a estrutura de Workspaces.
- Criar o relacionamento entre usuários e Workspaces.
- Vincular os registros financeiros aos respectivos espaços.
- Adaptar todas as consultas.
- Adaptar operações de criação, edição e exclusão.
- Proteger os downloads de PDFs.
- Separar senhas de PDFs por Workspace.
- Garantir que regras e categorias não sejam compartilhadas indevidamente.

### Fase 3 — Autenticação e contas

- Criar fluxo de cadastro.
- Implementar recuperação de senha.
- Implementar limitação de tentativas de login.
- Implementar gerenciamento básico de conta.
- Planejar exclusão de conta e seus dados.
- Revisar sessões e permissões.

### Fase 4 — Testes e validação

Criar testes específicos com dois ou mais usuários.

Exemplos:

- Usuário A não consegue visualizar faturas do usuário B.
- Usuário A não consegue editar faturas do usuário B.
- Usuário A não consegue excluir registros do usuário B.
- Usuário A não consegue baixar PDFs do usuário B.
- Usuário A não consegue consultar senhas salvas do usuário B.
- Usuário A não consegue alterar cartões, categorias ou regras do usuário B.
- Um Workspace não consegue acessar dados de outro Workspace.
- O titular de uma assinatura compartilhada não recebe acesso automático aos dados financeiros dos membros.

Todos os testes existentes também devem continuar funcionando.

### Fase 5 — Preparação comercial

Somente após a segurança e a arquitetura multiusuário estarem consolidadas:

- Desenvolver onboarding.
- Definir planos.
- Validar preços.
- Implementar integração de pagamentos.
- Implementar controle de assinatura.
- Criar mecanismos de cancelamento e renovação.
- Preparar o plano familiar futuro.

## 8. Segurança e privacidade

O Fatura Insight lida com informações financeiras pessoais.

Portanto, segurança e privacidade são requisitos fundamentais do produto.

Diretrizes obrigatórias:

- Nunca permitir acesso a dados de outro Workspace sem autorização.
- Não confiar apenas na existência de login.
- Validar permissões no servidor em todas as operações.
- Não expor PDFs em diretórios públicos.
- Não armazenar senhas de PDFs em texto puro.
- Não expor tokens, chaves ou credenciais.
- Não registrar dados financeiros sensíveis em logs.
- Proteger arquivos temporários.
- Planejar backups e restauração.
- Implementar exclusão segura de dados.
- Avaliar obrigações aplicáveis da LGPD.
- Revisar permissões e armazenamento externo antes de disponibilizar o SaaS.

## 9. Ambiente OpenCode e agentes

O OpenCode é a ferramenta principal de desenvolvimento assistido por IA.

Ambiente conhecido:

- Windows.
- VS Code.
- CMD como terminal preferencial.
- Git e GitHub.
- OpenCode Go.
- Context7 conectado.

### Estado real dos agentes

**O único agente especializado personalizado confirmado como existente é `code-reviewer`.**

Os seguintes agentes foram apenas sugeridos e ainda NÃO existem:

- `security-auditor`
- `qa-engineer`
- `product-analyst`

Não presumir que esses agentes estão disponíveis.

Antes de utilizar qualquer agente:

1. Inspecionar a configuração real do OpenCode.
2. Verificar os agentes disponíveis.
3. Identificar seus nomes e responsabilidades.
4. Preservar as configurações existentes.
5. Não tentar chamar agentes que não estejam configurados.

### Agentes planejados

Os seguintes papéis poderão ser criados quando necessário:

**Agente principal**

Responsável por coordenar o trabalho, planejar e implementar as tarefas autorizadas. Utilizar o agente principal padrão do OpenCode, sem criar um agente personalizado desnecessário.

**`security-auditor` — planejado, ainda não criado**

Responsabilidades:
- Auditar autenticação e autorização.
- Investigar isolamento de dados.
- Revisar uploads e downloads.
- Verificar proteção de PDFs e segredos.
- Identificar riscos de exposição de dados.
- Produzir relatórios com evidências.

**`qa-engineer` — planejado, ainda não criado**

Responsabilidades:
- Planejar testes.
- Criar testes automatizados.
- Executar testes e identificar regressões.
- Validar os fluxos principais.
- Verificar isolamento entre usuários.

**`product-analyst` — planejado, ainda não criado**

Responsabilidades:
- Analisar requisitos.
- Avaliar experiência do usuário.
- Identificar oportunidades de melhoria.
- Priorizar funcionalidades comerciais.
- Avaliar necessidades do plano individual e do futuro plano familiar.

**`code-reviewer` — existente**

Responsabilidades:
- Revisar qualidade do código.
- Identificar problemas de legibilidade.
- Avaliar duplicações.
- Verificar consistência arquitetural.
- Identificar regressões e problemas de manutenção.

### Regras para criação dos agentes

- Não criar agentes desnecessários.
- Criar somente agentes cuja utilidade esteja justificada.
- Antes de criar, apresentar responsabilidades e permissões propostas.
- Não substituir nem sobrescrever o `code-reviewer` existente.
- Configurar permissões mínimas necessárias.
- Agentes de auditoria devem priorizar leitura e análise.
- Agentes de QA podem criar testes e executá-los quando autorizados.
- Nenhum agente deve alterar funcionalidades sem autorização.
- Evitar execução simultânea de vários agentes sem necessidade.
- Atualizar este documento quando os agentes forem efetivamente criados.

## 10. MCPs e integrações

### Context7

Já conectado.

Utilizar para consultar documentação atualizada de Django, Python e bibliotecas relevantes.

### GitHub

Integração desejada para facilitar consulta de repositório, issues, pull requests e histórico.

Verificar se está conectado antes de utilizar.

### Playwright

Pode ser considerado para testes automatizados de interface e fluxos E2E.

Não assumir que já está instalado ou configurado.

### PostgreSQL

Uma integração de inspeção poderá ser considerada futuramente, preferencialmente com usuário somente leitura em ambiente de desenvolvimento.

Não permitir acesso irrestrito a banco de produção.

### Diretriz geral

Não adicionar MCPs, plugins ou dependências apenas por conveniência. Avaliar custo, segurança e benefício antes de recomendar.

## 11. Diretrizes para trabalhar com OpenCode

1. Não alterar arquivos sem entender o contexto.
2. Não implementar funcionalidades sem planejamento.
3. Não fazer grandes refatorações sem justificar.
4. Preservar funcionalidades existentes.
5. Não remover testes para fazer uma implementação passar.
6. Criar testes para novas funcionalidades.
7. Informar os arquivos alterados.
8. Explicar decisões arquiteturais.
9. Utilizar documentação atualizada por meio do Context7 quando necessário.
10. Priorizar segurança, manutenção e simplicidade.
11. Respeitar o estado real dos agentes e ferramentas configurados.
12. Não acessar, imprimir ou compartilhar `.env`, tokens, senhas, chaves ou dados financeiros reais.
13. Nunca executar migrations em produção sem autorização explícita e estratégia de backup.
14. Não realizar commits ou push sem autorização.

## 12. Instruções para a próxima tarefa

Antes de qualquer implementação relacionada à migração multiusuário:

1. Releia integralmente este documento.
2. Examine o código atual do repositório.
3. Verifique se o branch e os arquivos correspondem ao contexto descrito.
4. Não assuma que a auditoria anterior identificou todos os problemas.
5. Faça uma nova análise dos modelos, views, serviços, formulários, URLs e testes.
6. Inspecione a configuração real dos agentes.
7. Utilize somente agentes que existam de fato.
8. Se considerar necessário criar novos agentes, apresente a proposta e aguarde aprovação.
9. Produza um plano técnico detalhado de migração.
10. Identifique riscos de perda de dados e incompatibilidades nas migrations.
11. Apresente a sequência de implementação.
12. Aguarde aprovação antes de alterar arquivos.

**Tarefa inicial: elaborar o plano técnico de transformação do Fatura Insight em uma aplicação multiusuário com isolamento por Workspace, preservando os dados e funcionalidades atuais.**

Não implementar ainda. Primeiro apresentar diagnóstico e plano de execução.

---

## Direção do projeto

O Fatura Insight deve ser desenvolvido como um produto real, não apenas como um projeto de portfólio.

A prioridade é construir uma aplicação confiável, segura, simples de utilizar e que resolva um problema real.

A evolução deve ser gradual: primeiro segurança e estrutura, depois experiência do usuário, validação comercial e monetização.