"""Cálculo estimado de encargos por atraso de fatura de cartão.

O módulo é puro (sem Django) e recebe as taxas **impressas na fatura**.
Nenhuma taxa é inventada: quando ausente, o cálculo avisa e não aplica juros.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .valores import formatar_moeda, formatar_percentual, q2

ZERO = Decimal("0")

STATUS_ROTULOS = {
    "paga": "Paga",
    "paga_com_atraso": "Paga com atraso",
    "a_vencer": "A vencer",
    "vence_hoje": "Vence hoje",
    "em_atraso": "Em atraso",
    "parcial_a_vencer": "Parcialmente paga, a vencer",
    "parcial_em_atraso": "Parcialmente paga, em atraso",
}


@dataclass
class EntradaJuros:
    valor_total: Decimal
    data_vencimento: date
    hoje: date
    valor_pago: Decimal = ZERO
    data_pagamento: date | None = None
    taxa_rotativo_mes: Decimal | None = None
    taxa_atraso_mes: Decimal | None = None
    taxa_mora_mes: Decimal | None = None
    multa_pct: Decimal | None = None
    juros_compostos: bool = True


@dataclass
class Componente:
    nome: str
    valor: Decimal
    formula: str


@dataclass
class ResultadoJuros:
    status: str
    rotulo: str
    dias_atraso: int
    saldo_devedor: Decimal
    valor_pago: Decimal
    componentes: list[Componente] = field(default_factory=list)
    total_encargos: Decimal = ZERO
    total_atualizado: Decimal = ZERO
    alertas: list[str] = field(default_factory=list)
    premissas: list[str] = field(default_factory=list)
    memoria: list[str] = field(default_factory=list)

    @property
    def em_atraso(self) -> bool:
        return self.status in {"em_atraso", "parcial_em_atraso", "paga_com_atraso"}


def _fator_composto(taxa_mes: Decimal, dias: int) -> Decimal:
    """Fator de juros compostos com taxa diária equivalente à mensal."""
    if dias <= 0 or taxa_mes <= 0:
        return Decimal("1")
    taxa = float(taxa_mes) / 100.0
    fator = math.exp((dias / 30.0) * math.log1p(taxa))
    return Decimal(str(fator))


def _juros(
    saldo: Decimal,
    taxa_mes: Decimal,
    dias: int,
    compostos: bool,
) -> Decimal:
    if saldo <= 0 or taxa_mes <= 0 or dias <= 0:
        return ZERO
    if compostos:
        return q2(saldo * (_fator_composto(taxa_mes, dias) - 1))
    return q2(saldo * (taxa_mes / 100) * Decimal(dias) / Decimal(30))


def calcular(entrada: EntradaJuros) -> ResultadoJuros:
    total = q2(entrada.valor_total)
    pago = q2(entrada.valor_pago)
    saldo = max(total - pago, ZERO)
    vencimento = entrada.data_vencimento

    # Data de referência: hoje, ou a data do pagamento quando a fatura foi quitada.
    quitada = pago >= total and total > 0
    referencia = entrada.hoje
    if quitada and entrada.data_pagamento is not None:
        referencia = entrada.data_pagamento
    elif quitada:
        # Sem data de pagamento, assume quitação na data de vencimento para
        # não inventar encargos que a fatura não comprova.
        referencia = vencimento

    dias_atraso = max((referencia - vencimento).days, 0)
    venceu = referencia > vencimento

    if quitada:
        status = "paga_com_atraso" if venceu else "paga"
    elif entrada.hoje < vencimento:
        status = "parcial_a_vencer" if pago > 0 else "a_vencer"
    elif entrada.hoje == vencimento:
        status = "parcial_a_vencer" if pago > 0 else "vence_hoje"
    else:
        status = "parcial_em_atraso" if pago > 0 else "em_atraso"

    resultado = ResultadoJuros(
        status=status,
        rotulo=STATUS_ROTULOS[status],
        dias_atraso=dias_atraso,
        saldo_devedor=saldo,
        valor_pago=pago,
    )

    resultado.premissas.append(
        "Estimativa baseada nas taxas impressas nesta fatura. O banco pode usar "
        "critérios próprios de contagem de dias e de alocação de pagamentos."
    )
    if entrada.juros_compostos:
        resultado.premissas.append(
            "Juros compostos com taxa diária equivalente: (1 + i_mensal)^(1/30) − 1."
        )
    else:
        resultado.premissas.append("Juros simples pro rata die: i_mensal ÷ 30 por dia.")

    # Base dos encargos: o saldo em aberto ou, se já quitada com atraso, o
    # valor total que ficou em aberto até o pagamento.
    base = total if quitada else saldo

    # Sem atraso ou sem valor sujeito a encargos.
    if not venceu or base <= 0:
        resultado.total_atualizado = saldo
        if quitada and entrada.data_pagamento:
            resultado.memoria.append(
                f"Fatura quitada em {entrada.data_pagamento:%d/%m/%Y}, "
                f"antes ou na data de vencimento ({vencimento:%d/%m/%Y})."
            )
        return resultado

    if quitada:
        resultado.memoria.append(
            f"Fatura quitada em {referencia:%d/%m/%Y}, {dias_atraso} dia(s) "
            f"após o vencimento ({vencimento:%d/%m/%Y})."
        )
        resultado.memoria.append(
            f"Encargos calculados sobre {formatar_moeda(base)}, o valor que "
            "ficou em atraso até o pagamento."
        )
    elif pago > 0:
        resultado.memoria.append(
            f"Saldo devedor: {formatar_moeda(total)} − {formatar_moeda(pago)} "
            f"= {formatar_moeda(saldo)}."
        )
    else:
        resultado.memoria.append(f"Saldo devedor: {formatar_moeda(saldo)}.")

    resultado.memoria.append(
        f"Dias em atraso: {dias_atraso} "
        f"(vencimento {vencimento:%d/%m/%Y}, referência {referencia:%d/%m/%Y})."
    )

    multa = ZERO
    if entrada.multa_pct and entrada.multa_pct > 0:
        multa = q2(base * entrada.multa_pct / 100)
        resultado.componentes.append(
            Componente(
                nome="Multa por atraso",
                valor=multa,
                formula=f"{formatar_percentual(entrada.multa_pct)} × {formatar_moeda(base)}",
            )
        )
        resultado.memoria.append(
            f"Multa: {formatar_percentual(entrada.multa_pct)} × {formatar_moeda(base)} "
            f"= {formatar_moeda(multa)}."
        )
    else:
        resultado.alertas.append(
            "A fatura não informa multa por atraso; nenhuma multa foi aplicada."
        )

    juros_total = ZERO

    if entrada.taxa_atraso_mes is not None and entrada.taxa_atraso_mes > 0:
        juros = _juros(base, entrada.taxa_atraso_mes, dias_atraso, entrada.juros_compostos)
        juros_total += juros
        resultado.componentes.append(
            Componente(
                nome="Juros e mora (taxa de atraso)",
                valor=juros,
                formula=_formula_juros(base, entrada.taxa_atraso_mes, dias_atraso, entrada.juros_compostos),
            )
        )
        resultado.memoria.append(
            f"Juros e mora: {_formula_juros(base, entrada.taxa_atraso_mes, dias_atraso, entrada.juros_compostos)} "
            f"= {formatar_moeda(juros)}."
        )
    else:
        if entrada.taxa_rotativo_mes is not None and entrada.taxa_rotativo_mes > 0:
            juros_rotativo = _juros(
                base, entrada.taxa_rotativo_mes, dias_atraso, entrada.juros_compostos
            )
            juros_total += juros_rotativo
            resultado.componentes.append(
                Componente(
                    nome="Juros do rotativo",
                    valor=juros_rotativo,
                    formula=_formula_juros(
                        base, entrada.taxa_rotativo_mes, dias_atraso, entrada.juros_compostos
                    ),
                )
            )
            resultado.memoria.append(
                f"Rotativo: {_formula_juros(base, entrada.taxa_rotativo_mes, dias_atraso, entrada.juros_compostos)} "
                f"= {formatar_moeda(juros_rotativo)}."
            )

        if entrada.taxa_mora_mes is not None and entrada.taxa_mora_mes > 0:
            mora = _juros(base, entrada.taxa_mora_mes, dias_atraso, compostos=False)
            juros_total += mora
            resultado.componentes.append(
                Componente(
                    nome="Juros de mora",
                    valor=mora,
                    formula=_formula_juros(base, entrada.taxa_mora_mes, dias_atraso, False),
                )
            )
            resultado.memoria.append(
                f"Mora: {_formula_juros(base, entrada.taxa_mora_mes, dias_atraso, False)} "
                f"= {formatar_moeda(mora)}."
            )

        if (
            (entrada.taxa_rotativo_mes is None or entrada.taxa_rotativo_mes <= 0)
            and (entrada.taxa_mora_mes is None or entrada.taxa_mora_mes <= 0)
        ):
            resultado.alertas.append(
                "A fatura não informa taxa de juros de atraso/rotativo. "
                "Informe a taxa para ver a estimativa."
            )

    total_encargos = q2(multa + juros_total)
    resultado.total_encargos = total_encargos
    resultado.total_atualizado = q2(saldo + total_encargos)

    resultado.memoria.append(
        f"Total de encargos: {formatar_moeda(multa)} (multa) + "
        f"{formatar_moeda(juros_total)} (juros) = {formatar_moeda(total_encargos)}."
    )
    if not quitada:
        resultado.memoria.append(
            f"Total atualizado: {formatar_moeda(saldo)} + "
            f"{formatar_moeda(total_encargos)} = {formatar_moeda(resultado.total_atualizado)}."
        )

    if juros_total > base:
        resultado.alertas.append(
            "Os juros estimados superam o valor original da dívida. Verifique o "
            "teto regulatório de 100% dos encargos e confirme os valores no banco."
        )

    return resultado


def _formula_juros(
    saldo: Decimal,
    taxa_mes: Decimal,
    dias: int,
    compostos: bool,
) -> str:
    if compostos:
        return (
            f"{formatar_moeda(saldo)} × [(1 + {formatar_percentual(taxa_mes)})"
            f"^({dias}/30) − 1]"
        )
    return (
        f"{formatar_moeda(saldo)} × {formatar_percentual(taxa_mes)} × "
        f"{dias}/30"
    )


def projetar(
    entrada: EntradaJuros,
    dias: tuple[int, ...] = (30, 60, 90),
) -> list[tuple[int, ResultadoJuros]]:
    """Projeta os encargos para daqui a N dias, mantendo o vencimento original."""
    projecoes = []
    for quantidade in dias:
        futura = EntradaJuros(
            valor_total=entrada.valor_total,
            data_vencimento=entrada.data_vencimento,
            hoje=entrada.hoje + timedelta(days=quantidade),
            valor_pago=entrada.valor_pago,
            data_pagamento=entrada.data_pagamento,
            taxa_rotativo_mes=entrada.taxa_rotativo_mes,
            taxa_atraso_mes=entrada.taxa_atraso_mes,
            taxa_mora_mes=entrada.taxa_mora_mes,
            multa_pct=entrada.multa_pct,
            juros_compostos=entrada.juros_compostos,
        )
        projecoes.append((quantidade, calcular(futura)))
    return projecoes
