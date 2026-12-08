import pytest
from django.urls import reverse

from faturas.forms import CORES_PADRAO, PessoaForm
from faturas.models import Pessoa

from .utils import cliente_logado

pytestmark = pytest.mark.django_db


def _cliente():
    return cliente_logado()


def test_form_normaliza_cor_hex():
    form = PessoaForm(data={"nome": "João", "cor": "#AABBCC"})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["cor"] == "#aabbcc"


def test_form_aceita_cor_sem_hash():
    form = PessoaForm(data={"nome": "João", "cor": "2563EB"})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["cor"] == "#2563eb"


def test_form_rejeita_cor_invalida():
    form = PessoaForm(data={"nome": "João", "cor": "#GGG"})
    assert not form.is_valid()
    assert "cor" in form.errors


def test_nova_pessoa_recebe_cor_ainda_nao_usada(workspace):
    Pessoa.objects.create(workspace=workspace, nome="Primeira", cor=CORES_PADRAO[0][1])
    form = PessoaForm(workspace=workspace)
    assert form.initial["cor"] == CORES_PADRAO[1][1]


def test_editar_pessoa_altera_nome_e_cor(workspace):
    pessoa = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    cliente = _cliente()

    resposta = cliente.get(reverse("editar_pessoa", args=[pessoa.pk]))
    assert resposta.status_code == 200
    assert b"Editar pessoa" in resposta.content
    assert pessoa.cor.encode() in resposta.content

    resposta = cliente.post(
        reverse("editar_pessoa", args=[pessoa.pk]),
        {"nome": "João Silva", "cor": "#DB2777"},
    )
    assert resposta.status_code == 302
    assert resposta.url == reverse("pessoas")

    pessoa.refresh_from_db()
    assert pessoa.nome == "João Silva"
    assert pessoa.cor == "#db2777"


def test_editar_pessoa_rejeita_nome_duplicado(workspace):
    Pessoa.objects.create(workspace=workspace, nome="Maria", cor="#2563eb")
    pessoa = Pessoa.objects.create(workspace=workspace, nome="João", cor="#db2777")
    cliente = _cliente()

    resposta = cliente.post(
        reverse("editar_pessoa", args=[pessoa.pk]),
        {"nome": "Maria", "cor": "#2563eb"},
    )
    assert resposta.status_code == 200
    assert "nome" in resposta.context["form"].errors
    pessoa.refresh_from_db()
    assert pessoa.nome == "João"


def test_pagina_pessoas_tem_paleta_e_link_de_edicao(workspace):
    pessoa = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    resposta = _cliente().get(reverse("pessoas"))

    assert resposta.status_code == 200
    assert b"data-color-picker" in resposta.content
    assert b'data-color="#2563eb"' in resposta.content
    assert reverse("editar_pessoa", args=[pessoa.pk]).encode() in resposta.content
