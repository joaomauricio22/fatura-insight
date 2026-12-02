"""Clientes de teste já autenticados."""

from django.contrib.auth import get_user_model
from django.test import Client


def cliente_logado(**kwargs) -> Client:
    User = get_user_model()
    usuario, _ = User.objects.get_or_create(username="usuario-teste")
    cliente = Client(SERVER_NAME="localhost", **kwargs)
    cliente.force_login(usuario)
    return cliente
