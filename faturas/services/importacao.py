"""Orquestra upload → leitura do PDF → gravação da fatura e lançamentos."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction

from ..domain.reconciliacao import reconciliar
from ..models import Cartao, Fatura, Lancamento, Pessoa, Rateio, Regra
from ..parsers import extrair
from ..parsers.base import ErroImportacao
from .categorizacao import aplicar_regras


class FaturaDuplicada(ErroImportacao):
    def __init__(self, fatura: Fatura):
        self.fatura_id = fatura.pk
        super().__init__(
            f"Esta fatura já foi importada em {fatura.criado_em:%d/%m/%Y às %H:%M}."
        )


def _titulo(nome: str) -> str:
    pequenas = {"de", "da", "do", "das", "dos", "e"}
    partes = nome.title().split()
    return " ".join(
        parte.lower() if indice > 0 and parte.lower() in pequenas else parte
        for indice, parte in enumerate(partes)
    )


def _cartao_padrao(extraida, cartao: Cartao | None) -> Cartao:
    if cartao is not None:
        return cartao

    existente = Cartao.objects.filter(banco=extraida.banco).first()
    if existente is not None:
        return existente

    nome = dict(Cartao.BANCOS).get(extraida.banco, "Cartão")
    return Cartao.objects.create(
        nome=nome,
        banco=extraida.banco,
        bandeira=extraida.bandeira or "",
        titular=extraida.titular or "",
    )


def _garantir_pessoa_titular(extraida, cartao: Cartao) -> None:
    if not extraida.titular or Pessoa.objects.exists():
        return
    pessoa = Pessoa.objects.create(nome=_titulo(extraida.titular))
    if not cartao.pessoa_padrao_id:
        cartao.pessoa_padrao = pessoa
        cartao.save(update_fields=["pessoa_padrao"])


@transaction.atomic
def importar_pdf(
    arquivo,
    senha: str | None = None,
    cartao: Cartao | None = None,
) -> Fatura:
    conteudo = arquivo.read()
    if not conteudo:
        raise ErroImportacao("O arquivo enviado está vazio.")

    hash_arquivo = hashlib.sha256(conteudo).hexdigest()
    existente = Fatura.objects.filter(hash_sha256=hash_arquivo).first()
    if existente is not None:
        raise FaturaDuplicada(existente)

    tmp_dir = Path(settings.BASE_DIR) / "dados" / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    caminho_tmp = tmp_dir / f"{uuid.uuid4().hex}.pdf"
    caminho_tmp.write_bytes(conteudo)

    try:
        extraida, parser = extrair(caminho_tmp, senha=senha)
    finally:
        caminho_tmp.unlink(missing_ok=True)

    cartao = _cartao_padrao(extraida, cartao)
    _garantir_pessoa_titular(extraida, cartao)

    competencia = extraida.competencia or (
        extraida.data_vencimento.strftime("%Y-%m")
        if extraida.data_vencimento
        else ""
    )

    fatura = Fatura(
        cartao=cartao,
        competencia=competencia,
        hash_sha256=hash_arquivo,
        banco_detectado=extraida.banco,
        parser_nome=parser.nome,
        parser_versao=parser.versao,
        bandeira=extraida.bandeira or "",
        titular=extraida.titular or "",
        data_emissao=extraida.data_emissao,
        data_fechamento=extraida.data_fechamento,
        periodo_inicio=extraida.periodo_inicio,
        periodo_fim=extraida.periodo_fim,
        data_vencimento=extraida.data_vencimento,
        valor_total=extraida.valor_total,
        valor_minimo=extraida.valor_minimo,
        saldo_anterior=extraida.saldo_anterior,
        total_compras=extraida.total_compras,
        total_iof=extraida.total_iof,
        limite_total=extraida.limite_total,
        limite_utilizado=extraida.limite_utilizado,
        limite_disponivel=extraida.limite_disponivel,
        taxa_rotativo_mes=extraida.taxa_rotativo_mes,
        taxa_atraso_mes=extraida.taxa_atraso_mes,
        taxa_mora_mes=extraida.taxa_mora_mes,
        taxa_parcelamento_mes=extraida.taxa_parcelamento_mes,
        multa_pct=extraida.multa_pct,
        cet_rotativo_ano=extraida.cet_rotativo_ano,
        cet_atraso_ano=extraida.cet_atraso_ano,
        confianca=extraida.confianca,
        avisos=list(extraida.avisos),
        status="revisao",
    )

    nome_arquivo = f"{parser.banco}-{competencia or 'sem-competencia'}.pdf"
    fatura.arquivo.save(nome_arquivo, ContentFile(conteudo), save=False)

    resultado_reconciliacao = reconciliar(extraida)
    fatura.avisos.extend(resultado_reconciliacao.mensagens)
    fatura.avisos.extend(resultado_reconciliacao.secoes)
    fatura.save()

    lancamentos: list[Lancamento] = []
    for item in extraida.lancamentos:
        lancamento = Lancamento.objects.create(
            fatura=fatura,
            data=item.data,
            descricao_original=item.descricao,
            estabelecimento=item.estabelecimento,
            valor=item.valor,
            tipo=item.tipo,
            final_cartao=item.final_cartao or "",
            portador=item.portador or "",
            parcela_numero=item.parcela_numero,
            parcela_total=item.parcela_total,
            moeda=item.moeda,
            valor_original=item.valor_original,
            cotacao=item.cotacao,
            secao=item.secao or "",
            confianca=item.confianca,
            origem=item.origem,
        )
        Rateio.objects.create(lancamento=lancamento, valor=item.valor)
        lancamentos.append(lancamento)

    regras = list(
        Regra.objects.filter(ativo=True).select_related("categoria", "pessoa")
    )
    for lancamento in lancamentos:
        aplicar_regras(lancamento, regras)

    # Pessoa padrão do cartão só preenche o que as regras não definiram.
    if cartao.pessoa_padrao_id:
        for lancamento in lancamentos:
            rateio = lancamento.rateios.first()
            if rateio and not rateio.pessoa_id:
                rateio.pessoa_id = cartao.pessoa_padrao_id
                rateio.save(update_fields=["pessoa"])

    return fatura
