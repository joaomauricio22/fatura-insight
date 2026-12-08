import pytest
from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import reverse

from faturas.models import Fatura
from faturas.services.arquivos import abrir_arquivo_fatura
from faturas.services.importacao import excluir_fatura

STORAGES_REMOTO = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}


@pytest.mark.django_db
def test_download_funciona_com_storage_remoto(client, workspace):
    with override_settings(STORAGES=STORAGES_REMOTO):
        fatura = Fatura.objects.create(
            workspace=workspace,
            competencia="2026-11",
            banco_detectado="itau",
        )
        fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-remoto"), save=True)

        resposta = client.get(
            reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo])
        )

        assert resposta.status_code == 200
        assert b"".join(resposta.streaming_content) == b"%PDF-remoto"


@pytest.mark.django_db(transaction=True)
def test_exclusao_em_storage_remoto_apaga_arquivo(workspace):
    with override_settings(STORAGES=STORAGES_REMOTO):
        fatura = Fatura.objects.create(
            workspace=workspace,
            competencia="2026-11",
            banco_detectado="itau",
        )
        fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-remoto"), save=True)
        arquivo = fatura.arquivo
        nome = arquivo.name
        storage = arquivo.storage

        excluir_fatura(fatura, workspace)

        assert not storage.exists(nome)
        assert not Fatura.objects.filter(competencia="2026-11").exists()


@pytest.mark.django_db
def test_arquivo_remoto_ausente_levanta_erro_de_arquivo(workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        arquivo="faturas/sumiu.pdf",
    )

    with override_settings(STORAGES=STORAGES_REMOTO):
        with pytest.raises(FileNotFoundError):
            abrir_arquivo_fatura(fatura)
