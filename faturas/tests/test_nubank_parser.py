from datetime import date
from decimal import Decimal

import pytest

from faturas.domain.reconciliacao import reconciliar
from faturas.parsers.nubank import NubankParser

PAGINA_1 = """Olá, Maria.
Esta é a sua fatura de
novembro, no valor de
R$ 1.000,00
Data de vencimento: 23 NOV 2026
Período vigente: 15 OUT a 15 NOV
Limite total do cartão de crédito: R$ 5.000,00
1 de 5
"""

PAGINA_2 = """MARIA SILVA
FATURA 23 NOV 2026 EMISSÃO E ENVIO 15 NOV 2026
2. Parcele a sua fatura
Parcelar em 3 Parcelar em 6
Juros totais
(14,50% a.m.)
2 de 5
"""

PAGINA_3 = """Juros rotativo 16,1% ao mês CET 503,15% ao ano
Juros de parcelamento do saldo devedor da fatura consulte o app na contratação
Juros e mora em caso de atraso 17,1% ao mês + 2% multa CET: 570,17% ao ano
3 de 5
"""

PAGINA_4 = """RESUMO DA FATURA ATUAL
Fatura anterior R$ 0,00
Pagamento recebido R$ 0,00
Total de compras de todos os cartões, 15 OUT a 15 NOV R$ 1.000,00
IOF de compras internacionais R$ 0,00
Total a pagar R$ 1.000,00
Pagamento mínimo para não ficar em atraso R$ 150,00
Fechamento da próxima fatura 15 DEZ 2026
Saldo em aberto da próxima fatura R$ 0,00
Saldo em aberto total R$ 0,00
LIMITES DISPONÍVEIS
Utilizado Disponível
Limite total R$ 1.000,00 R$ 5.000,00
4 de 5
"""

PAGINA_5 = """TRANSAÇÕES DE 15 OUT A 15 NOV
Maria Silva R$ 1.000,00
15 OUT •••• 1234 Mercado Teste - Parcela 2/4 R$ 200,00
16 OUT •••• 1234 Loja A R$ 300,00
31 OUT •••• 1234 Loja B R$ 100,00
USD 10.00
Conversão: USD 1 = R$ 5,00
31 OUT   IOF de "Loja B" R$ 1,50
02 NOV •••• 1234 Loja C R$ 398,50
5 de 5
"""

PAGINAS = [PAGINA_1, PAGINA_2, PAGINA_3, PAGINA_4, PAGINA_5]


@pytest.fixture
def fatura():
    return NubankParser().extrair(PAGINAS)


def test_cabecalho(fatura):
    assert fatura.banco == "nubank"
    assert fatura.titular == "MARIA SILVA"
    assert fatura.data_vencimento == date(2026, 11, 23)
    assert fatura.periodo_inicio == date(2026, 10, 15)
    assert fatura.periodo_fim == date(2026, 11, 15)
    assert fatura.competencia == "2026-11"


def test_resumo(fatura):
    assert fatura.valor_total == Decimal("1000.00")
    assert fatura.valor_minimo == Decimal("150.00")
    assert fatura.saldo_anterior == Decimal("0.00")
    assert fatura.total_compras == Decimal("1000.00")
    assert fatura.limite_total == Decimal("5000.00")
    assert fatura.limite_utilizado == Decimal("1000.00")
    assert fatura.limite_disponivel == Decimal("4000.00")


def test_taxas(fatura):
    assert fatura.taxa_rotativo_mes == Decimal("16.1")
    assert fatura.taxa_atraso_mes == Decimal("17.1")
    assert fatura.multa_pct == Decimal("2")
    assert fatura.cet_rotativo_ano == Decimal("503.15")
    assert fatura.cet_atraso_ano == Decimal("570.17")
    assert fatura.taxa_parcelamento_mes == Decimal("14.5")


def test_lancamentos(fatura):
    assert len(fatura.lancamentos) == 5
    primeiro = fatura.lancamentos[0]
    assert primeiro.data == date(2026, 10, 15)
    assert primeiro.estabelecimento == "Mercado Teste"
    assert primeiro.parcela_numero == 2
    assert primeiro.parcela_total == 4
    assert primeiro.valor == Decimal("200.00")
    assert primeiro.final_cartao == "1234"
    assert primeiro.portador == "Maria Silva"


def test_compra_internacional(fatura):
    loja_b = next(item for item in fatura.lancamentos if item.estabelecimento == "Loja B")
    assert loja_b.moeda == "USD"
    assert loja_b.valor_original == Decimal("10.00")
    assert loja_b.cotacao == Decimal("5.00")


def test_iof(fatura):
    iof = next(item for item in fatura.lancamentos if item.tipo == "iof")
    assert iof.valor == Decimal("1.50")


def test_reconciliacao(fatura):
    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("1000.00")
    assert resultado.diferenca == Decimal("0.00")


def test_subtotais_das_secoes_conferem(fatura):
    resultado = reconciliar(fatura)
    assert resultado.secoes == []


def test_pagamento_nao_entra_como_gasto():
    pagina_4 = PAGINA_4.replace(
        "Fatura anterior R$ 0,00", "Fatura anterior R$ 100,00"
    ).replace("Total a pagar R$ 1.000,00", "Total a pagar R$ 500,00")
    pagina_5 = """TRANSAÇÕES DE 15 OUT A 15 NOV
Maria Silva R$ 500,00
10 OUT •••• 1234 Loja R$ 500,00
Pagamentos e Financiamentos -R$ 100,00
20 OUT   Pagamento em 20 OUT −R$ 100,00
5 de 5
"""
    fatura = NubankParser().extrair(
        [PAGINA_1, PAGINA_2, PAGINA_3, pagina_4, pagina_5]
    )

    assert len(fatura.lancamentos) == 2
    pagamento = fatura.lancamentos[1]
    assert pagamento.tipo == "pagamento"
    assert pagamento.valor == Decimal("-100.00")
    assert fatura.soma_pagamentos() == Decimal("100.00")

    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("500.00")
