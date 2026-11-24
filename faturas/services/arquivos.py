"""Movimentação de PDFs do local público antigo para o armazenamento privado."""

from __future__ import annotations

import shutil
from pathlib import Path

from django.conf import settings

from ..models import Fatura


def garantir_arquivo_privado(fatura: Fatura) -> Path | None:
    caminho = Path(fatura.arquivo.path)
    if caminho.is_file():
        return caminho

    antigo = Path(settings.BASE_DIR) / "dados" / "media" / fatura.arquivo.name
    if not antigo.is_file():
        return None

    caminho.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(antigo), str(caminho))
    return caminho
