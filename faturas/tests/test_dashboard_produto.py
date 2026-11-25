from datetime import date
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import reverse

from faturas.models import Cartao, Categoria, Fatura, Lancamento, Rateio


def _cliente():
    return Client(SERVER_NAME="localhost")


@pytest.mark.django_db
def test_dashboard_foca_no_mes_selecionado_e_mostra_evolucao(client):
    cartao = Cartao.objects.create(nome="Itaú", banco="itau")
    categoria = Categoria.objects.get(nome="Mercado")
    outubro = Fatura.objects.create(
        competencia="2026-10",
        banco_detectado="itau",
        cartao=cartao,
        valor_total=Decimal("200.00"),
        status="confirmada",
    )
    novembro = Fatura.objects.create(
        competencia="2026-11",
        banco_detectado="itau",
        cartao=cartao,
        valor_total=Decimal("300.00"),
        status="confirmada",
    )
    for fatura, valor, nome in (
        (outubro, Decimal("200.00"), "Compra outubro"),
        (novembro, Decimal("300.00"), "Compra novembro"),
    ):
        lancamento = Lancamento.objects.create(
            fatura=fatura,
            data=date(2026, int(fatura.competencia[-2:]), 10),
            estabelecimento=nome,
            valor=valor,
        )
        Rateio.objects.create(
            lancamento=lancamento,
            valor=valor,
            categoria=categoria,
        )

    resposta = client.get(reverse("dashboard"))
    assert resposta.context["mes_selecionado"] == "2026-11"
    assert resposta.context["total_gastos"] == Decimal("300.00")
    assert resposta.context["variacao"] == 50.0
    assert len(resposta.context["tendencia"]) == 6
    assert resposta.context["tendencia"][-1]["total"] == Decimal("300.00")
    assert resposta.context["tendencia"][-2]["total"] == Decimal("200.00")
    conteudo = resposta.content.decode()
    assert "Compra novembro" in conteudo
    assert "Compra outubro" not in conteudo

    resposta = client.get(reverse("dashboard"), {"mes": "2026-10"})
    assert resposta.context["mes_selecionado"] == "2026-10"
    assert resposta.context["total_gastos"] == Decimal("200.00")


@pytest.mark.django_db
def test_dashboard_sem_faturas_mostra_onboarding(client):
    resposta = client.get(reverse("dashboard"))
    assert resposta.status_code == 200
    conteudo = resposta.content.decode()
    assert "Sua fatura, sem surpresas." in conteudo
    assert "Importar primeira fatura" in conteudo
    assert "Tudo fica salvo apenas neste computador" in conteudo


@pytest.mark.django_db
def test_filtro_de_competencia_nos_lancamentos(client):
    cartao = Cartao.objects.create(nome="Itaú", banco="itau")
    for competencia, nome in (
        ("2026-10", "Compra outubro"),
        ("2026-11", "Compra novembro"),
    ):
        fatura = Fatura.objects.create(
            competencia=competencia,
            banco_detectado="itau",
            cartao=cartao,
        )
        Lancamento.objects.create(
            fatura=fatura,
            estabelecimento=nome,
            valor=Decimal("10.00"),
        )

    resposta = client.get(reverse("lancamentos"), {"competencia": "2026-10"})
    conteudo = resposta.content.decode()
    assert "Compra outubro" in conteudo
    assert "Compra novembro" not in conteudo

    resposta = client.get(reverse("lancamentos"), {"competencia": "invalida"})
    assert "Filtro inválido" in resposta.content.decode()


@pytest.mark.django_db
def test_revisao_exibe_pdf_lado_a_lado_e_download_inline(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    fatura = Fatura.objects.create(
        competencia="2026-11",
        banco_detectado="itau",
        valor_total=Decimal("100.00"),
    )
    fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-teste"), save=True)
    cliente = _cliente()

    resposta = cliente.get(
        reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo]),
        {"inline": "1"},
    )
    assert resposta.status_code == 200
    assert resposta["Content-Disposition"].startswith("inline")

    resposta = cliente.get(reverse("revisar_fatura", args=[fatura.pk]))
    conteudo = resposta.content.decode()
    assert resposta.status_code == 200
    assert "review-layout" in conteudo
    assert '<object data="' in conteudo
    assert "?inline=1" in conteudo
