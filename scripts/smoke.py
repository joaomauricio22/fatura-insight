"""Smoke test manual: importa o PDF de exemplo e renderiza as telas principais."""

from __future__ import annotations

from pathlib import Path

import django

django.setup()

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from faturas.models import Fatura
from faturas.services.importacao import FaturaDuplicada, importar_pdf

PDF = Path(settings.BASE_DIR) / "dados" / "exemplos" / "nubank-2026-11.pdf"


def main() -> None:
    try:
        fatura = importar_pdf(SimpleUploadedFile("nubank.pdf", PDF.read_bytes()))
        print(f"Importada: {fatura} (pk={fatura.pk})")
    except FaturaDuplicada as exc:
        print(f"Já importada: {exc}")
        fatura = Fatura.objects.get(pk=exc.fatura_id)

    cliente = Client(SERVER_NAME="localhost")
    urls = [
        "/",
        "/importar/",
        "/lancamentos/",
        "/cartoes/",
        "/categorias/",
        "/pessoas/",
        "/regras/",
        f"/faturas/{fatura.pk}/",
        f"/faturas/{fatura.pk}/revisar/",
    ]
    for url in urls:
        resposta = cliente.get(url)
        print(f"{resposta.status_code} {url} ({len(resposta.content)} bytes)")

    detalhe = cliente.get(f"/faturas/{fatura.pk}/").content.decode()
    for trecho in ("Encargos até hoje", "1.243,05", "17,1", "Multa por atraso"):
        print(f"{'OK ' if trecho in detalhe else 'FALTA'} {trecho!r}")


if __name__ == "__main__":
    main()
