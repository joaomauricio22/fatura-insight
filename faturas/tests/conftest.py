"""Fixtures compartilhadas dos testes."""

import pytest
from django.contrib.auth import get_user_model

from faturas.services.workspace import criar_workspace_para_usuario


def _criar_usuario(username: str):
    User = get_user_model()
    usuario, _ = User.objects.get_or_create(username=username)
    return usuario


@pytest.fixture
def usuario(db):
    return _criar_usuario("usuario-teste")


@pytest.fixture
def workspace(usuario):
    return criar_workspace_para_usuario(usuario)


@pytest.fixture
def outro_usuario(db):
    return _criar_usuario("outro-usuario-teste")


@pytest.fixture
def outro_workspace(outro_usuario):
    return criar_workspace_para_usuario(outro_usuario)


@pytest.fixture(autouse=True)
def _autenticar_client(client, usuario, workspace):
    """A aplicação exige login; os testes de tela começam autenticados."""
    client.force_login(usuario)
    session = client.session
    session["workspace_id"] = workspace.id
    session.save()
