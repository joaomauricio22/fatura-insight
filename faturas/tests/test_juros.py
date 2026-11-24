from datetime import date
from decimal import Decimal

from faturas.domain.juros import EntradaJuros, calcular, projetar

VENCIMENTO = date(2026, 11, 23)
HOJE = date(2026, 11, 24)


def _entrada(**kwargs):
    padrao = dict(
        valor_total=Decimal("1212.40"),
        data_vencimento=VENCIMENTO,
        hoje=HOJE,
        taxa_atraso_mes=Decimal("17.1"),
        multa_pct=Decimal("2"),
    )
    padrao.update(kwargs)
    return EntradaJuros(**padrao)


def test_fatura_a_vencer_nao_tem_encargos():
    resultado = calcular(_entrada(hoje=date(2026, 11, 20)))
    assert resultado.status == "a_vencer"
    assert resultado.dias_atraso == 0
    assert resultado.total_encargos == Decimal("0.00")
    assert resultado.total_atualizado == Decimal("1212.40")


def test_fatura_vencida_um_dia():
    resultado = calcular(_entrada())
    assert resultado.status == "em_atraso"
    assert resultado.dias_atraso == 1
    assert resultado.total_encargos == Decimal("30.65")
    assert resultado.total_atualizado == Decimal("1243.05")

    nomes = [componente.nome for componente in resultado.componentes]
    assert "Multa por atraso" in nomes
    assert "Juros e mora (taxa de atraso)" in nomes


def test_fatura_quitada():
    resultado = calcular(_entrada(valor_pago=Decimal("1212.40")))
    assert resultado.status == "paga"
    assert resultado.total_encargos == Decimal("0.00")
    assert resultado.saldo_devedor == Decimal("0.00")


def test_fatura_quitada_com_atraso_calcula_encargos():
    resultado = calcular(
        _entrada(
            valor_pago=Decimal("1212.40"),
            data_pagamento=date(2026, 11, 25),
        )
    )
    assert resultado.status == "paga_com_atraso"
    assert resultado.dias_atraso == 2
    assert resultado.total_encargos > 0
    assert resultado.saldo_devedor == Decimal("0.00")


def test_pagamento_parcial():
    resultado = calcular(_entrada(valor_pago=Decimal("500")))
    assert resultado.status == "parcial_em_atraso"
    assert resultado.saldo_devedor == Decimal("712.40")
    assert resultado.total_encargos > 0


def test_sem_taxa_nao_inventa_juros():
    resultado = calcular(
        _entrada(taxa_atraso_mes=None, taxa_rotativo_mes=None, taxa_mora_mes=None)
    )
    assert resultado.total_encargos == Decimal("24.25")  # só a multa
    assert any("taxa de juros" in alerta.lower() for alerta in resultado.alertas)


def test_sem_multa_avisa():
    resultado = calcular(_entrada(multa_pct=None))
    assert resultado.total_encargos > 0
    assert any("multa" in alerta.lower() for alerta in resultado.alertas)


def test_juros_simples():
    # Em prazos longos, juros compostos superam os simples; em um único dia a
    # relação se inverte, por isso o teste usa dois meses de atraso.
    vencimento_antigo = date(2026, 9, 23)
    composto = calcular(_entrada(data_vencimento=vencimento_antigo))
    simples = calcular(
        _entrada(data_vencimento=vencimento_antigo, juros_compostos=False)
    )
    assert simples.total_encargos < composto.total_encargos
    assert any("simples" in premissa.lower() for premissa in simples.premissas)


def test_rotativo_e_mora_separados():
    resultado = calcular(
        _entrada(
            taxa_atraso_mes=None,
            taxa_rotativo_mes=Decimal("16.1"),
            taxa_mora_mes=Decimal("1"),
        )
    )
    nomes = [componente.nome for componente in resultado.componentes]
    assert "Juros do rotativo" in nomes
    assert "Juros de mora" in nomes


def test_alerta_de_teto_regulatorio():
    resultado = calcular(
        _entrada(
            valor_total=Decimal("100"),
            data_vencimento=date(2020, 1, 1),
            hoje=date(2026, 1, 1),
            taxa_atraso_mes=Decimal("17.1"),
        )
    )
    assert resultado.total_encargos > Decimal("100")
    assert any("teto" in alerta.lower() for alerta in resultado.alertas)


def test_projecao_30_60_90():
    projecoes = projetar(_entrada(), dias=(30, 60, 90))
    assert [dias for dias, _ in projecoes] == [30, 60, 90]
    assert projecoes[0][1].dias_atraso == 31
    assert projecoes[2][1].total_atualizado > projecoes[0][1].total_atualizado
