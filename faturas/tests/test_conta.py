"""Testes de conta: rate limit de login, troca de senha e exclusão."""

from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import reverse

from faturas.models import Fatura, TentativaLogin
from faturas.services.login import MAX_TENTATIVAS_LOGIN
from faturas.services.workspace import criar_workspace_para_usuario

from .utils import cliente_logado


def _criar_usuario(username="joao", password="senha-forte-123"):
    User = get_user_model()
    return User.objects.create_user(username=username, password=password)


@pytest.mark.django_db
def test_login_bloqueia_apos_muitas_tentativas(django_user_model):
    _criar_usuario("joao", "senha-forte-123")

    for _ in range(MAX_TENTATIVAS_LOGIN):
        resposta = Client().post(
            reverse("login"), {"username": "joao", "password": "errada"}
        )
        assert resposta.status_code == 200

    # Mesmo com a senha correta, o acesso fica bloqueado durante o cooldown.
    resposta = Client().post(
        reverse("login"), {"username": "joao", "password": "senha-forte-123"}
    )
    assert resposta.status_code == 200
    assert "Muitas tentativas" in resposta.content.decode()
    assert "_auth_user_id" not in resposta.wsgi_request.session


@pytest.mark.django_db
def test_login_valido_limpa_tentativas(django_user_model):
    _criar_usuario("joao", "senha-forte-123")

    Client().post(reverse("login"), {"username": "joao", "password": "errada"})
    assert TentativaLogin.objects.filter(identificador="user:joao").exists()

    resposta = Client().post(
        reverse("login"), {"username": "joao", "password": "senha-forte-123"}
    )
    assert resposta.status_code == 302
    assert not TentativaLogin.objects.filter(identificador="user:joao").exists()


@pytest.mark.django_db
def test_minha_conta_exige_login():
    resposta = Client().get(reverse("minha_conta"))
    assert resposta.status_code == 302
    assert reverse("login") in resposta["Location"]


@pytest.mark.django_db
def test_minha_conta_mostra_formulario(client):
    resposta = client.get(reverse("minha_conta"))
    assert resposta.status_code == 200
    assert "Alterar senha" in resposta.content.decode()


@pytest.mark.django_db
def test_alterar_senha(django_user_model):
    usuario = _criar_usuario("joao", "senha-antiga-123")
    cliente = cliente_logado(usuario=usuario)

    resposta = cliente.post(
        reverse("minha_conta"),
        {
            "old_password": "senha-antiga-123",
            "new_password1": "senha-nova-456",
            "new_password2": "senha-nova-456",
        },
    )
    assert resposta.status_code == 302
    usuario.refresh_from_db()
    assert usuario.check_password("senha-nova-456")
    assert not usuario.check_password("senha-antiga-123")


@pytest.mark.django_db
def test_alterar_senha_rejeita_senha_atual_errada(django_user_model):
    usuario = _criar_usuario("joao", "senha-antiga-123")
    cliente = cliente_logado(usuario=usuario)

    resposta = cliente.post(
        reverse("minha_conta"),
        {
            "old_password": "incorreta",
            "new_password1": "senha-nova-456",
            "new_password2": "senha-nova-456",
        },
    )
    assert resposta.status_code == 200
    assert "old_password" in resposta.context["form"].errors
    usuario.refresh_from_db()
    assert usuario.check_password("senha-antiga-123")


@pytest.mark.django_db
def test_excluir_conta_remove_dados_e_pdf(tmp_path, settings, django_user_model):
    settings.MEDIA_ROOT = tmp_path
    usuario = _criar_usuario("joao", "senha-forte-123")
    workspace = criar_workspace_para_usuario(usuario)
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-teste"), save=True)
    caminho = Path(fatura.arquivo.path)

    cliente = cliente_logado(usuario=usuario, workspace=workspace)
    resposta = cliente.post(reverse("excluir_conta"))

    assert resposta.status_code == 302
    assert resposta.url == reverse("login")
    assert not Fatura.objects.filter(pk=fatura.pk).exists()
    assert not get_user_model().objects.filter(username="joao").exists()
    assert not caminho.exists()


@pytest.mark.django_db
def test_excluir_conta_exige_post(client):
    assert client.get(reverse("excluir_conta")).status_code == 405
