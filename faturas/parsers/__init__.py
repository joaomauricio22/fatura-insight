"""Parsers de fatura por banco."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..domain.tipos import FaturaExtraida
from .base import ParserFatura, extrair_pdf
from .itau import ItauParser
from .nubank import NubankParser

PARSERS: list[type[ParserFatura]] = [
    NubankParser,
    ItauParser,
]


def extrair(
    caminho: str | Path,
    senha: str | None = None,
    on_banco_detectado: Callable[[str], None] | None = None,
) -> tuple[FaturaExtraida, ParserFatura]:
    return extrair_pdf(
        caminho,
        senha=senha,
        parsers=PARSERS,
        on_banco_detectado=on_banco_detectado,
    )


__all__ = [
    "PARSERS",
    "ItauParser",
    "NubankParser",
    "extrair",
]
