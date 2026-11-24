import base64
import hashlib
import os
from pathlib import Path

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import migrations


def _chave_existente():
    chave_env = os.environ.get("PDF_PASSWORD_KEY")
    if chave_env:
        return chave_env.encode("ascii")
    caminho = Path(settings.BASE_DIR) / "dados" / ".chave_senhas"
    if caminho.exists():
        return caminho.read_bytes().strip()
    return None


def _criar_chave():
    chave = _chave_existente()
    if chave:
        return chave
    chave = Fernet.generate_key()
    caminho = Path(settings.BASE_DIR) / "dados" / ".chave_senhas"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    try:
        descritor = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return caminho.read_bytes().strip()
    with os.fdopen(descritor, "wb") as arquivo:
        arquivo.write(chave)
    return chave


def migrar_senhas(apps, schema_editor):
    SenhaBanco = apps.get_model("faturas", "SenhaBanco")
    registros = list(SenhaBanco.objects.all())
    if not registros:
        return

    chave_antiga = base64.urlsafe_b64encode(
        hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    )
    fernet_antiga = Fernet(chave_antiga)
    migraveis = []
    restantes = []
    for registro in registros:
        try:
            senha = fernet_antiga.decrypt(bytes(registro.senha_criptografada))
        except Exception:
            restantes.append(registro)
        else:
            migraveis.append((registro, senha))

    chave_nova = _criar_chave() if migraveis else _chave_existente()
    if chave_nova is None:
        raise RuntimeError(
            "Há senhas salvas, mas nenhuma chave atual ou antiga foi encontrada. "
            "Restaure dados/.chave_senhas ou remova os registros inválidos."
        )
    try:
        fernet_nova = Fernet(chave_nova)
    except ValueError as exc:
        raise ImproperlyConfigured(
            "PDF_PASSWORD_KEY ou dados/.chave_senhas contém uma chave Fernet inválida."
        ) from exc

    for registro, senha in migraveis:
        registro.senha_criptografada = fernet_nova.encrypt(senha)
        registro.save(update_fields=["senha_criptografada"])

    invalidos = []
    for registro in restantes:
        try:
            fernet_nova.decrypt(bytes(registro.senha_criptografada))
        except Exception:
            invalidos.append(registro.pk)

    if invalidos:
        raise RuntimeError(
            "Não foi possível migrar nem validar as senhas salvas com IDs "
            f"{invalidos}. Verifique a SECRET_KEY antiga e a chave atual."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0006_limpar_avisos_reconciliacao"),
    ]

    operations = [
        migrations.RunPython(migrar_senhas, migrations.RunPython.noop),
    ]
