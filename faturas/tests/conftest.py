"""Fixtures compartilhadas dos testes."""

import pytest
from django.contrib.auth import get_user_model


@pytest.fixture
def usuario(db):
    User = get_user_model()
    usuario, _ = User.objects.get_or_create(username="usuario-teste")
    return usuario


@pytest.fixture(autouse=True)
def _autenticar_client(client, usuario):
    """A aplicação exige login; os testes de tela começam autenticados."""
    client.force_login(usuario)
