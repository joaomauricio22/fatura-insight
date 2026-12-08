import base64
import hashlib
import importlib

import pytest
from cryptography.fernet import Fernet
from django.apps import apps

from faturas.models import SenhaBanco
from faturas.services.senhas import (
    esquecer_senha_banco,
    listar_bancos_com_senha,
    obter_senha_banco,
    obter_senhas_salvas,
    salvar_senha_banco,
)


@pytest.mark.django_db
def test_senha_banco_e_criptografada(workspace):
    salvar_senha_banco(workspace, "itau", "segredo-local")

    registro = SenhaBanco.objects.get(workspace=workspace, banco="itau")
    assert bytes(registro.senha_criptografada) != b"segredo-local"
    assert obter_senha_banco(workspace, "itau") == "segredo-local"
    assert listar_bancos_com_senha(workspace) == [
        {"banco": "itau", "nome": "Itaú", "valida": True, "erro_chave": False}
    ]

    esquecer_senha_banco(workspace, "itau")
    assert not SenhaBanco.objects.filter(workspace=workspace, banco="itau").exists()
    assert obter_senha_banco(workspace, "itau") is None


@pytest.mark.django_db
def test_chave_independente_e_criada_no_diretorio_local(tmp_path, monkeypatch, settings, workspace):
    monkeypatch.delenv("PDF_PASSWORD_KEY", raising=False)
    settings.BASE_DIR = tmp_path

    salvar_senha_banco(workspace, "itau", "segredo-local")

    assert (tmp_path / "dados" / ".chave_senhas").is_file()
    assert obter_senha_banco(workspace, "itau") == "segredo-local"


@pytest.mark.django_db
def test_migracao_converte_senha_cifrada_com_chave_antiga(tmp_path, settings, workspace):
    settings.BASE_DIR = tmp_path
    salvar_senha_banco(workspace, "nubank", "temporaria")
    SenhaBanco.objects.all().delete()

    chave_antiga = base64.urlsafe_b64encode(
        hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    )
    ciphertext = Fernet(chave_antiga).encrypt(b"senha-antiga")
    SenhaBanco.objects.create(
        workspace=workspace, banco="itau", senha_criptografada=ciphertext
    )

    migracao = importlib.import_module(
        "faturas.migrations.0007_migrar_senhas_antigas"
    )
    migracao.migrar_senhas(apps, None)

    assert obter_senha_banco(workspace, "itau") == "senha-antiga"


@pytest.mark.django_db
def test_migracao_falha_quando_senha_nao_pode_ser_validada(tmp_path, settings, workspace):
    settings.BASE_DIR = tmp_path
    chave = Fernet.generate_key()
    caminho = tmp_path / "dados" / ".chave_senhas"
    caminho.parent.mkdir(parents=True)
    caminho.write_bytes(chave)
    SenhaBanco.objects.create(
        workspace=workspace, banco="itau", senha_criptografada=b"invalido"
    )

    migracao = importlib.import_module(
        "faturas.migrations.0007_migrar_senhas_antigas"
    )
    with pytest.raises(RuntimeError, match="Não foi possível migrar"):
        migracao.migrar_senhas(apps, None)


@pytest.mark.django_db
def test_chave_ausente_e_reportada_sem_expor_senha(tmp_path, settings, workspace):
    settings.BASE_DIR = tmp_path
    SenhaBanco.objects.create(
        workspace=workspace, banco="itau", senha_criptografada=b"invalido"
    )

    assert obter_senhas_salvas(workspace) == []
    assert listar_bancos_com_senha(workspace) == [
        {"banco": "itau", "nome": "Itaú", "valida": False, "erro_chave": True}
    ]


@pytest.mark.django_db
def test_senha_banco_invalida_nao_e_exposta(workspace):
    SenhaBanco.objects.create(
        workspace=workspace, banco="itau", senha_criptografada=b"invalido"
    )
    assert obter_senha_banco(workspace, "itau") is None
    assert listar_bancos_com_senha(workspace) == [
        {"banco": "itau", "nome": "Itaú", "valida": False, "erro_chave": False}
    ]
