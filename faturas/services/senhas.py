"""Armazenamento local e criptografado de senhas de PDF por banco."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

from ..models import Cartao, SenhaBanco


def _chave_fernet() -> bytes:
    """Deriva uma chave estável da SECRET_KEY do Django."""
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def salvar_senha_banco(banco: str, senha: str | None) -> None:
    if not senha:
        return
    token = Fernet(_chave_fernet()).encrypt(senha.encode("utf-8"))
    SenhaBanco.objects.update_or_create(
        banco=banco,
        defaults={"senha_criptografada": token},
    )


def obter_senha_banco(banco: str) -> str | None:
    registro = SenhaBanco.objects.filter(banco=banco).first()
    if registro is None:
        return None
    try:
        return Fernet(_chave_fernet()).decrypt(
            bytes(registro.senha_criptografada)
        ).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        return None


def obter_senhas_salvas() -> list[tuple[str, str]]:
    """Devolve ``(banco, senha)`` sem nunca expor os valores na interface."""
    senhas: list[tuple[str, str]] = []
    for registro in SenhaBanco.objects.all():
        senha = obter_senha_banco(registro.banco)
        if senha:
            senhas.append((registro.banco, senha))
    return senhas


def listar_bancos_com_senha() -> list[dict[str, str]]:
    labels = dict(Cartao.BANCOS)
    return [
        {"banco": registro.banco, "nome": labels.get(registro.banco, registro.banco)}
        for registro in SenhaBanco.objects.all()
    ]


def esquecer_senha_banco(banco: str) -> None:
    SenhaBanco.objects.filter(banco=banco).delete()
