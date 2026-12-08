"""Orquestra upload → leitura do PDF → gravação da fatura e lançamentos."""

from __future__ import annotations

import hashlib
import logging
import secrets
import time
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction

from ..models import Cartao, Fatura, Lancamento, Pessoa, Regra, Workspace
from ..parsers import extrair
from ..parsers.base import ErroImportacao, PdfProtegido
from .arquivos import remover_arquivo_fatura
from .categorizacao import aplicar_regras
from .senhas import obter_senha_banco, obter_senhas_salvas, salvar_senha_banco

logger = logging.getLogger(__name__)


class FaturaDuplicada(ErroImportacao):
    def __init__(self, fatura: Fatura):
        self.fatura_id = fatura.pk
        super().__init__(
            f"Esta fatura já foi importada em {fatura.criado_em:%d/%m/%Y às %H:%M}."
        )


def _tmp_dir() -> Path:
    diretorio = Path(settings.BASE_DIR) / "dados" / "tmp"
    diretorio.mkdir(parents=True, exist_ok=True)
    return diretorio


def _apagar_arquivo(caminho: Path) -> None:
    try:
        caminho.unlink(missing_ok=True)
    except OSError:
        pass


def salvar_pdf_temporario(arquivo) -> tuple[Path, str, str]:
    """Salva o upload com nome aleatório e devolve caminho, token e hash."""
    conteudo = arquivo.read()
    if not conteudo:
        raise ErroImportacao("O arquivo enviado está vazio.")

    token = secrets.token_urlsafe(32)
    caminho = _tmp_dir() / f"{token}.pdf"
    temporario = caminho.with_suffix(".tmp")
    try:
        temporario.write_bytes(conteudo)
        temporario.replace(caminho)
    finally:
        _apagar_arquivo(temporario)
    hash_arquivo = hashlib.sha256(conteudo).hexdigest()
    return caminho, token, hash_arquivo


def limpar_temporarios_antigos(minutos: int = 15) -> None:
    """Remove PDFs pendentes abandonados há mais de ``minutos`` minutos."""
    limite = time.time() - minutos * 60
    for padrao in ("*.pdf", "*.tmp"):
        for arquivo in _tmp_dir().glob(padrao):
            try:
                if arquivo.stat().st_mtime < limite:
                    arquivo.unlink(missing_ok=True)
            except OSError:
                continue


def _titulo(nome: str) -> str:
    pequenas = {"de", "da", "do", "das", "dos", "e"}
    partes = nome.title().split()
    return " ".join(
        parte.lower() if indice > 0 and parte.lower() in pequenas else parte
        for indice, parte in enumerate(partes)
    )


def _cartao_padrao(extraida, cartao: Cartao | None, workspace: Workspace) -> Cartao:
    if cartao is not None:
        if cartao.workspace_id != workspace.id:
            raise ErroImportacao("O cartão selecionado não pertence a este espaço.")
        if cartao.banco != extraida.banco:
            raise ErroImportacao(
                f"O cartão selecionado é do {cartao.get_banco_display()}, "
                f"mas a fatura foi identificada como {extraida.banco.upper()}."
            )
        return cartao

    candidatos = Cartao.objects.filter(
        workspace=workspace, banco=extraida.banco, ativo=True
    )
    finais = {
        item.final_cartao
        for item in extraida.lancamentos
        if item.final_cartao
    }
    existente = candidatos.filter(final__in=finais).first() if finais else None
    if existente is None:
        existente = candidatos.first()
    if existente is not None:
        return existente

    nome = dict(Cartao.BANCOS).get(extraida.banco, "Cartão")
    return Cartao.objects.create(
        workspace=workspace,
        nome=nome,
        banco=extraida.banco,
        bandeira=extraida.bandeira or "",
        titular=extraida.titular or "",
    )


def _garantir_pessoa_titular(extraida, cartao: Cartao, workspace: Workspace) -> None:
    if not extraida.titular or Pessoa.objects.filter(workspace=workspace).exists():
        return
    pessoa = Pessoa.objects.create(workspace=workspace, nome=_titulo(extraida.titular))
    if not cartao.pessoa_padrao_id:
        cartao.pessoa_padrao = pessoa
        cartao.save(update_fields=["pessoa_padrao"])


def _candidatas_senha(
    senha: str | None, cartao: Cartao | None, workspace: Workspace
) -> list[str | None]:
    if senha:
        return [senha]

    candidatas: list[str | None] = [None]
    if cartao is not None:
        salva = obter_senha_banco(workspace, cartao.banco)
        if salva:
            candidatas.append(salva)
    candidatas.extend(senha for _, senha in obter_senhas_salvas(workspace))

    # Remove duplicatas sem alterar a ordem (None primeiro).
    vistas: set[str | None] = set()
    unicas: list[str | None] = []
    for candidata in candidatas:
        if candidata not in vistas:
            vistas.add(candidata)
            unicas.append(candidata)
    return unicas


def _extrair_com_senhas(
    caminho: Path,
    senha: str | None,
    cartao: Cartao | None,
    workspace: Workspace,
    lembrar_senha: bool,
):
    ultimo_erro: PdfProtegido | None = None
    for candidata in _candidatas_senha(senha, cartao, workspace):
        def on_banco_detectado(banco: str, senha_usada=candidata) -> None:
            if lembrar_senha and senha_usada:
                salvar_senha_banco(workspace, banco, senha_usada)

        try:
            return extrair(
                caminho,
                senha=candidata,
                on_banco_detectado=on_banco_detectado,
            )
        except PdfProtegido as exc:
            ultimo_erro = exc

    if ultimo_erro is not None:
        raise ultimo_erro
    raise PdfProtegido(
        "Este PDF está protegido por senha. Informe a senha para importar a fatura."
    )


def importar_pdf(
    arquivo,
    senha: str | None = None,
    cartao: Cartao | None = None,
    lembrar_senha: bool = False,
    workspace: Workspace | None = None,
) -> Fatura:
    """Compatibilidade para importação direta de um arquivo enviado."""
    caminho, _, hash_arquivo = salvar_pdf_temporario(arquivo)
    try:
        return importar_pdf_de_caminho(
            caminho,
            senha=senha,
            cartao=cartao,
            hash_sha256=hash_arquivo,
            lembrar_senha=lembrar_senha,
            workspace=workspace,
        )
    finally:
        _apagar_arquivo(caminho)


def importar_pdf_de_caminho(
    caminho: str | Path,
    senha: str | None = None,
    cartao: Cartao | None = None,
    hash_sha256: str | None = None,
    lembrar_senha: bool = False,
    workspace: Workspace | None = None,
) -> Fatura:
    """Importa um PDF já salvo temporariamente (fluxo com token)."""
    if workspace is None:
        raise ErroImportacao("Workspace obrigatório para importar uma fatura.")
    caminho = Path(caminho)
    conteudo = caminho.read_bytes()
    if not conteudo:
        raise ErroImportacao("O arquivo enviado está vazio.")

    hash_arquivo = hash_sha256 or hashlib.sha256(conteudo).hexdigest()
    existente = Fatura.objects.filter(
        workspace=workspace, hash_sha256=hash_arquivo
    ).first()
    if existente is not None:
        raise FaturaDuplicada(existente)

    extraida, parser = _extrair_com_senhas(
        caminho,
        senha=senha,
        cartao=cartao,
        workspace=workspace,
        lembrar_senha=lembrar_senha,
    )
    try:
        return _persistir_importacao(
            extraida,
            parser,
            conteudo,
            hash_arquivo,
            cartao,
            workspace,
        )
    except IntegrityError as exc:
        existente = Fatura.objects.filter(
            workspace=workspace, hash_sha256=hash_arquivo
        ).first()
        if existente is not None:
            raise FaturaDuplicada(existente) from exc
        raise


@transaction.atomic
def _persistir_importacao(
    extraida,
    parser,
    conteudo: bytes,
    hash_arquivo: str,
    cartao: Cartao | None,
    workspace: Workspace,
) -> Fatura:
    cartao = _cartao_padrao(extraida, cartao, workspace)
    _garantir_pessoa_titular(extraida, cartao, workspace)

    competencia = extraida.competencia or (
        extraida.data_vencimento.strftime("%Y-%m")
        if extraida.data_vencimento
        else ""
    )

    fatura = Fatura(
        workspace=workspace,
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
        secoes_impressas=[
            {
                "nome": secao.nome,
                "subtotal": (
                    str(secao.subtotal) if secao.subtotal is not None else None
                ),
                "portador": secao.portador,
            }
            for secao in extraida.secoes
        ],
        status="revisao",
    )

    nome_arquivo = f"{parser.banco}-{competencia or 'sem-competencia'}.pdf"

    # A tela de revisão calcula a reconciliação em tempo real. Guardar a mensagem
    # aqui faria o aviso ficar desatualizado após editar o total ou os lançamentos.
    fatura.save()

    try:
        fatura.arquivo.save(nome_arquivo, ContentFile(conteudo), save=True)
        _registrar_lancamentos(fatura, extraida, cartao)
    except Exception:
        try:
            fatura.arquivo.delete(save=False)
        except Exception:
            pass
        raise

    return fatura


def _registrar_lancamentos(fatura: Fatura, extraida, cartao: Cartao) -> None:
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
        lancamentos.append(lancamento)

    regras = list(
        Regra.objects.filter(
            workspace_id=fatura.workspace_id, ativo=True
        ).select_related("categoria", "pessoa")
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


@transaction.atomic
def excluir_fatura(fatura: Fatura, workspace: Workspace | None = None) -> None:
    """Remove a fatura e seus registros; apaga o PDF após o commit."""
    if workspace is not None and fatura.workspace_id != workspace.id:
        raise ErroImportacao("A fatura não pertence a este espaço.")
    arquivo = fatura.arquivo
    fatura.delete()
    if not arquivo:
        return

    transaction.on_commit(lambda: remover_arquivo_fatura(arquivo))
