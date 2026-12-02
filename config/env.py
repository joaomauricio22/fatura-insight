"""Leitura de variáveis de ambiente usadas na configuração do projeto.

As funções são puras (recebem ``environ``) para poderem ser testadas sem
alterar o ambiente real do processo.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping

VERDADEIROS = frozenset({"1", "true", "t", "yes", "y", "on", "sim", "s"})
FALSOS = frozenset({"0", "false", "f", "no", "n", "off", "nao", "não"})


def env(
    nome: str,
    padrao: str = "",
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Devolve a variável sem espaços nas pontas; vazio conta como ausente."""
    ambiente = os.environ if environ is None else environ
    valor = ambiente.get(nome)
    if valor is None:
        return padrao
    valor = valor.strip()
    return valor if valor else padrao


def env_bool(
    nome: str,
    padrao: bool = False,
    *,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Interpreta booleanos comuns (1/0, true/false, sim/não, on/off)."""
    valor = env(nome, "", environ=environ)
    if not valor:
        return padrao
    normalizado = valor.lower()
    if normalizado in VERDADEIROS:
        return True
    if normalizado in FALSOS:
        return False
    raise ValueError(
        f"{nome} deve ser um booleano (1/0, true/false, sim/não, on/off); "
        f"recebido: {valor!r}."
    )


def env_list(
    nome: str,
    padrao: Iterable[str] = (),
    *,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    """Lê uma lista separada por vírgulas, ignorando itens vazios."""
    valor = env(nome, "", environ=environ)
    if not valor:
        return [item for item in padrao]
    return [item.strip() for item in valor.split(",") if item.strip()]
