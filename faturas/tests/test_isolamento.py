"""Testes de isolamento entre workspaces.

Garantem que um usuário não acessa, edita ou exclui dados de outro workspace,
mesmo conhecendo os IDs.
"""

from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from faturas import views
from faturas.models import Cartao, Categoria, Fatura, Lancamento, Pagamento, Pessoa, Rateio, Regra

from .utils import cliente_logado


@pytest.mark.django_db
def test_dashboard_nao_mostra_faturas_de_outro_workspace(client, workspace, outro_workspace):
    Fatura.objects.create(
        workspace=outro_workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )

    resposta = client.get(reverse("dashboard"))
    assert resposta.context["total_faturas"] == 0
    assert resposta.context["sem_faturas"] is True


@pytest.mark.django_db
def test_fatura_de_outro_workspace_retorna_404(client, workspace, outro_workspace):
    fatura = Fatura.objects.create(
        workspace=outro_workspace, competencia="2026-11", banco_detectado="itau"
    )

    assert client.get(reverse("fatura_detalhe", args=[fatura.pk])).status_code == 404
    assert client.get(reverse("revisar_fatura", args=[fatura.pk])).status_code == 404


@pytest.mark.django_db
def test_download_de_pdf_de_outro_workspace_retorna_404(tmp_path, settings, client, workspace, outro_workspace):
    settings.MEDIA_ROOT = tmp_path
    fatura = Fatura.objects.create(
        workspace=outro_workspace, competencia="2026-11", banco_detectado="itau"
    )
    fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-outro"), save=True)

    resposta = client.get(
        reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo])
    )
    assert resposta.status_code == 404


@pytest.mark.django_db
def test_acoes_de_escrita_em_fatura_de_outro_workspace_retornam_404(
    client, workspace, outro_workspace
):
    fatura = Fatura.objects.create(
        workspace=outro_workspace,
        competencia="2026-11",
        banco_detectado="itau",
        data_vencimento="2026-11-23",
        status="revisao",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura, estabelecimento="Compra", valor=Decimal("10.00")
    )
    rateio = lancamento.rateios.get()
    pagamento = Pagamento.objects.create(
        fatura=fatura, data="2026-11-20", valor=Decimal("10.00")
    )

    assert client.post(reverse("excluir_fatura", args=[fatura.pk])).status_code == 404
    assert client.post(reverse("reabrir_fatura", args=[fatura.pk])).status_code == 404
    assert (
        client.post(
            reverse("registrar_pagamento", args=[fatura.pk]),
            {"data": "2026-11-20", "valor": "10.00"},
        ).status_code
        == 404
    )
    assert client.post(reverse("excluir_pagamento", args=[pagamento.pk])).status_code == 404
    assert (
        client.post(
            reverse("categorizar_lancamento", args=[lancamento.pk]),
            {"categoria": "", "pessoa": ""},
        ).status_code
        == 404
    )
    assert (
        client.post(
            reverse("categorizar_rateio", args=[rateio.pk]),
            {"categoria": "", "pessoa": ""},
        ).status_code
        == 404
    )

    fatura.refresh_from_db()
    assert fatura.status == "revisao"


@pytest.mark.django_db
def test_cadastros_de_outro_workspace_retornam_404(client, workspace, outro_workspace):
    pessoa = Pessoa.objects.create(workspace=outro_workspace, nome="João")
    categoria = Categoria.objects.create(workspace=outro_workspace, nome="Viagem")
    cartao = Cartao.objects.create(workspace=outro_workspace, nome="Itaú", banco="itau")
    regra = Regra.objects.create(workspace=outro_workspace, padrao="X")

    assert client.get(reverse("editar_pessoa", args=[pessoa.pk])).status_code == 404
    assert client.post(reverse("excluir_pessoa", args=[pessoa.pk])).status_code == 404
    assert client.post(reverse("excluir_categoria", args=[categoria.pk])).status_code == 404
    assert client.post(reverse("excluir_regra", args=[regra.pk])).status_code == 404

    # Nada foi alterado nem excluído.
    assert Pessoa.objects.filter(pk=pessoa.pk).exists()
    assert Categoria.objects.filter(pk=categoria.pk).exists()
    assert Regra.objects.filter(pk=regra.pk).exists()
    assert Cartao.objects.filter(pk=cartao.pk).exists()


@pytest.mark.django_db
def test_categorizacao_nao_aceita_categoria_de_outro_workspace(
    client, workspace, outro_workspace
):
    categoria = Categoria.objects.create(workspace=outro_workspace, nome="Viagem")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="revisao",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura, estabelecimento="Compra", valor=Decimal("10.00")
    )
    rateio = lancamento.rateios.get()

    resposta = client.post(
        reverse("categorizar_lancamento", args=[lancamento.pk]),
        {"categoria": categoria.pk, "pessoa": ""},
    )
    assert resposta.status_code == 302
    rateio.refresh_from_db()
    assert rateio.categoria_id is None


@pytest.mark.django_db
def test_mesmo_hash_em_workspaces_diferentes_e_permitido(workspace, outro_workspace):
    Fatura.objects.create(workspace=workspace, competencia="2026-11", hash_sha256="abc123")
    Fatura.objects.create(
        workspace=outro_workspace, competencia="2026-11", hash_sha256="abc123"
    )

    with transaction.atomic():
        with pytest.raises(IntegrityError):
            Fatura.objects.create(
                workspace=workspace, competencia="2026-12", hash_sha256="abc123"
            )


@pytest.mark.django_db
def test_nomes_iguais_em_workspaces_diferentes_sao_permitidos(workspace, outro_workspace):
    Pessoa.objects.create(workspace=workspace, nome="João")
    Pessoa.objects.create(workspace=outro_workspace, nome="João")

    with transaction.atomic():
        with pytest.raises(IntegrityError):
            Pessoa.objects.create(workspace=workspace, nome="João")


@pytest.mark.django_db
def test_tentativas_de_senha_sao_isoladas_por_workspace(workspace, outro_workspace):
    hash_arquivo = "c" * 64
    for _ in range(views.MAX_TENTATIVAS_SENHA):
        views._reservar_tentativa_hash(workspace, hash_arquivo)
    views._marcar_cooldown_hash(workspace, hash_arquivo)

    # Outro workspace não é bloqueado pelo cooldown do primeiro.
    assert views._reservar_tentativa_hash(outro_workspace, hash_arquivo) == (1, False)


@pytest.mark.django_db
def test_senha_salva_de_um_workspace_nao_vaza_para_outro(workspace, outro_workspace):
    from faturas.services.senhas import salvar_senha_banco, obter_senha_banco

    salvar_senha_banco(workspace, "itau", "senha-de-a")
    assert obter_senha_banco(outro_workspace, "itau") is None


@pytest.mark.django_db
def test_exclusao_de_workspace_cascateia(workspace, outro_usuario, outro_workspace):
    cartao = Cartao.objects.create(workspace=outro_workspace, nome="Itaú", banco="itau")
    fatura = Fatura.objects.create(
        workspace=outro_workspace,
        cartao=cartao,
        competencia="2026-11",
        banco_detectado="itau",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura, estabelecimento="Compra", valor=Decimal("10.00")
    )
    Rateio.objects.create(lancamento=lancamento, valor=Decimal("10.00"))

    outro_workspace.delete()

    assert not Fatura.objects.filter(pk=fatura.pk).exists()
    assert not Lancamento.objects.filter(pk=lancamento.pk).exists()
    assert not Cartao.objects.filter(pk=cartao.pk).exists()
    # O usuário B perdeu o vínculo, mas continua existindo.
    assert outro_usuario.pk is not None
