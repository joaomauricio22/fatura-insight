"""Parsers de fatura por banco."""

from __future__ import annotations

from pathlib import Path

from ..domain.tipos import FaturaExtraida
from .base import ParserFatura, extrair_pdf
from .itau import ItauParser
from .mercadopago import MercadoPagoParser
from .nubank import NubankParser

PARSERS: list[type[ParserFatura]] = [
    NubankParser,
    MercadoPagoParser,
    ItauParser,
]


def extrair(caminho: str | Path, senha: str | None = None) -> tuple[FaturaExtraida, ParserFatura]:
    return extrair_pdf(caminho, senha=senha, parsers=PARSERS)


__all__ = [
    "PARSERS",
    "ItauParser",
    "MercadoPagoParser",
    "NubankParser",
    "extrair",
]
