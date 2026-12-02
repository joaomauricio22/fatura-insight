"""Acesso aos PDFs das faturas, seja em disco local ou em storage remoto."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import BinaryIO

from django.conf import settings
from django.core.files.storage import FileSystemStorage

from ..models import Fatura

logger = logging.getLogger(__name__)


def armazenamento_local(storage) -> bool:
    """Só ``FileSystemStorage`` grava em disco e expõe ``path`` útil.

    O ``Storage`` base do Django define ``path``, mas levanta
    ``NotImplementedError``; por isso a checagem é por tipo.
    """
    return isinstance(storage, FileSystemStorage)


def _caminho_legado(nome: str) -> Path:
    return Path(settings.BASE_DIR) / "dados" / "media" / nome


def garantir_arquivo_privado(fatura: Fatura) -> Path | None:
    """Devolve o caminho do PDF, migrando a cópia antiga pública se preciso."""
    if not fatura.arquivo:
        return None
    storage = fatura.arquivo.storage
    if not armazenamento_local(storage):
        return None

    caminho = Path(fatura.arquivo.path)
    if caminho.is_file():
        return caminho

    antigo = _caminho_legado(fatura.arquivo.name)
    if not antigo.is_file():
        return None

    caminho.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(antigo), str(caminho))
    return caminho


def abrir_arquivo_fatura(fatura: Fatura) -> BinaryIO:
    """Abre o PDF para leitura, independente do storage configurado."""
    if not fatura.arquivo:
        raise FileNotFoundError("A fatura não possui PDF armazenado.")

    storage = fatura.arquivo.storage
    if armazenamento_local(storage):
        caminho = garantir_arquivo_privado(fatura)
        if caminho is None or not caminho.is_file():
            raise FileNotFoundError("O PDF da fatura não foi encontrado.")
        return caminho.open("rb")

    try:
        return fatura.arquivo.open("rb")
    except Exception as exc:
        # S3/R2 levantam ClientError, que não é OSError.
        raise FileNotFoundError("O PDF da fatura não foi encontrado.") from exc


def remover_arquivo_fatura(arquivo) -> None:
    """Apaga o PDF no storage atual e, se local, também a cópia legada."""
    nome = arquivo.name
    storage = arquivo.storage
    try:
        storage.delete(nome)
    except Exception:  # pragma: no cover - falha externa de storage
        logger.warning("Não foi possível apagar o PDF %s no storage.", nome)

    if not armazenamento_local(storage):
        return

    try:
        Path(arquivo.path).unlink(missing_ok=True)
    except Exception:  # pragma: no cover - permissão/arquivo em uso
        logger.warning("Não foi possível apagar o PDF local %s.", arquivo.path)

    antigo = _caminho_legado(nome)
    try:
        antigo.unlink(missing_ok=True)
    except Exception:  # pragma: no cover - permissão/arquivo em uso
        logger.warning("Não foi possível apagar o PDF legado %s.", antigo)
