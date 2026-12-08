"""Aplicação de regras de categorização aprendidas, escopadas por workspace."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from ..models import Fatura, Lancamento, Rateio, Regra, Workspace


def _rateio_do_lancamento(lancamento: Lancamento) -> Rateio:
    rateio = lancamento.rateios.first()
    if rateio is None:
        rateio = Rateio.objects.create(lancamento=lancamento, valor=lancamento.valor)
    return rateio


def aplicar_regras(
    lancamento: Lancamento,
    regras: list[Regra] | None = None,
) -> bool:
    """Preenche categoria/pessoa vazias do lançamento usando as regras ativas.

    Regras são avaliadas por prioridade (maior primeiro). Cada campo vazio é
    preenchido pela primeira regra que o definir. Devolve ``True`` se alterou algo.
    """
    if lancamento.tipo == "pagamento":
        return False

    if regras is None:
        regras = list(
            Regra.objects.filter(
                workspace_id=lancamento.fatura.workspace_id,
                ativo=True,
            ).select_related("categoria", "pessoa")
        )

    with transaction.atomic():
        if not lancamento.fatura_id:
            return False
        editavel = Fatura.objects.filter(pk=lancamento.fatura_id).exclude(
            status="duplicada"
        ).update(atualizado_em=timezone.now())
        if not editavel:
            return False

        rateio = _rateio_do_lancamento(lancamento)
        if rateio.categoria_id and rateio.pessoa_id:
            return False

        texto = f"{lancamento.estabelecimento} {lancamento.descricao_original}"
        cartao_id = lancamento.fatura.cartao_id
        alterado = False

        for regra in regras:
            if regra.cartao_id and regra.cartao_id != cartao_id:
                continue
            if not regra.corresponde(texto):
                continue
            if regra.categoria_id and not rateio.categoria_id:
                rateio.categoria_id = regra.categoria_id
                alterado = True
            if regra.pessoa_id and not rateio.pessoa_id:
                rateio.pessoa_id = regra.pessoa_id
                alterado = True
            if rateio.categoria_id and rateio.pessoa_id:
                break

        if alterado:
            rateio.save(update_fields=["categoria", "pessoa"])
        return alterado


def aplicar_regras_em_lote(workspace: Workspace) -> int:
    """Aplica as regras a todos os lançamentos do workspace sem categoria/pessoa."""
    regras = list(
        Regra.objects.filter(workspace=workspace, ativo=True).select_related(
            "categoria", "pessoa"
        )
    )
    if not regras:
        return 0

    lancamentos = (
        Lancamento.objects.exclude(tipo="pagamento")
        .exclude(fatura__status="duplicada")
        .filter(fatura__workspace=workspace)
        .select_related("fatura")
        .prefetch_related("rateios")
    )
    alterados = 0
    for lancamento in lancamentos:
        if aplicar_regras(lancamento, regras):
            alterados += 1
    return alterados
