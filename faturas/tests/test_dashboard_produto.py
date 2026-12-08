from datetime import date
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse

from faturas.models import Cartao, Categoria, Fatura, Lancamento, Pessoa, Rateio

from .utils import cliente_logado


def _cliente():
    return cliente_logado()


@pytest.mark.django_db
def test_dashboard_foca_no_mes_selecionado_e_mostra_evolucao(client, workspace):
    cartao = Cartao.objects.create(workspace=workspace, nome="Itaú", banco="itau")
    categoria = Categoria.objects.get(workspace=workspace, nome="Mercado")
    outubro = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-10",
        banco_detectado="itau",
        cartao=cartao,
        valor_total=Decimal("200.00"),
        status="confirmada",
    )
    novembro = Fatura.objects.create(
        workspace=workspace,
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
        Rateio.objects.update_or_create(
            lancamento=lancamento,
            defaults={"valor": valor, "categoria": categoria},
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
def test_filtro_de_competencia_nos_lancamentos(client, workspace):
    cartao = Cartao.objects.create(workspace=workspace, nome="Itaú", banco="itau")
    for competencia, nome in (
        ("2026-10", "Compra outubro"),
        ("2026-11", "Compra novembro"),
    ):
        fatura = Fatura.objects.create(
            workspace=workspace,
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
def test_primeiro_mes_sem_base_mostra_sem_comparacao(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )
    Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra",
        valor=Decimal("100.00"),
    )

    resposta = client.get(reverse("dashboard"))
    assert resposta.context["sem_comparacao"] is True
    assert resposta.context["variacao"] is None
    assert "Sem base" in resposta.content.decode()


@pytest.mark.django_db
def test_fatura_confirmada_sem_competencia_orienta_usuario(client, workspace):
    Fatura.objects.create(
        workspace=workspace,
        competencia="",
        banco_detectado="itau",
        status="confirmada",
    )
    resposta = client.get(reverse("dashboard"))
    assert resposta.context["sem_confirmadas"] is False
    assert resposta.context["sem_competencia"] is True
    assert "Fatura confirmada sem competência" in resposta.content.decode()


@pytest.mark.django_db
def test_qualquer_fatura_confirmada_sem_competencia_mostra_alerta(client, workspace):
    Fatura.objects.create(
        workspace=workspace,
        competencia="2026-10",
        banco_detectado="itau",
        status="confirmada",
    )
    Fatura.objects.create(
        workspace=workspace,
        competencia="",
        banco_detectado="itau",
        status="confirmada",
    )
    resposta = client.get(reverse("dashboard"))
    assert resposta.context["sem_competencia"] is True
    assert "Fatura confirmada sem competência" in resposta.content.decode()


@pytest.mark.django_db
def test_alerta_de_atraso_nao_fica_limitado_a_doze_faturas(client, workspace):
    cartao = Cartao.objects.create(workspace=workspace, nome="Itaú", banco="itau")
    antiga = None
    for indice in range(13):
        ano, mes = (2025, 1) if indice == 0 else (2026, 12)
        fatura = Fatura.objects.create(
            workspace=workspace,
            competencia=f"{ano}-{mes:02d}",
            banco_detectado="itau",
            cartao=cartao,
            data_vencimento=date(ano, mes, 10),
            valor_total=Decimal("100.00"),
            status="confirmada",
        )
        if indice == 0:
            antiga = fatura

    resposta = client.get(reverse("dashboard"))
    assert antiga in resposta.context["em_atraso"]


@pytest.mark.django_db
def test_resumo_recente_mostra_todos_os_rateios(client, workspace):
    pessoa_a = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    pessoa_b = Pessoa.objects.create(workspace=workspace, nome="Maria", cor="#db2777")
    categoria_a = Categoria.objects.get(workspace=workspace, nome="Mercado")
    categoria_b = Categoria.objects.get(workspace=workspace, nome="Lazer")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra dividida",
        valor=Decimal("30.00"),
    )
    Rateio.objects.update_or_create(
        lancamento=lancamento,
        defaults={
            "valor": Decimal("10.00"),
            "categoria": categoria_a,
            "pessoa": pessoa_a,
        },
    )
    Rateio.objects.create(
        lancamento=lancamento,
        valor=Decimal("20.00"),
        categoria=categoria_b,
        pessoa=pessoa_b,
    )

    resposta = client.get(reverse("dashboard"))
    conteudo = resposta.content.decode()
    assert "Dividido em 2 parcelas" in conteudo
    assert categoria_a.nome in conteudo
    assert categoria_b.nome in conteudo
    assert pessoa_a.nome in conteudo
    assert pessoa_b.nome in conteudo
    assert "R$ 10,00" in conteudo
    assert "R$ 20,00" in conteudo


@pytest.mark.django_db
def test_resumo_recente_mostra_parcelas_sem_classificacao(client, workspace):
    pessoa = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    categoria = Categoria.objects.get(workspace=workspace, nome="Mercado")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra parcialmente classificada",
        valor=Decimal("30.00"),
    )
    Rateio.objects.update_or_create(
        lancamento=lancamento,
        defaults={
            "valor": Decimal("10.00"),
            "categoria": categoria,
            "pessoa": pessoa,
        },
    )
    Rateio.objects.create(
        lancamento=lancamento,
        valor=Decimal("20.00"),
    )

    conteudo = client.get(reverse("dashboard")).content.decode()
    assert "Sem categoria" in conteudo
    assert "Sem pessoa" in conteudo
    assert "R$ 20,00" in conteudo


@pytest.mark.django_db
def test_dashboard_ignora_competencia_invalida_existente(client, workspace):
    Fatura.objects.create(
        workspace=workspace,
        competencia="invalida",
        banco_detectado="itau",
        status="confirmada",
    )
    resposta = client.get(reverse("dashboard"))
    assert resposta.status_code == 200
    assert "invalida" not in resposta.context["meses_disponiveis"]


@pytest.mark.django_db
def test_revisao_exibe_pdf_lado_a_lado_e_download_inline(tmp_path, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    fatura = Fatura.objects.create(
        workspace=workspace,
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
    assert resposta["X-Frame-Options"] == "SAMEORIGIN"

    resposta = cliente.get(reverse("revisar_fatura", args=[fatura.pk]))
    conteudo = resposta.content.decode()
    assert resposta.status_code == 200
    assert "review-layout" in conteudo
    assert '<object data="' in conteudo
    assert "?inline=1" in conteudo
