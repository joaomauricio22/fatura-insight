import base64
import hashlib
import os
from pathlib import Path

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import migrations


def migrar_senhas(apps, schema_editor):
    SenhaBanco = apps.get_model("faturas", "SenhaBanco")
    registros = list(SenhaBanco.objects.all())
    if not registros:
        return

    chave_antiga = base64.urlsafe_b64encode(
        hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    )
    fernet_antiga = Fernet(chave_antiga)
    descriptografadas = []
    for registro in registros:
        try:
            senha = fernet_antiga.decrypt(bytes(registro.senha_criptografada))
        except Exception:
            continue
        descriptografadas.append((registro, senha))

    if not descriptografadas:
        return

    chave_env = os.environ.get("PDF_PASSWORD_KEY")
    caminho = Path(settings.BASE_DIR) / "dados" / ".chave_senhas"
    if chave_env:
        chave_nova = chave_env.encode("ascii")
    elif caminho.exists():
        chave_nova = caminho.read_bytes().strip()
    else:
        chave_nova = Fernet.generate_key()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        try:
            descritor = os.open(
                caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
        except FileExistsError:
            chave_nova = caminho.read_bytes().strip()
        else:
            with os.fdopen(descritor, "wb") as arquivo:
                arquivo.write(chave_nova)

    try:
        fernet_nova = Fernet(chave_nova)
    except ValueError as exc:
        raise ImproperlyConfigured(
            "PDF_PASSWORD_KEY ou dados/.chave_senhas contém uma chave Fernet inválida."
        ) from exc

    for registro, senha in descriptografadas:
        registro.senha_criptografada = fernet_nova.encrypt(senha)
        registro.save(update_fields=["senha_criptografada"])


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0006_limpar_avisos_reconciliacao"),
    ]

    operations = [
        migrations.RunPython(migrar_senhas, migrations.RunPython.noop),
    ]
