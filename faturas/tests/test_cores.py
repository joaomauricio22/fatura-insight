import pytest
from django.urls import reverse

from faturas.forms import CORES_PADRAO, CategoriaForm
from faturas.models import Categoria


pytestmark = pytest.mark.django_db


def test_categoria_form_normaliza_cor():
    form = CategoriaForm(data={"nome": "Categoria Teste", "cor": "#AABBCC", "essencial": True})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["cor"] == "#aabbcc"


def test_categoria_form_rejeita_cor_invalida():
    form = CategoriaForm(data={"nome": "Mercado", "cor": "#GGG"})
    assert not form.is_valid()
    assert "cor" in form.errors


def test_nova_categoria_recebe_cor_ainda_nao_usada(workspace):
    Categoria.objects.create(workspace=workspace, nome="Primeira", cor=CORES_PADRAO[0][1])
    usadas = set(
        Categoria.objects.filter(workspace=workspace).values_list("cor", flat=True)
    )
    esperada = next(
        (cor for _, cor in CORES_PADRAO if cor not in usadas),
        "#475569",
    )
    form = CategoriaForm(workspace=workspace)
    assert form.initial["cor"] == esperada


def test_pagina_categorias_usa_mesmo_seletor(client):
    resposta = client.get(reverse("categorias"))
    assert resposta.status_code == 200
    assert b"data-color-picker" in resposta.content
    assert b'data-color="#2563eb"' in resposta.content
    assert b'data-default-label="Nova categoria"' in resposta.content
    assert "Nova categoria" in resposta.content.decode()
