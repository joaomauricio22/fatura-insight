"""Clientes de teste já autenticados."""

from django.contrib.auth import get_user_model
from django.test import Client

from faturas.services.workspace import criar_workspace_para_usuario


def cliente_logado(usuario=None, workspace=None, **kwargs) -> Client:
    if usuario is None:
        User = get_user_model()
        usuario, _ = User.objects.get_or_create(username="usuario-teste")
    if workspace is None:
        workspace = criar_workspace_para_usuario(usuario)

    cliente = Client(SERVER_NAME="localhost", **kwargs)
    cliente.force_login(usuario)
    session = cliente.session
    session["workspace_id"] = workspace.id
    session.save()
    return cliente
