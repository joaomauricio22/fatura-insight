from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from faturas.domain.reconciliacao import reconciliar
from faturas.parsers import extrair
from faturas.services.importacao import FaturaDuplicada, importar_pdf

PDF = Path(__file__).resolve().parents[2] / "dados" / "exemplos" / "nubank-2026-11.pdf"

pytestmark = pytest.mark.skipif(
    not PDF.exists(), reason="PDF de exemplo do Nubank não está disponível."
)


def test_parse_do_pdf_real():
    fatura, parser = extrair(PDF)

    assert parser.banco == "nubank"
    assert fatura.data_vencimento == date(2026, 11, 23)
    assert fatura.valor_total == Decimal("1212.40")
    assert fatura.valor_minimo == Decimal("266.81")
    assert fatura.saldo_anterior == Decimal("447.88")
    assert fatura.taxa_rotativo_mes == Decimal("16.1")
    assert fatura.taxa_atraso_mes == Decimal("17.1")
    assert fatura.multa_pct == Decimal("2")

    assert len(fatura.lancamentos) == 14
    assert len([item for item in fatura.lancamentos if item.tipo != "pagamento"]) == 13

    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("1212.40")


@pytest.mark.django_db
def test_importacao_do_pdf_real(tmp_path, workspace):
    with override_settings(MEDIA_ROOT=tmp_path):
        arquivo = SimpleUploadedFile(
            "nubank.pdf", PDF.read_bytes(), content_type="application/pdf"
        )
        fatura = importar_pdf(arquivo, workspace=workspace)

        assert fatura.pk is not None
        assert fatura.banco_detectado == "nubank"
        assert fatura.valor_total == Decimal("1212.40")
        assert fatura.lancamentos.count() == 14
        assert fatura.reconciliado
        assert fatura.arquivo.name.startswith("faturas/")


@pytest.mark.django_db
def test_importacao_duplicada_e_bloqueada(tmp_path, workspace):
    with override_settings(MEDIA_ROOT=tmp_path):
        conteudo = PDF.read_bytes()
        importar_pdf(SimpleUploadedFile("nubank.pdf", conteudo), workspace=workspace)
        with pytest.raises(FaturaDuplicada):
            importar_pdf(SimpleUploadedFile("nubank-copia.pdf", conteudo), workspace=workspace)
