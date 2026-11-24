from datetime import date
from decimal import Decimal

from faturas.domain.reconciliacao import reconciliar
from faturas.parsers.itau import ItauParser

PAGINA_1_2026 = """
Titular JOAO MAURICIO ARAUJO LEITAO
Cartão 5149.XXXX.XXXX.4362
Vencimento: 10/11/2026
Emissão: 03/11/2026
Total da fatura anterior 155,19
Pagamento efetuado em 13/10/2026 -155,19
Lançamentos atuais 982,93
Total desta fatura 982,93
Pagamento mínimo:
R$ 238,02
Juros: 15,99% am - 507,83% aa
"""

PAGINA_2_2026 = """
Pagamentos efetuados
13/10 Pagamento via conta -155,19
Lançamentos: compras e saques
JOAO MAURICIO A LEITAO
DATA ESTABELECIMENTO VALOR EM R$
23/10 Est Teto Juros Parc Fat -24,13
10/09 CAIO PINTURADU 02/02 190,00
11/09 JIM.COM* 67716 02/02 190,00
13/10 MERCADO MODESTO 70,64
21/10 PLANET ANIMAL 169,90
21/10 MERCADO MODESTO 207,14
Lançamentos no cartão 803,55
Lançamentos: produtos e serviços
DATA PRODUTOS/SERVIÇOS VALOR EM R$
22/11 FINANCIAM FAT 12/12 179,38
Lançamentos produtos e serviços 179,38
Encargos cobrados nesta fatura
Juros do rotativo 15,99 % 0,00
Juros de mora 1,00 % am 0,00
Multa por atraso 2,00 % 0,00
IOF de financiamento (0,38 % + 0,00820 % a.d.) 0,00
Juros Máximos do contrato 15,99 % am 507,83 % aa
Limite total de crédito 1.200,00
Limite disponível 217,07
Limite total utilizado 982,93
"""

PAGINA_1_2025 = """
Totaldafaturaanterior 204,08
Pagamentoefetuadoem13/10/2025 -204,08
LLançamentosatuais 193,09
Totaldestafatura 268,97
Titular JOAOMAURICIOARAUJOLEITAO
Cartão 5149.XXXX.XXXX.4362
Vencimento:10/11/2025
Emissão:03/11/2025
Pagamentomínimo:
R$110,97
JurosMáximos:15,00%am-447,63%aa
JOAO MAURICIO ARAUJO LEITAO
"""

PAGINA_2_2025 = """
Lançamentos:comprasesaques
JOAOMAURICIOALEITAO(final4362)
DATA ESTABELECIMENTO VALOREMR$
21/05 DATAFORINFORMATIC06/12 116,74
24/10 DROGARIALEGITIMADAF 38,96
Lançamentosnocartão(final4362) 155,70
JOAOMAURICIOALEITAO(final2051)
DATA ESTABELECIMENTO VALOREMR$
10/09 Shopee*SHOPEE*JrQu02/02 27,49
10/09 Shopee*SHOPEE*JrQualid -0,01
29/10 UberUBER*TRIPHELP.U 6,98
Lançamentosnocartão(final2051) 34,46
Lançamentos:produtoseserviços
DATA PRODUTOS/SERVIÇOS VALOREMR$
03/11 ENCARGOSDEATRASO 2,93
Lançamentosprodutoseserviços 2,93
"""

PAGINA_3_2025 = """
Encargoscobradosnestafatura
Jurosdorotativo 15,60% 60,87
Jurosdemora 1,00%am 0,57
Multaporatraso 2,00% 11,47
IOFdefinanciamento (0,38%+0,00820%a.d.) 2,97
TotaldeencargosemR$ 75,88
JurosMáximosdocontrato 15,10%am 453,46%aa
"""


def test_cabecalho_resumo_e_taxas_2026():
    fatura = ItauParser().extrair([PAGINA_1_2026, PAGINA_2_2026])

    assert fatura.banco == "itau"
    assert fatura.titular == "JOAO MAURICIO ARAUJO LEITAO"
    assert fatura.data_vencimento == date(2026, 11, 10)
    assert fatura.data_fechamento == date(2026, 11, 3)
    assert fatura.competencia == "2026-11"
    assert fatura.valor_total == Decimal("982.93")
    assert fatura.valor_minimo == Decimal("238.02")
    assert fatura.saldo_anterior == Decimal("155.19")
    assert fatura.total_compras == Decimal("982.93")
    assert fatura.taxa_rotativo_mes == Decimal("15.99")
    assert fatura.taxa_mora_mes == Decimal("1.00")
    assert fatura.multa_pct == Decimal("2.00")
    assert fatura.cet_rotativo_ano == Decimal("507.83")
    assert fatura.taxa_parcelamento_mes == Decimal("15.99")
    assert fatura.limite_total == Decimal("1200.00")


def test_lancamentos_e_reconciliacao_2026():
    fatura = ItauParser().extrair([PAGINA_1_2026, PAGINA_2_2026])

    assert len(fatura.lancamentos) == 8
    assert sum(item.tipo == "pagamento" for item in fatura.lancamentos) == 1
    financiamento = next(item for item in fatura.lancamentos if item.tipo == "financiamento")
    assert financiamento.estabelecimento == "FINANCIAM FAT"
    assert financiamento.parcela_numero == 12
    assert financiamento.data == date(2025, 11, 22)

    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("982.93")
    assert resultado.secoes == []


def test_layout_compacto_multiplos_cartoes_e_encargos_2025():
    fatura = ItauParser().extrair([PAGINA_1_2025, PAGINA_2_2025, PAGINA_3_2025])

    assert fatura.titular == "JOAO MAURICIO ARAUJO LEITAO"
    assert fatura.valor_total == Decimal("268.97")
    assert fatura.valor_minimo == Decimal("110.97")
    assert fatura.taxa_rotativo_mes == Decimal("15.60")
    assert fatura.taxa_mora_mes == Decimal("1.00")
    assert fatura.multa_pct == Decimal("2.00")
    assert fatura.cet_rotativo_ano == Decimal("453.46")
    assert fatura.total_iof == Decimal("2.97")

    assert len(fatura.lancamentos) == 11
    assert {item.final_cartao for item in fatura.lancamentos if item.final_cartao} == {
        "4362",
        "2051",
    }
    primeira = next(item for item in fatura.lancamentos if item.estabelecimento == "DATAFORINFORMATIC")
    assert primeira.parcela_numero == 6
    assert primeira.parcela_total == 12
    assert primeira.data == date(2025, 5, 21)

    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("268.97")
    assert resultado.secoes == []


def test_pagamentos_repetidos_sao_preservados_e_normalizados():
    pagina_1 = """
Titular JOAO DA SILVA
Cartão 5149.XXXX.XXXX.4362
Vencimento: 10/11/2026
Emissão: 03/11/2026
Total da fatura anterior 0,00
Lançamentos atuais 400,00
Total desta fatura 200,00
Pagamento mínimo:
R$ 20,00
"""
    pagina_2 = """
Pagamentos efetuados
13/10 Pagamento via conta 100,00
13/10 Pagamento via conta 100,00
Lançamentos: compras e saques
JOAO DA SILVA
DATA ESTABELECIMENTO VALOR EM R$
10/10 Loja A 200,00
11/10 Loja B 200,00
Lançamentos no cartão 400,00
Lançamentos: produtos e serviços
DATA PRODUTOS/SERVIÇOS VALOR EM R$
Lançamentos produtos e serviços 0,00
"""
    fatura = ItauParser().extrair([pagina_1, pagina_2])
    pagamentos = [item for item in fatura.lancamentos if item.tipo == "pagamento"]

    assert len(pagamentos) == 2
    assert all(item.valor == Decimal("-100.00") for item in pagamentos)
    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("200.00")


def test_continuacao_de_tabela_sem_marcador_preserva_cartao():
    pagina_1 = """
Titular JOAO DA SILVA
Cartão 5149.XXXX.XXXX.4362
Vencimento: 10/11/2026
Emissão: 03/11/2026
Total da fatura anterior 0,00
Lançamentos atuais 150,00
Total desta fatura 150,00
Pagamento mínimo:
R$ 15,00
"""
    pagina_2 = """
Lançamentos: compras e saques
JOAO DA SILVA(final4362)
DATA ESTABELECIMENTO VALOR EM R$
10/10 Loja A 100,00
"""
    pagina_3 = """
11/10 Loja B 50,00
Lançamentos no cartão(final4362) 150,00
Lançamentos: produtos e serviços
DATA PRODUTOS/SERVIÇOS VALOR EM R$
Lançamentos produtos e serviços 0,00
"""
    fatura = ItauParser().extrair([pagina_1, pagina_2, pagina_3])
    compras = [item for item in fatura.lancamentos if item.tipo == "compra"]

    assert len(compras) == 2
    assert compras[1].estabelecimento == "Loja B"
    assert compras[1].final_cartao == "4362"
    assert reconciliar(fatura).ok


def test_encargos_continuam_na_pagina_seguinte():
    pagina_3a = """
Encargoscobradosnestafatura
Jurosdorotativo 15,60% 60,87
Jurosdemora 1,00%am 0,57
"""
    pagina_3b = """
Multaporatraso 2,00% 11,47
IOFdefinanciamento (0,38%+0,00820%a.d.) 2,97
TotaldeencargosemR$ 75,88
JurosMáximosdocontrato 15,10%am 453,46%aa
"""
    fatura = ItauParser().extrair(
        [PAGINA_1_2025, PAGINA_2_2025, pagina_3a, pagina_3b]
    )
    encargos = [
        item for item in fatura.lancamentos if item.secao == "Encargos"
    ]

    assert len(encargos) == 4
    assert sum((item.valor for item in encargos), Decimal("0")) == Decimal("75.88")
    assert reconciliar(fatura).ok
