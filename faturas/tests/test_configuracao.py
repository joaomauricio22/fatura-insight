import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from config.env import env, env_bool, env_list

BASE_DIR = Path(__file__).resolve().parents[2]


def test_env_remove_espacos_e_trata_vazio_como_ausente():
    ambiente = {"CHAVE": "  valor  ", "VAZIA": "   "}
    assert env("CHAVE", environ=ambiente) == "valor"
    assert env("VAZIA", "padrao", environ=ambiente) == "padrao"
    assert env("AUSENTE", "padrao", environ=ambiente) == "padrao"


@pytest.mark.parametrize("valor", ["1", "true", "SIM", "on", "y"])
def test_env_bool_aceita_verdadeiros(valor):
    assert env_bool("FLAG", environ={"FLAG": valor}) is True


@pytest.mark.parametrize("valor", ["0", "false", "não", "off", "n"])
def test_env_bool_aceita_falsos(valor):
    assert env_bool("FLAG", environ={"FLAG": valor}) is False


def test_env_bool_recusa_valor_invalido():
    with pytest.raises(ValueError, match="FLAG"):
        env_bool("FLAG", environ={"FLAG": "talvez"})


def test_env_list_separa_por_virgula_e_ignora_vazios():
    ambiente = {"HOSTS": "a.com, b.com , ,c.com"}
    assert env_list("HOSTS", environ=ambiente) == ["a.com", "b.com", "c.com"]
    assert env_list("AUSENTE", ["local"], environ={}) == ["local"]


def _rodar_com_ambiente(ambiente: dict[str, str], codigo: str):
    completo = os.environ.copy()
    completo.update(ambiente)
    completo.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    return subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=BASE_DIR,
        env=completo,
        capture_output=True,
        text=True,
    )


def _ambiente_producao(**extras: str) -> dict[str, str]:
    ambiente = {
        "DJANGO_DEBUG": "0",
        "DJANGO_SECRET_KEY": "chave-de-producao-para-teste-com-tamanho-ok",
        "PDF_PASSWORD_KEY": Fernet.generate_key().decode(),
    }
    ambiente.update(extras)
    return ambiente


def test_producao_exige_pdf_password_key():
    ambiente = _ambiente_producao()
    ambiente.pop("PDF_PASSWORD_KEY")

    resultado = _rodar_com_ambiente(
        ambiente, "import django; django.setup()"
    )

    assert resultado.returncode != 0
    assert "PDF_PASSWORD_KEY" in resultado.stderr


def test_producao_exige_secret_key_propria():
    ambiente = _ambiente_producao()
    ambiente.pop("DJANGO_SECRET_KEY")

    resultado = _rodar_com_ambiente(
        ambiente, "import django; django.setup()"
    )

    assert resultado.returncode != 0
    assert "DJANGO_SECRET_KEY" in resultado.stderr


def test_producao_recusa_pdf_password_key_invalida():
    ambiente = _ambiente_producao(PDF_PASSWORD_KEY="chave-invalida")

    resultado = _rodar_com_ambiente(
        ambiente, "import django; django.setup()"
    )

    assert resultado.returncode != 0
    assert "PDF_PASSWORD_KEY" in resultado.stderr


def test_producao_configura_banco_storage_e_seguranca():
    ambiente = _ambiente_producao(
        DATABASE_URL="postgres://usuario:senha@localhost:5432/faturas",
        AWS_STORAGE_BUCKET_NAME="balde-teste",
        DJANGO_ALLOWED_HOSTS="app.exemplo.com",
        DJANGO_CSRF_TRUSTED_ORIGINS="https://app.exemplo.com",
    )
    codigo = (
        "import json, django; django.setup();"
        "from django.conf import settings;"
        "print(json.dumps({"
        "'debug': settings.DEBUG,"
        "'db': settings.DATABASES['default']['ENGINE'],"
        "'storage': settings.STORAGES['default']['BACKEND'],"
        "'hosts': settings.ALLOWED_HOSTS,"
        "'csrf': settings.CSRF_TRUSTED_ORIGINS,"
        "'ssl': settings.SECURE_SSL_REDIRECT,"
        "'secure_cookie': settings.SESSION_COOKIE_SECURE,"
        "}))"
    )

    resultado = _rodar_com_ambiente(ambiente, codigo)

    assert resultado.returncode == 0, resultado.stderr
    dados = json.loads(resultado.stdout.strip().splitlines()[-1])
    assert dados["debug"] is False
    assert dados["db"] == "django.db.backends.postgresql"
    assert dados["storage"] == "storages.backends.s3.S3Storage"
    assert "app.exemplo.com" in dados["hosts"]
    assert "https://app.exemplo.com" in dados["csrf"]
    assert dados["ssl"] is True
    assert dados["secure_cookie"] is True
