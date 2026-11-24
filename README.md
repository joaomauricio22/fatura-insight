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
2. **Revisar**: confira os dados lidos, as taxas e os lançamentos. Se a soma não
   bater com o total, o app avisa e permite corrigir antes de confirmar.
3. **Confirmar**: a fatura passa a contar nos totais do painel.
4. **Categorizar**: na tela da fatura, escolha categoria e pessoa de cada
   lançamento. Marque “regra” para criar uma regra automática para o
   estabelecimento.
5. **Acompanhar**: o painel mostra faturas, atrasos, encargos estimados e totais
   por categoria/pessoa.

## Bancos suportados

| Banco | Status |
| --- | --- |
| Nubank | Parser completo, validado com fatura real |
| Mercado Pago | Reconhecido, parser pendente (PDF de exemplo protegido por senha) |
| Itaú | Reconhecido, parser pendente (falta fatura de exemplo) |

Se o banco não for reconhecido, a importação falha com uma mensagem clara em vez
de gravar dados errados. O cadastro manual continua disponível pelo admin.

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
  parsers/              adaptadores por banco (base, nubank, mercadopago, itau)
  services/             importação de PDF e aplicação de regras
  models.py             persistência (Fatura, Lancamento, Rateio, ...)
  views.py, forms.py    camada web
  templates/            telas
static/css/app.css      estilo próprio, sem CDN
dados/                  PDFs, mídia e textos extraídos (ignorado pelo git)
scripts/                inspeção de PDF e smoke test
```

A lógica de domínio e os parsers não importam Django, então podem ser reutilizados
por uma API ou aplicativo móvel no futuro.

## Testes

```cmd
.venv\Scripts\python -m pytest
```

Os testes cobrem parsing de valores/datas, cálculo de juros, parser do Nubank,
reconciliação, importação do PDF real e as telas principais.

Smoke test com o PDF de exemplo:

```cmd
.venv\Scripts\python manage.py shell -c "exec(open('scripts/smoke.py', encoding='utf-8').read()); main()"
```

## Privacidade

- PDFs e textos extraídos ficam em `dados/`, ignorado pelo git.
- O banco SQLite (`db.sqlite3`) também é ignorado.
- Não há telemetria, CDN ou chamadas externas.

## Limitações conhecidas

- Faturas digitalizadas (imagem) não são suportadas; seria necessário OCR.
- O parser do Mercado Pago depende de uma fatura de exemplo sem senha.
- O parser do Itaú ainda não foi implementado.
- A data de pagamento considerada é a do último pagamento registrado.
