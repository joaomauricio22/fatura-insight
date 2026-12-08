from datetime import date
from decimal import Decimal
import os
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from faturas.domain.reconciliacao import reconciliar
from faturas.models import SenhaBanco
from faturas.parsers import extrair
from faturas.services.importacao import importar_pdf
from faturas.services.senhas import obter_senha_banco

BASE = Path(__file__).resolve().parents[2] / "dados" / "exemplos"
PDF_2026 = BASE / "itau-2026-10.pdf"
PDF_2025 = BASE / "itau-2025-11.pdf"
SENHA = os.environ.get("ITAU_PDF_SENHA")

pytestmark = pytest.mark.skipif(
    not SENHA or not PDF_2026.exists(),
    reason="PDF do Itaú ou ITAU_PDF_SENHA não disponível.",
)


def test_parse_real_itau_2026():
    fatura, parser = extrair(PDF_2026, senha=SENHA)

    assert parser.banco == "itau"
    assert fatura.data_vencimento == date(2026, 11, 10)
    assert fatura.valor_total == Decimal("982.93")
    assert fatura.valor_minimo == Decimal("238.02")
    assert fatura.taxa_rotativo_mes == Decimal("15.99")
    assert fatura.taxa_mora_mes == Decimal("1.00")
    assert fatura.multa_pct == Decimal("2.00")
    assert len(fatura.lancamentos) == 8
    assert any(
        item.estabelecimento == "MERCADO MODESTO" for item in fatura.lancamentos
    )
    planeta = next(
        item for item in fatura.lancamentos if item.estabelecimento == "PLANET ANIMAL"
    )
    assert planeta.confianca == 0.8
    assert not any("DUQUE" in item.estabelecimento for item in fatura.lancamentos)

    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("982.93")
    assert resultado.secoes == []


@pytest.mark.skipif(not PDF_2025.exists(), reason="PDF do Itaú 2025 não disponível.")
def test_parse_real_itau_2025():
    fatura, _ = extrair(PDF_2025, senha=SENHA)

    assert fatura.data_vencimento == date(2025, 11, 10)
    assert fatura.valor_total == Decimal("1109.73")
    assert fatura.taxa_rotativo_mes == Decimal("15.60")
    assert len(fatura.lancamentos) == 31

    resultado = reconciliar(fatura)
    assert resultado.ok
    assert resultado.total_calculado == Decimal("1109.73")
    assert resultado.secoes == []


@pytest.mark.django_db
def test_importacao_real_salva_senha_criptografada(tmp_path, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    arquivo = SimpleUploadedFile(
        PDF_2026.name,
        PDF_2026.read_bytes(),
        content_type="application/pdf",
    )

    fatura = importar_pdf(arquivo, senha=SENHA, lembrar_senha=True, workspace=workspace)

    assert fatura.banco_detectado == "itau"
    assert fatura.reconciliado
    assert fatura.lancamentos.count() == 8
    assert fatura.secoes_impressas
    assert fatura.avisos_reconciliacao_secoes() == []
    assert obter_senha_banco(workspace, "itau") == SENHA
    registro = SenhaBanco.objects.get(workspace=workspace, banco="itau")
    assert bytes(registro.senha_criptografada) != SENHA.encode()
