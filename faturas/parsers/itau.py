"""Parser do Itaú — layout ainda não mapeado."""

from __future__ import annotations

from ..domain.tipos import FaturaExtraida
from .base import FalhaParsing, ParserFatura


class ItauParser(ParserFatura):
    banco = "itau"
    nome = "Itaú"
    versao = "0.0"
    palavras_chave = ("Itaú", "Itau Unibanco", "itaucard")

    def extrair(self, paginas: list[str]) -> FaturaExtraida:
        raise FalhaParsing(
            "O PDF do Itaú foi reconhecido, mas o layout ainda não foi mapeado. "
            "Envie uma fatura de exemplo (com texto selecionável) para implementarmos o parser."
        )
