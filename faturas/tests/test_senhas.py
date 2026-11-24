import pytest

from faturas.models import SenhaBanco
from faturas.services.senhas import (
    esquecer_senha_banco,
    listar_bancos_com_senha,
    obter_senha_banco,
    salvar_senha_banco,
)


@pytest.mark.django_db
def test_senha_banco_e_criptografada():
    salvar_senha_banco("itau", "segredo-local")

    registro = SenhaBanco.objects.get(banco="itau")
    assert bytes(registro.senha_criptografada) != b"segredo-local"
    assert obter_senha_banco("itau") == "segredo-local"
    assert listar_bancos_com_senha() == [
        {"banco": "itau", "nome": "Itaú", "valida": True, "erro_chave": False}
    ]

    esquecer_senha_banco("itau")
    assert not SenhaBanco.objects.filter(banco="itau").exists()
    assert obter_senha_banco("itau") is None


@pytest.mark.django_db
def test_chave_independente_e_criada_no_diretorio_local(tmp_path, monkeypatch, settings):
    monkeypatch.delenv("PDF_PASSWORD_KEY", raising=False)
    settings.BASE_DIR = tmp_path

    salvar_senha_banco("itau", "segredo-local")

    assert (tmp_path / "dados" / ".chave_senhas").is_file()
    assert obter_senha_banco("itau") == "segredo-local"


@pytest.mark.django_db
def test_chave_ausente_e_reportada_sem_expor_senha(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    SenhaBanco.objects.create(banco="itau", senha_criptografada=b"invalido")

    from faturas.services.senhas import obter_senhas_salvas

    assert obter_senhas_salvas() == []
    assert listar_bancos_com_senha() == [
        {"banco": "itau", "nome": "Itaú", "valida": False, "erro_chave": True}
    ]


@pytest.mark.django_db
def test_senha_banco_invalida_nao_e_exposta():
    SenhaBanco.objects.create(banco="itau", senha_criptografada=b"invalido")
    assert obter_senha_banco("itau") is None
    assert listar_bancos_com_senha() == [
        {"banco": "itau", "nome": "Itaú", "valida": False, "erro_chave": False}
    ]
