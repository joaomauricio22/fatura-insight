"""Parser do Mercado Pago — layout ainda não mapeado."""

from __future__ import annotations

from ..domain.tipos import FaturaExtraida
from .base import FalhaParsing, ParserFatura


class MercadoPagoParser(ParserFatura):
    banco = "mercadopago"
    nome = "Mercado Pago"
    versao = "0.0"
    palavras_chave = ("Mercado Pago", "MercadoPago", "mercadopago")

    def extrair(self, paginas: list[str]) -> FaturaExtraida:
        raise FalhaParsing(
            "O PDF do Mercado Pago foi reconhecido, mas o layout ainda não foi mapeado. "
            "A fatura de exemplo está protegida por senha; informe a senha para "
            "analisarmos o documento e implementar o parser."
        )
