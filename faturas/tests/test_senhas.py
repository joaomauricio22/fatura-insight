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
    assert listar_bancos_com_senha() == [{"banco": "itau", "nome": "Itaú"}]

    esquecer_senha_banco("itau")
    assert not SenhaBanco.objects.filter(banco="itau").exists()
    assert obter_senha_banco("itau") is None


@pytest.mark.django_db
def test_senha_banco_invalida_nao_e_exposta():
    SenhaBanco.objects.create(banco="itau", senha_criptografada=b"invalido")
    assert obter_senha_banco("itau") is None
