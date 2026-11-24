"""Estruturas normalizadas produzidas pelos parsers de fatura."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass
class LancamentoExtraido:
    """Um lançamento lido do PDF, antes de virar registro no banco."""

    descricao: str
    valor: Decimal
    data: date | None = None
    estabelecimento: str = ""
    tipo: str = "compra"
    final_cartao: str | None = None
    portador: str | None = None
    parcela_numero: int | None = None
    parcela_total: int | None = None
    moeda: str = "BRL"
    valor_original: Decimal | None = None
    cotacao: Decimal | None = None
    confianca: float = 1.0
    origem: str = ""
    secao: str | None = None


@dataclass
class SecaoExtraida:
    """Seção da fatura (ex.: portador do cartão ou ``Pagamentos e Financiamentos``)."""

    nome: str
    subtotal: Decimal | None = None
    portador: str | None = None


@dataclass
class FaturaExtraida:
    """Resultado da leitura de uma fatura, independente do banco."""

    banco: str
    bandeira: str | None = None
    titular: str | None = None
    competencia: str | None = None

    data_emissao: date | None = None
    data_fechamento: date | None = None
    periodo_inicio: date | None = None
    periodo_fim: date | None = None
    data_vencimento: date | None = None

    valor_total: Decimal | None = None
    valor_minimo: Decimal | None = None
    saldo_anterior: Decimal | None = None
    total_compras: Decimal | None = None
    total_iof: Decimal | None = None

    limite_total: Decimal | None = None
    limite_utilizado: Decimal | None = None
    limite_disponivel: Decimal | None = None

    taxa_rotativo_mes: Decimal | None = None
    taxa_atraso_mes: Decimal | None = None
    taxa_mora_mes: Decimal | None = None
    taxa_parcelamento_mes: Decimal | None = None
    multa_pct: Decimal | None = None
    cet_rotativo_ano: Decimal | None = None
    cet_atraso_ano: Decimal | None = None

    lancamentos: list[LancamentoExtraido] = field(default_factory=list)
    secoes: list[SecaoExtraida] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    confianca: float = 1.0

    def soma_nao_pagamentos(self) -> Decimal:
        return sum(
            (item.valor for item in self.lancamentos if item.tipo != "pagamento"),
            Decimal("0"),
        )

    def soma_pagamentos(self) -> Decimal:
        return sum(
            (-item.valor for item in self.lancamentos if item.tipo == "pagamento"),
            Decimal("0"),
        )
