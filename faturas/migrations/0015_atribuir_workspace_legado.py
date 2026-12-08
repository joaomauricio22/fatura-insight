"""Atribui todos os dados existentes a um único workspace legado.

A aplicação era monousuária: os registros não tinham dono. Esta migração cria
um workspace e um membro dono, atribuindo a ele todo o conteúdo existente.

Dono escolhido, em ordem:
1. ``LEGACY_WORKSPACE_OWNER_USERNAME`` (variável de ambiente);
2. o superusuário mais antigo;
3. o usuário mais antigo.

Em bancos sem usuário e sem dados financeiros (banco de teste ou instalação
nova), apenas as categorias iniciais da migração 0002 existem; nesse caso elas
são removidas e nenhum workspace é criado — as categorias voltam a ser criadas
por workspace quando o primeiro usuário for criado.
"""

import os

from django.conf import settings
from django.db import migrations


MODELOS_COM_WORKSPACE = [
    "fatura",
    "cartao",
    "pessoa",
    "categoria",
    "regra",
    "senhabanco",
    "tentativapdf",
]


def _modelos(apps):
    return {
        nome: apps.get_model("faturas", nome)
        for nome in ["workspace", "workspacemembership"] + MODELOS_COM_WORKSPACE
    }


def _tem_dados(modelos) -> bool:
    for nome in ["fatura", "cartao", "pessoa", "regra", "senhabanco", "tentativapdf"]:
        if modelos[nome].objects.exists():
            return True
    return False


def _dono(apps):
    User = apps.get_model("auth", "User")
    username = os.environ.get("LEGACY_WORKSPACE_OWNER_USERNAME")
    if username:
        return User.objects.filter(username=username).first()
    return (
        User.objects.filter(is_superuser=True).order_by("date_joined").first()
        or User.objects.order_by("date_joined").first()
    )


def atribuir_workspace_legado(apps, schema_editor):
    modelos = _modelos(apps)
    Workspace = modelos["workspace"]
    Membership = modelos["workspacemembership"]

    dono = _dono(apps)

    if dono is None:
        if not _tem_dados(modelos):
            # Instalação nova ou banco de teste: só existem as categorias da 0002.
            modelos["categoria"].objects.all().delete()
            return
        workspace = Workspace.objects.create(nome="Espaço legado")
    else:
        workspace = Workspace.objects.create(
            nome=f"Espaço de {dono.username}"
        )
        Membership.objects.create(workspace=workspace, user=dono, papel="owner")

    for nome in MODELOS_COM_WORKSPACE:
        modelos[nome].objects.update(workspace=workspace)


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0014_workspace_tentativapdf_id_alter_fatura_arquivo_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(atribuir_workspace_legado, migrations.RunPython.noop),
    ]
