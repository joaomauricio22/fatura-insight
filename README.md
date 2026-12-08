# Fatura Insight

Aplicativo single-user para analisar faturas de cartão de crédito em PDF:

- extrai os lançamentos do PDF (texto selecionável, sem OCR);
- confere a soma dos lançamentos contra o total da fatura;
- categoriza gastos por **categoria** e por **pessoa**, com regras automáticas;
- calcula uma **estimativa de encargos por atraso** usando as taxas impressas na
  própria fatura, com memória de cálculo e projeções.

Por padrão, tudo roda na sua máquina, sem enviar PDFs ou textos para serviços
externos. Também é possível publicar com login, PostgreSQL e armazenamento de
PDFs em nuvem — veja [Hospedagem](#hospedagem).

## Requisitos

- Python 3.13+
- Windows (testado com CMD/PowerShell)

## Instalação

```cmd
cd C:\Users\jo22m\dev\fatura-insight
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
```

O `createsuperuser` cria a conta de acesso. A aplicação exige login em todas as
telas, inclusive no uso local.

Opcional: copie `.env.example` para `.env` e ajuste `DJANGO_DEBUG`/`DJANGO_SECRET_KEY`.

## Executar

```cmd
.venv\Scripts\python manage.py runserver
```

Abra <http://127.0.0.1:8000> e entre em `/contas/entrar/` com a conta criada.

## Fluxo de uso

1. **Importar**: envie o PDF da fatura (e a senha, se o PDF for protegido).
2. **Revisar**: compare o PDF original lado a lado com os lançamentos extraídos.
3. **Confirmar**: a fatura passa a contar nos totais do painel.
4. **Entender**: acompanhe os gastos do mês, categorias, pessoas e evolução.
5. **Categorizar**: organize os lançamentos e crie regras automáticas.

## Organização e manutenção

- Pessoas e categorias usam o mesmo seletor de cor: paleta padrão, seletor nativo,
  código hexadecimal e prévia ao vivo.
- A tela de importação lista as faturas recentes e permite removê-las com
  confirmação; lançamentos, rateios, pagamentos e o PDF são apagados.
- A tela de lançamentos possui filtros separados por **banco** e **cartão**,
  combináveis entre si, incluindo a opção “Sem cartão”. Faturas sem cartão usam
  o banco detectado como fallback.
- As barras de categoria/pessoa usam degradê proporcional ao valor e, ao passar
  o mouse, focar ou clicar, mostram detalhes e abrem os lançamentos filtrados.
- O painel é mensal: mostra total gasto, comparação, maior categoria, valores sem
  categoria, evolução de 6 meses e lançamentos recentes.
- Todo lançamento recebe um rateio inicial automaticamente, mantendo os totais
  consistentes mesmo antes da categorização.
- Lançamentos divididos exibem controles individuais para cada parcela na tela da
  fatura.

### PDFs protegidos por senha

- Você pode informar a senha no upload ou na tela dedicada que aparece depois.
- Se errar, não precisa reenviar o arquivo: o PDF fica temporário por 15 minutos,
  com limite de 5 verificações por arquivo e cooldown de 15 minutos após o limite.
- Reenviar o mesmo PDF sem novas credenciais mantém a tentativa em andamento;
  enviar uma senha ou cartão corrigido tenta importar com os novos dados.
- O contador é persistente e incrementado atomicamente no SQLite. Se uma versão
  antiga tiver faturas duplicadas, a migração interrompe sem excluir nada; use
  `manage.py resolver_faturas_duplicadas --manter mais-nova --confirmar` para
  preservar todos os dados, marcar as cópias como duplicadas fora dos totais e
  limpar apenas o hash delas.
- A opção **“Salvar senha para as próximas faturas deste banco”** guarda a senha
  criptografada no banco local. Nas importações seguintes, o app tenta a senha
  salva automaticamente.
- A senha nunca é exibida na interface e pode ser removida na tela de importação.
- A criptografia usa uma chave independente em `dados/.chave_senhas` (ou
  `PDF_PASSWORD_KEY`, quando definida). Senhas antigas são convertidas
  automaticamente pela migração `0007`.
- Para inspecionar um PDF protegido pelo script, use uma variável de ambiente:

```cmd
set ITAU_PDF_SENHA=senha_do_pdf
.venv\Scripts\python scripts\inspecionar_pdf.py dados\exemplos\itau-2026-10.pdf --senha-env ITAU_PDF_SENHA --words
```

## Bancos suportados

| Banco | Status |
| --- | --- |
| Nubank | Parser completo, validado com fatura real |
| Itaú | Parser completo, validado com faturas reais de 2025 e 2026 |

Mercado Pago foi retirado do escopo. Se o banco não for reconhecido, a importação
falha com uma mensagem clara em vez de gravar dados errados. O cadastro manual
continua disponível pelo admin.

## Como os encargos são estimados

- A base é o valor da fatura menos os pagamentos registrados no app.
- A multa usa o percentual impresso na fatura.
- Os juros usam a taxa de atraso (juros + mora) impressa na fatura. Se a fatura
  separar rotativo e mora, o app usa cada taxa separadamente.
- O padrão é **juros compostos** com taxa diária equivalente:
  `(1 + i_mensal)^(1/30) − 1`. A tela de premissas indica a fórmula usada.
- **Nenhuma taxa é inventada**: quando a fatura não informa uma taxa, o cálculo
  avisa e não aplica juros.
- Se a fatura já foi paga com atraso, os encargos são calculados sobre o valor
  que ficou em aberto até a data do pagamento.
- O resultado é uma **estimativa**. O banco pode usar critérios próprios de
  contagem de dias e de alocação de pagamentos.

## Arquitetura

```
config/                 configuração Django
faturas/
  domain/               regras puras (sem Django): valores, juros, reconciliação, tipos
  parsers/              adaptadores por banco (base, nubank, itau)
  services/             importação de PDF, senhas criptografadas e regras
  models.py             persistência (Fatura, Lancamento, Rateio, SenhaBanco, ...)
  views.py, forms.py    camada web
  templates/            telas
static/css/app.css      estilo próprio, sem CDN
static/js/app.js       interações leves (seletor de cor e auto-submit)
dados/                  PDFs, mídia e textos extraídos (ignorado pelo git)
scripts/                inspeção de PDF e smoke test
```

A lógica de domínio e os parsers não importam Django, então podem ser reutilizados
por uma API ou aplicativo móvel no futuro.

## Testes

```cmd
.venv\Scripts\python -m pytest
```

Os testes cobrem parsing de valores/datas, cálculo de juros, parsers do Nubank e
Itaú, reconciliação, fluxo de senha com token, senhas criptografadas, edição de
pessoas e as telas principais.

Smoke test com o PDF de exemplo:

```cmd
.venv\Scripts\python manage.py shell -c "exec(open('scripts/smoke.py', encoding='utf-8').read()); main()"
```

## Privacidade

- PDFs e textos extraídos ficam em `dados/`, ignorado pelo git.
- Os PDFs importados ficam em `dados/privado/` e só podem ser baixados por uma
  rota com token secreto; `/media/` não é servido publicamente.
- PDFs antigos em `dados/media/` são movidos automaticamente no primeiro download
  ou pelo comando `manage.py mover_pdfs_privado`.
- A chave local de criptografia (`dados/.chave_senhas`) também é ignorada.
- O banco SQLite (`db.sqlite3`) também é ignorado.
- Não há telemetria, CDN ou chamadas externas no modo local.
- No modo local o app não tem autenticação: use `runserver` em loopback e não
  exponha em `0.0.0.0` ou na rede.
- No modo publicado, todas as telas exigem login (`/contas/entrar/`) e os PDFs
  ficam em um bucket privado, servidos apenas por rota autenticada com token.

## Hospedagem

O GitHub Pages **não serve** para este projeto: ele só publica HTML/CSS/JS e não
executa Django, banco nem upload de PDF. Para acesso público, use um serviço que
rode Python (Render, Railway, Fly.io ou VPS).

O projeto já vem preparado para:

- login obrigatório em todas as telas, exceto a página de entrada, o login do
  admin e o endpoint de saúde `/saude/`;
- PostgreSQL via `DATABASE_URL`;
- PDFs em bucket S3-compatível (Cloudflare R2, Supabase Storage ou AWS S3);
- arquivos estáticos com WhiteNoise;
- Gunicorn como servidor WSGI;
- cookies seguros, HTTPS e HSTS quando `DJANGO_DEBUG=0`.

### Passo a passo com Render + Neon + Cloudflare R2

1. **Banco:** crie um PostgreSQL gratuito no [Neon](https://neon.tech) e copie a
   connection string (`postgresql://...?...sslmode=require`).
2. **PDFs:** crie um bucket **privado** no Cloudflare R2 e um token de API com
   permissão de leitura e escrita. Anote o endpoint
   `https://<account-id>.r2.cloudflarestorage.com`.
3. **Chave das senhas:** gere uma chave Fernet e guarde-a no gerenciador de senhas:

   ```cmd
   .venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

4. **Deploy:** no Render, escolha **New → Blueprint**, conecte o repositório e
   confirme o `render.yaml`. Preencha as variáveis pedidas:
   - `PDF_PASSWORD_KEY`: a chave do passo 3;
   - `DATABASE_URL`: a string do Neon;
   - `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`,
     `AWS_SECRET_ACCESS_KEY`: dados do R2.
5. **Usuário:** o plano Free do Render não tem Shell. Crie a conta na sua
   máquina, apontando para o banco de produção. No **CMD**, a partir da pasta do
   projeto:

   ```cmd
   set DJANGO_DEBUG=0
   set DJANGO_SECRET_KEY=chave-temporaria-apenas-para-este-comando
   set PDF_PASSWORD_KEY=a-mesma-chave-do-passo-3
   set DATABASE_URL=postgresql://...string-do-neon...
   .venv\Scripts\python.exe manage.py createsuperuser
   ```

   Ao terminar, limpe as variáveis e feche essa janela do terminal:

   ```cmd
   set DATABASE_URL=
   set DJANGO_SECRET_KEY=
   set PDF_PASSWORD_KEY=
   ```

   Use a mesma `PDF_PASSWORD_KEY` do Render: ela é validada na inicialização,
   mesmo em comandos que não leem PDFs.
6. Acesse `https://<seu-servico>.onrender.com/contas/entrar/` e entre com a
   conta criada no passo 5.

O `build.sh` executa `collectstatic` e `migrate` em cada deploy. O Render injeta
`RENDER_EXTERNAL_HOSTNAME`, que já é aceito automaticamente em `ALLOWED_HOSTS` e
`CSRF_TRUSTED_ORIGINS`.

### Variáveis de ambiente

| Variável | Obrigatória em produção | Função |
| --- | --- | --- |
| `DJANGO_DEBUG` | sim (`0`) | desliga modo debug e ativa segurança |
| `DJANGO_SECRET_KEY` | sim | chave única do Django |
| `PDF_PASSWORD_KEY` | sim | criptografa senhas de PDF salvadas |
| `DATABASE_URL` | sim | conexão PostgreSQL |
| `AWS_STORAGE_BUCKET_NAME` | sim, para persistir PDFs | bucket privado |
| `AWS_S3_ENDPOINT_URL` | para R2/Supabase | endpoint S3-compatível |
| `AWS_S3_REGION_NAME` | não (`auto`) | região do bucket |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | sim, com bucket | credenciais |
| `DJANGO_ALLOWED_HOSTS` | com domínio próprio | hosts aceitos, separados por vírgula |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | com domínio próprio | origens `https://...` |

Sem `AWS_STORAGE_BUCKET_NAME`, os PDFs vão para o disco local. Em planos com
disco efêmero (como o Render Free), eles desaparecem no próximo deploy.

### Operação e segurança

- Não há cadastro público: só o usuário criado por `createsuperuser` (ou pelo
  admin) entra.
- Os dados são isolados por **Workspace**: cada usuário vê apenas o próprio
  espaço. Acessos a IDs de outro workspace retornam 404.
- O login tem limite de tentativas por usuário e por IP (bloqueio temporário).
- Em `/contas/` o usuário troca a própria senha e pode excluir a conta,
  removendo dados e PDFs.
- O logout exige `POST`; links GET são recusados.
- Rode **um worker** (`--workers 1`): o upload pendente de senha usa um arquivo
  temporário local entre requisições.
- O plano gratuito do Render hiberna após inatividade; o primeiro acesso pode
  demorar alguns segundos.
- Faça backup do PostgreSQL (`pg_dump`), do bucket e da `PDF_PASSWORD_KEY`.
  Sem essa chave, as senhas de PDF salvas não podem ser recuperadas.
- `/admin/` continua disponível para o superusuário; use senha longa e única.
- `/saude/` responde `{"status":"ok","banco":"ok"}` (ou HTTP 503 se o banco
  estiver fora) sem exigir login e sem expor dados. Use para monitoramento
  manual; não a configure como health check do Render, pois consultar o banco
  periodicamente impede o Neon de hibernar e consome a cota gratuita.
- Para domínio próprio, inclua-o em `DJANGO_ALLOWED_HOSTS` e
  `DJANGO_CSRF_TRUSTED_ORIGINS`.

## Limitações conhecidas

- Faturas digitalizadas (imagem) não são suportadas; seria necessário OCR.
- O parser do Itaú foi validado nos layouts de 2025 e 2026; variações muito
  diferentes podem exigir ajustes.
- A data de pagamento considerada é a do último pagamento registrado.
- Não há compartilhamento de workspace entre contas (plano familiar futuro):
  cada conta usa o próprio espaço. Papéis (`admin`, `member`, `viewer`) já
  existem no modelo, mas ainda não há interface para convidar membros.
- A recuperação de senha por e-mail ainda não foi implementada; a redefinição
  é feita pelo admin (`createsuperuser`/`changepassword`).
- O upload pendente (antes de informar a senha do PDF) usa disco local por até
  15 minutos; em produção, rode um único worker.
