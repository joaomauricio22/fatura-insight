from datetime import date
from decimal import Decimal

from faturas.domain.valores import (
    cores_barra,
    contraste_cores,
    formatar_moeda,
    inferir_ano,
    misturar_cor,
    parse_data_extenso,
    parse_moeda,
    parse_percentual,
)


def test_parse_moeda_formatos_brasileiros():
    assert parse_moeda("R$ 1.212,40") == Decimal("1212.40")
    assert parse_moeda("R$ 0,00") == Decimal("0.00")
    assert parse_moeda("−R$ 447,88") == Decimal("-447.88")
    assert parse_moeda("(1.234,56)") == Decimal("-1234.56")


def test_parse_moeda_formatos_internacionais():
    assert parse_moeda("1,234.56") == Decimal("1234.56")
    assert parse_moeda("10.00") == Decimal("10.00")
    assert parse_moeda("5.63") == Decimal("5.63")


def test_parse_moeda_milhar_sem_decimal():
    assert parse_moeda("1.234") == Decimal("1234.00")


def test_parse_moeda_invalido():
    assert parse_moeda("") is None
    assert parse_moeda(None) is None
    assert parse_moeda("abc") is None


def test_parse_percentual():
    assert parse_percentual("16,1") == Decimal("16.1")
    assert parse_percentual("2") == Decimal("2")


def test_parse_data_extenso():
    assert parse_data_extenso("23 NOV 2026") == date(2026, 11, 23)
    assert parse_data_extenso("03 JAN 2026") == date(2026, 1, 3)
    assert parse_data_extenso("texto sem data") is None


def test_inferir_ano_dentro_do_periodo():
    inicio = date(2026, 12, 15)
    fim = date(2027, 1, 15)
    assert inferir_ano(20, 12, inicio, fim) == 2026
    assert inferir_ano(3, 1, inicio, fim) == 2027


def test_formatar_moeda():
    assert formatar_moeda(Decimal("1212.4")) == "R$ 1.212,40"
    assert formatar_moeda(Decimal("-447.88")) == "-R$ 447,88"
    assert formatar_moeda(None) == "—"


def test_misturar_cor():
    assert misturar_cor("#2563eb", 1) == "#2563eb"
    assert misturar_cor("#2563eb", 0) == "#ffffff"
    assert misturar_cor("inválida", 1) == "#475569"


def test_cores_barra_intensidade_proporcional():
    inicio_baixo, fim_baixo = cores_barra("#2563eb", 0)
    inicio_alto, fim_alto = cores_barra("#2563eb", 100)

    assert inicio_baixo != fim_baixo
    assert inicio_alto != fim_alto
    assert fim_alto == "#2563eb"
    assert fim_baixo != fim_alto
    assert cores_barra("#ffffff", 100)[1] != "#ffffff"
    assert contraste_cores(cores_barra("#cccccc", 0)[0], "#eef2f7") >= 3.0
    assert contraste_cores(cores_barra("#ffffff", 0)[0], "#eef2f7") >= 3.0
