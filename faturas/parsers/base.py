"""Base para leitura de faturas em PDF e seleção do parser por banco."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import pdfplumber

from ..domain.tipos import FaturaExtraida


class ErroImportacao(Exception):
    """Erro esperado durante a importação, com mensagem para o usuário."""


class PdfProtegido(ErroImportacao):
    pass


class BancoNaoSuportado(ErroImportacao):
    pass


class FalhaParsing(ErroImportacao):
    pass


class ParserFatura(ABC):
    banco: str = ""
    nome: str = ""
    versao: str = "1.0"
    palavras_chave: tuple[str, ...] = ()

    @classmethod
    def pontuar_deteccao(cls, texto: str) -> int:
        minusculo = texto.lower()
        return sum(1 for palavra in cls.palavras_chave if palavra.lower() in minusculo)

    @abstractmethod
    def extrair(self, paginas: list[str]) -> FaturaExtraida:
        """Recebe o texto de cada página e devolve a fatura normalizada."""

    def __str__(self) -> str:
        return f"{self.nome} v{self.versao}"


def extrair_texto_pdf(caminho: str | Path, senha: str | None = None) -> list[str]:
    try:
        with pdfplumber.open(caminho, password=senha or "") as pdf:
            return [(pagina.extract_text() or "") for pagina in pdf.pages]
    except Exception as exc:  # pdfminer levanta exceções variadas
        mensagem = str(exc)
        if "password" in mensagem.lower():
            if senha:
                raise PdfProtegido(
                    "A senha informada não abriu o PDF. Confira e tente novamente."
                ) from exc
            raise PdfProtegido(
                "Este PDF está protegido por senha. Informe a senha para importar a fatura."
            ) from exc
        raise FalhaParsing(f"Não foi possível abrir o PDF: {mensagem}") from exc


def detectar_parser(
    paginas: list[str],
    parsers: list[type[ParserFatura]],
) -> type[ParserFatura]:
    texto = "\n".join(paginas[:3])
    melhor: type[ParserFatura] | None = None
    melhor_pontuacao = 0
    for parser in parsers:
        pontuacao = parser.pontuar_deteccao(texto)
        if pontuacao > melhor_pontuacao:
            melhor = parser
            melhor_pontuacao = pontuacao
    if melhor is None:
        raise BancoNaoSuportado(
            "Não reconheci o banco deste PDF. Por enquanto há suporte a Nubank; "
            "Mercado Pago e Itaú estão em desenvolvimento."
        )
    return melhor


def extrair_pdf(
    caminho: str | Path,
    senha: str | None,
    parsers: list[type[ParserFatura]],
) -> tuple[FaturaExtraida, ParserFatura]:
    paginas = extrair_texto_pdf(caminho, senha=senha)
    if not any(pagina.strip() for pagina in paginas):
        raise FalhaParsing(
            "O PDF não tem texto selecionável (parece ser digitalizado). "
            "Será necessário OCR, que ainda não está disponível."
        )

    parser_cls = detectar_parser(paginas, parsers)
    parser = parser_cls()
    try:
        fatura = parser.extrair(paginas)
    except ErroImportacao:
        raise
    except Exception as exc:
        raise FalhaParsing(
            f"O layout deste PDF não pôde ser interpretado pelo parser {parser.nome}: {exc}"
        ) from exc

    fatura.banco = parser.banco
    return fatura, parser
