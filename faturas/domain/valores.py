"""Utilitários de leitura de valores e datas em documentos brasileiros."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MESES = {
    "JAN": 1,
    "FEV": 2,
    "MAR": 3,
    "ABR": 4,
    "MAI": 5,
    "JUN": 6,
    "JUL": 7,
    "AGO": 8,
    "SET": 9,
    "OUT": 10,
    "NOV": 11,
    "DEZ": 12,
}

MESES_NOME = {
    1: "janeiro",
    2: "fevereiro",
    3: "março",
    4: "abril",
    5: "maio",
    6: "junho",
    7: "julho",
    8: "agosto",
    9: "setembro",
    10: "outubro",
    11: "novembro",
    12: "dezembro",
}

_CENTAVOS = Decimal("0.01")


def q2(valor: Decimal | int | float | str) -> Decimal:
    """Arredonda para centavos (meio para cima, como as instituições financeiras)."""
    return Decimal(valor).quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def parse_moeda(texto: str | None) -> Decimal | None:
    """Converte valores monetários nos formatos ``1.234,56`` e ``1,234.56``.

    Aceita símbolo de moeda, espaços, sinal de menos tipográfico (U+2212)
    e parênteses para negativos.
    """
    if texto is None:
        return None

    bruto = str(texto).strip()
    if not bruto:
        return None

    bruto = (
        bruto.replace("\u00a0", " ")
        .replace("R$", "")
        .replace("r$", "")
        .replace("−", "-")
        .replace("–", "-")
        .replace("—", "-")
    )

    negativo = False
    bruto = bruto.strip()
    if bruto.startswith("(") and bruto.endswith(")"):
        negativo = True
        bruto = bruto[1:-1]
    bruto = bruto.strip()
    if bruto.startswith("-"):
        negativo = True
        bruto = bruto[1:]

    limpo = re.sub(r"[^0-9.,]", "", bruto)
    if not limpo:
        return None

    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            # 1.234,56 (pt-BR)
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            # 1,234.56 (en-US)
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif limpo.count(".") == 1:
        inteiro, decimal = limpo.split(".")
        # "1.234" costuma ser milhar no Brasil; "10.00" é decimal.
        if len(decimal) == 3 and inteiro not in ("", "0"):
            limpo = inteiro + decimal

    try:
        valor = Decimal(limpo)
    except InvalidOperation:
        return None

    if negativo:
        valor = -valor
    return valor.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def parse_percentual(texto: str | None) -> Decimal | None:
    """Converte ``16,1`` em ``Decimal('16.1')`` sem arredondar para centavos."""
    if texto is None:
        return None
    limpo = re.sub(r"[^0-9,.\-]", "", str(texto))
    if not limpo:
        return None
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return Decimal(limpo)
    except InvalidOperation:
        return None


def parse_data_extenso(texto: str | None) -> date | None:
    """Converte ``23 NOV 2026`` (ou ``23 NOV``) em ``date``."""
    if not texto:
        return None
    achado = re.search(r"(\d{1,2})\s+([A-Za-z]{3})\.?\s*(\d{2,4})?", texto)
    if not achado:
        return None
    dia = int(achado.group(1))
    mes = MESES.get(achado.group(2).upper()[:3])
    if not mes:
        return None
    ano_txt = achado.group(3)
    ano = int(ano_txt) if ano_txt else date.today().year
    if ano < 100:
        ano += 2000
    try:
        return date(ano, mes, dia)
    except ValueError:
        return None


def inferir_ano(
    dia: int,
    mes: int,
    inicio: date | None,
    fim: date | None,
) -> int:
    """Escolhe o ano provável de uma data sem ano (ex.: ``15 OUT``) dentro do período."""
    if fim is None:
        return date.today().year
    candidatos = [fim.year, fim.year - 1, fim.year + 1]
    if inicio is not None:
        for ano in candidatos:
            try:
                candidato = date(ano, mes, dia)
            except ValueError:
                continue
            if inicio <= candidato <= fim:
                return ano
    return fim.year


def formatar_moeda(valor: Decimal | float | int | None) -> str:
    """Formata ``Decimal('1212.4')`` como ``R$ 1.212,40``."""
    if valor is None:
        return "—"
    texto = f"{Decimal(valor):,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    if texto.startswith("-"):
        return "-R$ " + texto[1:]
    return "R$ " + texto


def formatar_percentual(valor: Decimal | float | int | None, casas: int = 2) -> str:
    if valor is None:
        return "—"
    texto = f"{Decimal(valor):.{casas}f}".replace(".", ",")
    return texto + "%"


def misturar_cor(cor_hex: str, intensidade: float) -> str:
    """Mistura uma cor hex com branco. ``intensidade`` 1 mantém a cor original."""
    cor = cor_hex.strip().lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", cor):
        cor = "#475569"
    intensidade = max(0.0, min(1.0, float(intensidade)))
    vermelho = int(cor[1:3], 16)
    verde = int(cor[3:5], 16)
    azul = int(cor[5:7], 16)

    def misturar(canal: int) -> int:
        return round(canal * intensidade + 255 * (1 - intensidade))

    return f"#{misturar(vermelho):02x}{misturar(verde):02x}{misturar(azul):02x}"


def _luminancia_relativa(cor_hex: str) -> float:
    cor = misturar_cor(cor_hex, 1)

    def canal(valor: int) -> float:
        s = valor / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    vermelho = canal(int(cor[1:3], 16))
    verde = canal(int(cor[3:5], 16))
    azul = canal(int(cor[5:7], 16))
    return 0.2126 * vermelho + 0.7152 * verde + 0.0722 * azul


def contraste_cores(cor_a: str, cor_b: str) -> float:
    """Contraste WCAG entre duas cores hexadecimais."""
    luminancia_a = _luminancia_relativa(cor_a)
    luminancia_b = _luminancia_relativa(cor_b)
    maior = max(luminancia_a, luminancia_b)
    menor = min(luminancia_a, luminancia_b)
    return (maior + 0.05) / (menor + 0.05)


def _escurecer_cor(cor_hex: str, fator: float = 0.90) -> str:
    cor = misturar_cor(cor_hex, 1)
    canais = [int(cor[indice : indice + 2], 16) for indice in (1, 3, 5)]
    return "#" + "".join(f"{int(canal * fator):02x}" for canal in canais)


def cores_barra(cor_hex: str, percentual: float) -> tuple[str, str]:
    """Devolve tons claros/fortes com contraste mínimo sobre a trilha."""
    base = misturar_cor(cor_hex, 1)
    trilha = "#eef2f7"
    proporcao = max(0.0, min(100.0, float(percentual))) / 100

    for _ in range(48):
        intensidade_fim = 0.55 + 0.45 * proporcao
        fim = misturar_cor(base, intensidade_fim)
        if contraste_cores(fim, trilha) < 3.0:
            base = _escurecer_cor(base)
            continue

        max_inicio = max(0.21, intensidade_fim - 0.05)
        intensidade_inicio = min(0.20 + 0.20 * proporcao, max_inicio)
        inicio = misturar_cor(base, intensidade_inicio)
        while (
            contraste_cores(inicio, trilha) < 3.0
            and intensidade_inicio < max_inicio
        ):
            intensidade_inicio = min(max_inicio, intensidade_inicio + 0.05)
            inicio = misturar_cor(base, intensidade_inicio)
        if contraste_cores(inicio, trilha) >= 3.0:
            return inicio, fim
        base = _escurecer_cor(base)

    return inicio, fim
