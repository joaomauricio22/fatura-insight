# Fatura Insight

Aplicativo local (single-user) para analisar faturas de cartão de crédito em PDF:

- extrai os lançamentos do PDF (texto selecionável, sem OCR);
- confere a soma dos lançamentos contra o total da fatura;
- categoriza gastos por **categoria** e por **pessoa**, com regras automáticas;
- calcula uma **estimativa de encargos por atraso** usando as taxas impressas na
  própria fatura, com memória de cálculo e projeções.

Tudo roda na sua máquina. Nenhum PDF, texto extraído ou dado é enviado para
serviços externos.

## Requisitos

- Python 3.13+
- Windows (testado com CMD/PowerShell)

## Instalação

```cmd
cd C:\Users\jo22m\dev\fatura-insight
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
```

Opcional: copie `.env.example` para `.env` e ajuste `DJANGO_DEBUG`/`DJANGO_SECRET_KEY`.

## Executar

```cmd
.venv\Scripts\python manage.py runserver
```

Abra <http://127.0.0.1:8000>.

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
- Não há telemetria, CDN ou chamadas externas.
- O app é local e single-user, sem autenticação. Use `runserver` em loopback; não
  exponha em `0.0.0.0` ou na rede sem adicionar autenticação e autorização.

## Limitações conhecidas

- Faturas digitalizadas (imagem) não são suportadas; seria necessário OCR.
- O parser do Itaú foi validado nos layouts de 2025 e 2026; variações muito
  diferentes podem exigir ajustes.
- A data de pagamento considerada é a do último pagamento registrado.
