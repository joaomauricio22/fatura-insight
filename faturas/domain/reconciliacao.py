"""Conferência entre os lançamentos lidos e os totais impressos na fatura."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .tipos import FaturaExtraida
from .valores import formatar_moeda, q2

ZERO = Decimal("0")
TOLERANCIA = Decimal("0.05")


@dataclass
class ResultadoReconciliacao:
    ok: bool
    total_informado: Decimal | None
    total_calculado: Decimal
    diferenca: Decimal
    mensagens: list[str] = field(default_factory=list)
    secoes: list[str] = field(default_factory=list)


def reconciliar(fatura: FaturaExtraida, tolerancia: Decimal = TOLERANCIA) -> ResultadoReconciliacao:
    total_informado = fatura.valor_total
    saldo_anterior = fatura.saldo_anterior or ZERO
    calculado = q2(
        saldo_anterior + fatura.soma_nao_pagamentos() - fatura.soma_pagamentos()
    )
    diferenca = q2((total_informado or ZERO) - calculado)

    resultado = ResultadoReconciliacao(
        ok=False,
        total_informado=total_informado,
        total_calculado=calculado,
        diferenca=diferenca,
    )

    if total_informado is None:
        resultado.mensagens.append(
            "Não foi possível localizar o total da fatura no PDF."
        )
    elif abs(diferenca) <= tolerancia:
        resultado.ok = True
        resultado.mensagens.append(
            f"Conferido: lançamentos ({formatar_moeda(calculado)}) batem com o total "
            f"da fatura ({formatar_moeda(total_informado)})."
        )
    else:
        resultado.mensagens.append(
            f"Divergência de {formatar_moeda(diferenca)}: os lançamentos somam "
            f"{formatar_moeda(calculado)}, mas a fatura informa "
            f"{formatar_moeda(total_informado)}. Revise antes de confirmar."
        )

    if not fatura.lancamentos:
        resultado.mensagens.append("Nenhum lançamento foi reconhecido no PDF.")

    # Confere os subtotais de cada seção (portador ou "Pagamentos e Financiamentos").
    for secao in fatura.secoes:
        if secao.subtotal is None:
            continue
        soma = sum(
            (item.valor for item in fatura.lancamentos if item.secao == secao.nome),
            ZERO,
        )
        if abs(q2(secao.subtotal) - q2(soma)) > tolerancia:
            resultado.secoes.append(
                f"Seção “{secao.nome}”: subtotal impresso {formatar_moeda(secao.subtotal)}, "
                f"lançamentos somam {formatar_moeda(soma)}."
            )

    return resultado
