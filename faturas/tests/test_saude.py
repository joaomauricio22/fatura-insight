from django.db import OperationalError
from django.test import Client
from django.urls import reverse

import faturas.views as views


def test_saude_responde_sem_login_e_com_banco_ok(db):
    resposta = Client().get(reverse("saude"))

    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok", "banco": "ok"}


def test_saude_responde_503_quando_banco_falha(monkeypatch):
    class ConexaoIndisponivel:
        def cursor(self):
            raise OperationalError("banco fora do ar")

    monkeypatch.setattr(views, "connection", ConexaoIndisponivel())

    resposta = Client().get(reverse("saude"))

    assert resposta.status_code == 503
    assert resposta.json() == {"status": "erro", "banco": "indisponivel"}
