from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse

from faturas.models import Fatura, Lancamento, Pagamento

from .utils import cliente_logado


@pytest.mark.django_db(transaction=True)
def test_excluir_fatura_remove_registros_e_pdf(tmp_path, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        valor_total=Decimal("100.00"),
    )
    fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-teste"), save=True)
    caminho = fatura.arquivo.path
    Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra",
        valor=Decimal("100.00"),
    )
    Pagamento.objects.create(
        fatura=fatura,
        data=date(2026, 11, 20),
        valor=Decimal("20.00"),
    )

    cliente = cliente_logado()
    resposta = cliente.post(reverse("excluir_fatura", args=[fatura.pk]))

    assert resposta.status_code == 302
    assert resposta.url == reverse("importar")
    assert not Fatura.objects.filter(pk=fatura.pk).exists()
    assert not Lancamento.objects.exists()
    assert not Pagamento.objects.exists()
    assert not Path(caminho).exists()


@pytest.mark.django_db(transaction=True)
def test_excluir_fatura_remove_pdf_legado(tmp_path, settings, workspace):
    settings.BASE_DIR = tmp_path
    settings.MEDIA_ROOT = tmp_path / "privado"
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        arquivo="faturas/antigo.pdf",
    )
    antigo = tmp_path / "dados" / "media" / "faturas" / "antigo.pdf"
    antigo.parent.mkdir(parents=True)
    antigo.write_bytes(b"%PDF-antigo")

    cliente = cliente_logado()
    resposta = cliente.post(reverse("excluir_fatura", args=[fatura.pk]))

    assert resposta.status_code == 302
    assert not Fatura.objects.filter(pk=fatura.pk).exists()
    assert not antigo.exists()


@pytest.mark.django_db
def test_excluir_fatura_nao_aceita_get(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    resposta = client.get(reverse("excluir_fatura", args=[fatura.pk]))
    assert resposta.status_code == 405
    assert Fatura.objects.filter(pk=fatura.pk).exists()


@pytest.mark.django_db
def test_excluir_fatura_exige_csrf(workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    cliente = cliente_logado(enforce_csrf_checks=True)

    resposta = cliente.post(reverse("excluir_fatura", args=[fatura.pk]))

    assert resposta.status_code == 403
    assert Fatura.objects.filter(pk=fatura.pk).exists()


@pytest.mark.django_db
def test_importar_mostra_faturas_e_botao_remover(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        valor_total=Decimal("100.00"),
    )
    resposta = client.get(reverse("importar"))
    assert resposta.status_code == 200
    assert "Faturas importadas" in resposta.content.decode()
    assert reverse("excluir_fatura", args=[fatura.pk]).encode() in resposta.content
