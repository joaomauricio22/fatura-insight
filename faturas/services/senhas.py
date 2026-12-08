"""Armazenamento local e criptografado de senhas de PDF por banco e workspace."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ..models import Cartao, SenhaBanco, Workspace


def _chave_fernet() -> bytes:
    """Usa uma chave independente da SECRET_KEY do Django.

    A chave pode vir de ``PDF_PASSWORD_KEY`` (base64 urlsafe de 32 bytes) ou,
    quando ausente, de um arquivo local aleatório em ``dados/``.
    """
    chave_env = os.environ.get("PDF_PASSWORD_KEY")
    if chave_env:
        try:
            chave = chave_env.encode("ascii")
            Fernet(chave)  # valida o formato
            return chave
        except (UnicodeEncodeError, ValueError) as exc:
            raise ImproperlyConfigured(
                "PDF_PASSWORD_KEY deve ser uma chave Fernet válida em base64 urlsafe."
            ) from exc

    caminho = Path(settings.BASE_DIR) / "dados" / ".chave_senhas"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if caminho.exists():
        chave = caminho.read_bytes().strip()
        try:
            Fernet(chave)
        except ValueError as exc:
            raise ImproperlyConfigured(
                "O arquivo dados/.chave_senhas não contém uma chave Fernet válida."
            ) from exc
        return chave

    if SenhaBanco.objects.exists():
        raise ImproperlyConfigured(
            "Existem senhas salvas, mas dados/.chave_senhas não foi encontrado. "
            "Restaure a chave ou remova as senhas salvas antes de continuar."
        )

    chave = Fernet.generate_key()
    try:
        descritor = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        chave = caminho.read_bytes().strip()
        try:
            Fernet(chave)
        except ValueError as exc:
            raise ImproperlyConfigured(
                "O arquivo dados/.chave_senhas não contém uma chave Fernet válida."
            ) from exc
        return chave
    with os.fdopen(descritor, "wb") as arquivo:
        arquivo.write(chave)
    return chave


def salvar_senha_banco(workspace: Workspace, banco: str, senha: str | None) -> None:
    if not senha:
        return
    token = Fernet(_chave_fernet()).encrypt(senha.encode("utf-8"))
    SenhaBanco.objects.update_or_create(
        workspace=workspace,
        banco=banco,
        defaults={"senha_criptografada": token},
    )


def obter_senha_banco(workspace: Workspace, banco: str) -> str | None:
    registro = SenhaBanco.objects.filter(workspace=workspace, banco=banco).first()
    if registro is None:
        return None
    try:
        return Fernet(_chave_fernet()).decrypt(
            bytes(registro.senha_criptografada)
        ).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        return None


def obter_senhas_salvas(workspace: Workspace) -> list[tuple[str, str]]:
    """Devolve ``(banco, senha)`` sem nunca expor os valores na interface."""
    senhas: list[tuple[str, str]] = []
    try:
        for registro in SenhaBanco.objects.filter(workspace=workspace):
            senha = obter_senha_banco(workspace, registro.banco)
            if senha:
                senhas.append((registro.banco, senha))
    except ImproperlyConfigured:
        return []
    return senhas


def listar_bancos_com_senha(workspace: Workspace) -> list[dict[str, object]]:
    labels = dict(Cartao.BANCOS)
    try:
        return [
            {
                "banco": registro.banco,
                "nome": labels.get(registro.banco, registro.banco),
                "valida": obter_senha_banco(workspace, registro.banco) is not None,
                "erro_chave": False,
            }
            for registro in SenhaBanco.objects.filter(workspace=workspace)
        ]
    except ImproperlyConfigured:
        return [
            {
                "banco": registro.banco,
                "nome": labels.get(registro.banco, registro.banco),
                "valida": False,
                "erro_chave": True,
            }
            for registro in SenhaBanco.objects.filter(workspace=workspace)
        ]


def esquecer_senha_banco(workspace: Workspace, banco: str) -> None:
    SenhaBanco.objects.filter(workspace=workspace, banco=banco).delete()
