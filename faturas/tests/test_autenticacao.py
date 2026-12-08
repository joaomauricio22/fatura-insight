import pytest
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import reverse

from faturas.models import Fatura

pytestmark = pytest.mark.django_db


def test_painel_exige_login():
    resposta = Client().get(reverse("dashboard"))
    assert resposta.status_code == 302
    assert reverse("login") in resposta["Location"]
    assert "next=" in resposta["Location"]


def test_pagina_de_login_abre_sem_sessao():
    resposta = Client().get(reverse("login"))
    assert resposta.status_code == 200
    assert "Entrar" in resposta.content.decode()


def test_login_valido_redireciona_para_painel(django_user_model):
    django_user_model.objects.create_user(
        username="joao", password="senha-forte-123"
    )
    cliente = Client()
    resposta = cliente.post(
        reverse("login"),
        {"username": "joao", "password": "senha-forte-123"},
    )
    assert resposta.status_code == 302
    assert resposta["Location"] == reverse("dashboard")
    assert cliente.session["_auth_user_id"]


def test_login_invalido_nao_autentica(django_user_model):
    django_user_model.objects.create_user(
        username="joao", password="senha-forte-123"
    )
    resposta = Client().post(
        reverse("login"),
        {"username": "joao", "password": "errada"},
    )
    assert resposta.status_code == 200
    assert "inválidos" in resposta.content.decode()
    assert "_auth_user_id" not in resposta.wsgi_request.session


def test_logout_exige_post_e_encerra_sessao(django_user_model):
    usuario = django_user_model.objects.create_user(
        username="joao", password="senha-forte-123"
    )
    cliente = Client()
    cliente.force_login(usuario)

    assert cliente.get(reverse("logout")).status_code == 405

    resposta = cliente.post(reverse("logout"))
    assert resposta.status_code == 302
    assert cliente.get(reverse("dashboard")).status_code == 302


def test_admin_login_continua_publico():
    assert Client().get("/admin/login/").status_code == 200


def test_download_de_pdf_exige_login(tmp_path, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
    )
    fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-teste"), save=True)

    resposta = Client().get(
        reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo])
    )

    assert resposta.status_code == 302
    assert reverse("login") in resposta["Location"]
