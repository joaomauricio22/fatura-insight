from __future__ import annotations

import hmac
import logging
import re
import time
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.conf import settings
from django.core.paginator import Paginator
from django.db import IntegrityError, connection, transaction
from django.db.models import Case, Count, F, Max, Q, Sum, Value, When
from django.http import FileResponse, Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .domain.juros import EntradaJuros, calcular
from .domain.valores import MESES_NOME, cores_barra
from .forms import (
    CORES_PADRAO,
    CartaoForm,
    CategoriaForm,
    FaturaCabecalhoForm,
    ImportarFaturaForm,
    PagamentoForm,
    PessoaForm,
    RegraForm,
    SenhaPdfForm,
)
from .models import Cartao, Categoria, Fatura, Lancamento, Pagamento, Pessoa, Rateio, Regra, TentativaPdf
from .middleware import workspace_atual
from .parsers.base import ErroImportacao, PdfProtegido
from .services.arquivos import abrir_arquivo_fatura
from .services.categorizacao import aplicar_regras_em_lote
from .services.importacao import (
    FaturaDuplicada,
    excluir_fatura as excluir_fatura_service,
    importar_pdf_de_caminho,
    limpar_temporarios_antigos,
    salvar_pdf_temporario,
)
from .services.senhas import (
    esquecer_senha_banco as remover_senha_banco,
    listar_bancos_com_senha,
)

logger = logging.getLogger(__name__)

ZERO = Decimal("0")
SESSION_PDF_PENDENTE = "pdf_pendente"
PRAZO_PDF_PENDENTE_SEGUNDOS = 15 * 60
MAX_TENTATIVAS_SENHA = 5
PADRAO_TOKEN_PDF = re.compile(r"^[A-Za-z0-9_-]{43}$")


def _preparar_barras(itens: list[dict], campo_cor: str) -> None:
    maior = max((abs(item["total"]) for item in itens), default=ZERO)
    for item in itens:
        item["pct"] = (
            round(float(abs(item["total"])) / float(maior) * 100, 1)
            if maior
            else 0
        )
        item["cor_inicio"], item["cor_fim"] = cores_barra(
            item[campo_cor], item["pct"]
        )


def _competencia_valida(valor: str) -> bool:
    return re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", valor) is not None


def _deslocar_competencia(competencia: str, delta: int) -> str:
    ano, mes = (int(parte) for parte in competencia.split("-"))
    indice = ano * 12 + (mes - 1) + delta
    return f"{indice // 12:04d}-{indice % 12 + 1:02d}"


def _rotulo_competencia(competencia: str) -> str:
    try:
        ano, mes = (int(parte) for parte in competencia.split("-"))
        return f"{MESES_NOME[mes]}/{ano}"
    except (ValueError, KeyError):
        return competencia


def _caminho_pdf_pendente(token: str):
    if not PADRAO_TOKEN_PDF.fullmatch(token):
        return None
    return Path(settings.BASE_DIR) / "dados" / "tmp" / f"{token}.pdf"


def _reservar_tentativa_hash(workspace, hash_arquivo: str) -> tuple[int, bool]:
    """Incrementa no banco e devolve ``(tentativas, bloqueado)``.

    Reset de expiração e incremento ocorrem no mesmo ``UPDATE`` atômico para
    evitar rajadas concorrentes exatamente no vencimento do prazo.
    """
    agora = timezone.now()
    limite = agora - timedelta(seconds=PRAZO_PDF_PENDENTE_SEGUNDOS)
    filtro = {"workspace": workspace, "hash_sha256": hash_arquivo}
    with transaction.atomic():
        TentativaPdf.objects.get_or_create(**filtro)
        TentativaPdf.objects.filter(**filtro).update(
            tentativas=Case(
                When(bloqueado_ate__gt=agora, then=F("tentativas")),
                When(atualizado_em__lt=limite, then=Value(1)),
                default=F("tentativas") + 1,
            ),
            atualizado_em=Case(
                When(bloqueado_ate__gt=agora, then=F("atualizado_em")),
                default=Value(agora),
            ),
            bloqueado_ate=Case(
                When(bloqueado_ate__gt=agora, then=F("bloqueado_ate")),
                default=Value(None),
            ),
        )
        objeto = TentativaPdf.objects.get(**filtro)
        bloqueado = bool(objeto.bloqueado_ate and objeto.bloqueado_ate > agora)
        return objeto.tentativas, bloqueado


def _marcar_cooldown_hash(workspace, hash_arquivo: str) -> None:
    TentativaPdf.objects.filter(
        workspace=workspace, hash_sha256=hash_arquivo
    ).update(
        bloqueado_ate=timezone.now() + timedelta(seconds=PRAZO_PDF_PENDENTE_SEGUNDOS)
    )


def _limpar_tentativas_hash(workspace, hash_arquivo: str) -> None:
    TentativaPdf.objects.filter(workspace=workspace, hash_sha256=hash_arquivo).delete()


def _negar_alteracao_duplicada(request, fatura_id: int):
    messages.error(request, "Esta fatura tornou-se duplicada e não pode ser alterada.")
    return redirect("fatura_detalhe", pk=fatura_id)


def _reservar_fatura_para_edicao(fatura_id: int) -> int:
    """Atualização condicional que também serializa a edição no SQLite."""
    return Fatura.objects.filter(pk=fatura_id).exclude(status="duplicada").update(
        atualizado_em=timezone.now()
    )


def _converter_id_filtro(valor: str) -> int | None:
    if not valor:
        return None
    if not valor.isascii() or not valor.isdigit():
        raise ValueError("ID inválido")
    numero = int(valor)
    if numero <= 0 or numero > 9_223_372_036_854_775_807:
        raise ValueError("ID fora do intervalo")
    return numero


def _remover_arquivo(caminho: Path | None) -> None:
    if caminho is None:
        return
    try:
        caminho.unlink(missing_ok=True)
    except OSError:
        pass


def _descartar_pdf_pendente(request) -> None:
    dados = request.session.get(SESSION_PDF_PENDENTE)
    if dados:
        token = dados.get("token", "")
        caminho = _caminho_pdf_pendente(token)
        if caminho is not None:
            _remover_arquivo(caminho)
    request.session.pop(SESSION_PDF_PENDENTE, None)


def _obter_pdf_pendente(request):
    dados = request.session.get(SESSION_PDF_PENDENTE)
    if not dados:
        return None
    criado_em = float(dados.get("criado_em", 0))
    if time.time() - criado_em > PRAZO_PDF_PENDENTE_SEGUNDOS:
        _descartar_pdf_pendente(request)
        return None
    caminho = _caminho_pdf_pendente(dados.get("token", ""))
    if caminho is None or not caminho.is_file():
        _descartar_pdf_pendente(request)
        return None
    return dados, caminho


def _redirecionar_seguro(
    request, destino: str | None, padrao: str
) -> HttpResponseRedirect:
    if destino and url_has_allowed_host_and_scheme(
        destino,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(destino)
    return redirect(padrao)


def dashboard(request):
    workspace = workspace_atual(request)
    sem_faturas = not Fatura.objects.filter(workspace=workspace).exclude(
        status="duplicada"
    ).exists()
    faturas = list(
        Fatura.objects.filter(workspace=workspace)
        .exclude(status="duplicada")
        .select_related("cartao")
        .order_by("-data_vencimento", "-criado_em")[:12]
    )
    hoje = timezone.localdate()
    em_atraso = []
    candidatos_atraso = (
        Fatura.objects.filter(
            workspace=workspace, status="confirmada", data_vencimento__lt=hoje
        )
        .select_related("cartao")
        .annotate(
            valor_pago_resumo=Sum("pagamentos__valor"),
            data_pagamento_resumo=Max("pagamentos__data"),
        )
    )
    for fatura in candidatos_atraso:
        if fatura.valor_total is None or fatura.data_vencimento is None:
            continue
        resultado = calcular(
            EntradaJuros(
                valor_total=fatura.valor_total,
                data_vencimento=fatura.data_vencimento,
                hoje=hoje,
                valor_pago=fatura.valor_pago_resumo or ZERO,
                data_pagamento=fatura.data_pagamento_resumo,
                taxa_rotativo_mes=fatura.taxa_rotativo_mes,
                taxa_atraso_mes=fatura.taxa_atraso_mes,
                taxa_mora_mes=fatura.taxa_mora_mes,
                multa_pct=fatura.multa_pct,
            )
        )
        if resultado.status in ("em_atraso", "parcial_em_atraso"):
            fatura.resultado = resultado
            em_atraso.append(fatura)
    total_encargos = sum(
        (f.resultado.total_encargos for f in em_atraso), ZERO
    )

    meses_disponiveis = [
        mes
        for mes in Fatura.objects.filter(workspace=workspace, status="confirmada")
        .exclude(competencia="")
        .values_list("competencia", flat=True)
        .distinct()
        .order_by("-competencia")
        if _competencia_valida(mes)
    ]
    mes_parametro = request.GET.get("mes", "").strip()
    if _competencia_valida(mes_parametro):
        mes_selecionado = mes_parametro
    elif meses_disponiveis:
        mes_selecionado = meses_disponiveis[0]
    elif (
        faturas
        and _competencia_valida(faturas[0].competencia or "")
    ):
        mes_selecionado = faturas[0].competencia
    else:
        hoje = timezone.localdate()
        mes_selecionado = f"{hoje.year:04d}-{hoje.month:02d}"

    mes_anterior = _deslocar_competencia(mes_selecionado, -1)
    rateios = Rateio.objects.filter(
        lancamento__fatura__workspace=workspace,
        lancamento__fatura__status="confirmada",
        lancamento__fatura__competencia=mes_selecionado,
    ).exclude(lancamento__tipo="pagamento")

    por_categoria = list(
        rateios.filter(categoria__isnull=False)
        .values("categoria_id", "categoria__nome", "categoria__cor")
        .annotate(total=Sum("valor"), qtd=Count("lancamento_id", distinct=True))
        .order_by("-total")[:10]
    )
    por_pessoa = list(
        rateios.filter(pessoa__isnull=False)
        .values("pessoa_id", "pessoa__nome", "pessoa__cor")
        .annotate(total=Sum("valor"), qtd=Count("lancamento_id", distinct=True))
        .order_by("-total")[:10]
    )
    _preparar_barras(por_categoria, "categoria__cor")
    _preparar_barras(por_pessoa, "pessoa__cor")

    total_gastos = rateios.aggregate(total=Sum("valor"))["total"] or ZERO
    total_anterior = (
        Rateio.objects.filter(
            lancamento__fatura__workspace=workspace,
            lancamento__fatura__status="confirmada",
            lancamento__fatura__competencia=mes_anterior,
        )
        .exclude(lancamento__tipo="pagamento")
        .aggregate(total=Sum("valor"))["total"]
        or ZERO
    )
    variacao = None
    sem_comparacao = bool(total_gastos and total_anterior <= ZERO)
    if total_anterior > ZERO:
        variacao = round(
            float((total_gastos - total_anterior) / total_anterior * 100), 1
        )

    sem_categoria = (
        rateios.filter(categoria__isnull=True).aggregate(total=Sum("valor"))["total"]
        or ZERO
    )
    qtd_lancamentos = (
        rateios.aggregate(qtd=Count("lancamento_id", distinct=True))["qtd"] or 0
    )

    meses_tendencia = [
        _deslocar_competencia(mes_selecionado, -offset) for offset in range(5, -1, -1)
    ]
    totais_tendencia = {
        item["lancamento__fatura__competencia"]: item["total"]
        for item in Rateio.objects.filter(
            lancamento__fatura__workspace=workspace,
            lancamento__fatura__status="confirmada",
            lancamento__fatura__competencia__in=meses_tendencia,
        )
        .exclude(lancamento__tipo="pagamento")
        .values("lancamento__fatura__competencia")
        .annotate(total=Sum("valor"))
    }
    maior_tendencia = max(
        (abs(total) for total in totais_tendencia.values()), default=ZERO
    )
    tendencia = []
    for competencia in meses_tendencia:
        total = totais_tendencia.get(competencia, ZERO)
        tendencia.append(
            {
                "competencia": competencia,
                "rotulo": _rotulo_competencia(competencia),
                "total": total,
                "pct": (
                    round(float(abs(total)) / float(maior_tendencia) * 100, 1)
                    if maior_tendencia
                    else 0
                ),
            }
        )

    transacoes_recentes = list(
        Lancamento.objects.filter(
            fatura__workspace=workspace,
            fatura__status="confirmada",
            fatura__competencia=mes_selecionado,
        )
        .exclude(tipo="pagamento")
        .select_related("fatura")
        .prefetch_related("rateios__categoria", "rateios__pessoa")
        .order_by("-data", "-id")[:8]
    )
    tem_confirmadas = Fatura.objects.filter(
        workspace=workspace, status="confirmada"
    ).exists()
    tem_confirmada_sem_competencia = Fatura.objects.filter(
        workspace=workspace, status="confirmada", competencia=""
    ).exists()
    contexto = {
        "faturas": faturas,
        "em_atraso": em_atraso,
        "total_encargos": total_encargos,
        "por_categoria": por_categoria,
        "por_pessoa": por_pessoa,
        "hoje": timezone.localdate(),
        "total_faturas": Fatura.objects.filter(workspace=workspace)
        .exclude(status="duplicada")
        .count(),
        "sem_faturas": sem_faturas,
        "sem_confirmadas": not tem_confirmadas,
        "sem_competencia": tem_confirmada_sem_competencia,
        "mes_selecionado": mes_selecionado,
        "mes_rotulo": _rotulo_competencia(mes_selecionado),
        "mes_anterior": mes_anterior,
        "mes_proximo": _deslocar_competencia(mes_selecionado, 1),
        "meses_disponiveis": meses_disponiveis,
        "meses_opcoes": [
            {"valor": mes, "rotulo": _rotulo_competencia(mes)}
            for mes in meses_disponiveis
        ],
        "total_gastos": total_gastos,
        "total_anterior": total_anterior,
        "variacao": variacao,
        "sem_comparacao": sem_comparacao,
        "variacao_abs": abs(variacao) if variacao is not None else None,
        "sem_categoria": sem_categoria,
        "qtd_lancamentos": qtd_lancamentos,
        "top_categoria": por_categoria[0] if por_categoria else None,
        "tendencia": tendencia,
        "transacoes_recentes": transacoes_recentes,
    }
    return render(request, "faturas/dashboard.html", contexto)


def importar(request):
    workspace = workspace_atual(request)
    limpar_temporarios_antigos()
    form = ImportarFaturaForm(
        request.POST or None, request.FILES or None, workspace=workspace
    )
    if request.method == "POST" and form.is_valid():
        pendente_atual = request.session.get(SESSION_PDF_PENDENTE)
        try:
            caminho, token, hash_arquivo = salvar_pdf_temporario(
                form.cleaned_data["arquivo"]
            )
        except ErroImportacao as exc:
            messages.error(request, str(exc))
        else:
            cartao_id_novo = (
                form.cleaned_data["cartao"].pk
                if form.cleaned_data.get("cartao")
                else None
            )
            mesmo_cartao = (
                pendente_atual
                and pendente_atual.get("cartao_id") == cartao_id_novo
            )
            if (
                pendente_atual
                and pendente_atual.get("hash_sha256") == hash_arquivo
                and mesmo_cartao
                and not form.cleaned_data.get("senha")
                and _obter_pdf_pendente(request) is not None
            ):
                _remover_arquivo(caminho)
                return redirect("informar_senha_pdf")
            _descartar_pdf_pendente(request)
            tentativas_hash, bloqueado = _reservar_tentativa_hash(
                workspace, hash_arquivo
            )
            if bloqueado or tentativas_hash > MAX_TENTATIVAS_SENHA:
                _marcar_cooldown_hash(workspace, hash_arquivo)
                _remover_arquivo(caminho)
                messages.error(
                    request,
                    "Muitas tentativas para este PDF. Aguarde 15 minutos antes de tentar novamente.",
                )
                return redirect("importar")
            try:
                fatura = importar_pdf_de_caminho(
                    caminho,
                    senha=form.cleaned_data.get("senha") or None,
                    cartao=form.cleaned_data.get("cartao"),
                    hash_sha256=hash_arquivo,
                    lembrar_senha=form.cleaned_data.get("lembrar_senha", False),
                    workspace=workspace,
                )
            except FaturaDuplicada as exc:
                _remover_arquivo(caminho)
                _limpar_tentativas_hash(workspace, hash_arquivo)
                messages.warning(request, str(exc))
                return redirect("fatura_detalhe", pk=exc.fatura_id)
            except PdfProtegido:
                request.session[SESSION_PDF_PENDENTE] = {
                    "token": token,
                    "nome": form.cleaned_data["arquivo"].name,
                    "cartao_id": cartao_id_novo,
                    "hash_sha256": hash_arquivo,
                    "criado_em": time.time(),
                    "tentativas": tentativas_hash,
                }
                return redirect("informar_senha_pdf")
            except ErroImportacao as exc:
                _remover_arquivo(caminho)
                _limpar_tentativas_hash(workspace, hash_arquivo)
                messages.error(request, str(exc))
            else:
                _remover_arquivo(caminho)
                _limpar_tentativas_hash(workspace, hash_arquivo)
                messages.success(
                    request,
                    "Fatura importada. Confira os dados e os lançamentos antes de confirmar.",
                )
                return redirect("revisar_fatura", pk=fatura.pk)

    contexto = {
        "form": form,
        "senhas_salvas": listar_bancos_com_senha(workspace),
        "faturas_importadas": Fatura.objects.filter(workspace=workspace)
        .select_related("cartao")
        .order_by("-criado_em")[:20],
    }
    return render(request, "faturas/importar.html", contexto)


def informar_senha_pdf(request):
    workspace = workspace_atual(request)
    limpar_temporarios_antigos()
    pendente = _obter_pdf_pendente(request)
    if pendente is None:
        messages.warning(
            request,
            "O PDF pendente expirou ou não está mais disponível. Envie o arquivo novamente.",
        )
        return redirect("importar")

    dados, caminho = pendente
    form = SenhaPdfForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        hash_arquivo = dados.get("hash_sha256", "")
        tentativas, bloqueado = _reservar_tentativa_hash(workspace, hash_arquivo)
        if bloqueado or tentativas > MAX_TENTATIVAS_SENHA:
            _marcar_cooldown_hash(workspace, hash_arquivo)
            _descartar_pdf_pendente(request)
            messages.error(
                request,
                "Número máximo de tentativas atingido. Aguarde 15 minutos antes de tentar novamente.",
            )
            return redirect("importar")

        dados["tentativas"] = tentativas
        request.session[SESSION_PDF_PENDENTE] = dados
        cartao = (
            Cartao.objects.filter(
                workspace=workspace, pk=dados.get("cartao_id"), ativo=True
            ).first()
            if dados.get("cartao_id")
            else None
        )
        try:
            fatura = importar_pdf_de_caminho(
                caminho,
                senha=form.cleaned_data["senha"],
                cartao=cartao,
                hash_sha256=hash_arquivo,
                lembrar_senha=form.cleaned_data.get("lembrar_senha", False),
                workspace=workspace,
            )
        except PdfProtegido:
            form.add_error("senha", "Senha incorreta. Confira e tente novamente.")
        except FaturaDuplicada as exc:
            _descartar_pdf_pendente(request)
            _limpar_tentativas_hash(workspace, hash_arquivo)
            messages.warning(request, str(exc))
            return redirect("fatura_detalhe", pk=exc.fatura_id)
        except ErroImportacao as exc:
            _descartar_pdf_pendente(request)
            _limpar_tentativas_hash(workspace, hash_arquivo)
            messages.error(request, str(exc))
            return redirect("importar")
        else:
            _descartar_pdf_pendente(request)
            _limpar_tentativas_hash(workspace, hash_arquivo)
            messages.success(
                request,
                "Fatura importada. Confira os dados e os lançamentos antes de confirmar.",
            )
            return redirect("revisar_fatura", pk=fatura.pk)

    tentativas = int(dados.get("tentativas", 0))
    contexto = {
        "form": form,
        "nome_arquivo": dados.get("nome", "PDF"),
        "cartao": (
            Cartao.objects.filter(
                workspace=workspace, pk=dados.get("cartao_id")
            ).first()
            if dados.get("cartao_id")
            else None
        ),
        "tentativas_restantes": MAX_TENTATIVAS_SENHA - tentativas,
    }
    return render(request, "faturas/senha_pdf.html", contexto)


@require_POST
def cancelar_senha_pdf(request):
    _descartar_pdf_pendente(request)
    messages.info(request, "Importação cancelada. O arquivo temporário foi removido.")
    return redirect("importar")


@require_POST
def esquecer_senha_banco(request, banco: str):
    nome = dict(Cartao.BANCOS).get(banco, banco)
    remover_senha_banco(workspace_atual(request), banco)
    messages.info(request, f"Senha salva do {nome} removida.")
    return redirect("importar")


@require_POST
def excluir_fatura(request, pk: int):
    workspace = workspace_atual(request)
    fatura = get_object_or_404(Fatura, pk=pk, workspace=workspace)
    descricao = f"{fatura.get_banco_display()} {fatura.mes_referencia}"
    excluir_fatura_service(fatura, workspace)
    messages.success(request, f"Fatura {descricao} removida.")
    return redirect("importar")


def revisar_fatura(request, pk: int):
    workspace = workspace_atual(request)
    fatura = get_object_or_404(
        Fatura.objects.select_related("cartao"), pk=pk, workspace=workspace
    )
    if fatura.status == "duplicada":
        messages.warning(
            request,
            "Esta fatura está marcada como duplicada e não pode ser alterada.",
        )
        return redirect("fatura_detalhe", pk=fatura.pk)

    if request.method == "POST":
        acao = request.POST.get("acao", "salvar")
        if acao == "confirmar":
            alteradas = Fatura.objects.filter(pk=fatura.pk).exclude(
                status="duplicada"
            ).update(status="confirmada")
            if not alteradas:
                return _negar_alteracao_duplicada(request, fatura.pk)
            messages.success(request, "Fatura confirmada. Agora você pode categorizar os gastos.")
            return redirect("fatura_detalhe", pk=fatura.pk)
        if acao == "excluir_lancamento":
            try:
                lancamento_id = _converter_id_filtro(
                    request.POST.get("lancamento", "")
                )
            except ValueError:
                messages.warning(request, "Lançamento inválido.")
                return redirect("revisar_fatura", pk=fatura.pk)
            if lancamento_id is None:
                messages.warning(request, "Informe o lançamento a remover.")
                return redirect("revisar_fatura", pk=fatura.pk)
            with transaction.atomic():
                if not _reservar_fatura_para_edicao(fatura.pk):
                    return _negar_alteracao_duplicada(request, fatura.pk)
                apagados, _ = Lancamento.objects.filter(
                    pk=lancamento_id,
                    fatura_id=fatura.pk,
                ).delete()
            if not apagados:
                messages.warning(request, "Lançamento não encontrado nesta fatura.")
                return redirect("revisar_fatura", pk=fatura.pk)
            messages.info(request, "Lançamento removido da fatura.")
            return redirect("revisar_fatura", pk=fatura.pk)

        form = FaturaCabecalhoForm(request.POST, instance=fatura, workspace=workspace)
        if form.is_valid():
            alteradas = Fatura.objects.filter(pk=fatura.pk).exclude(
                status="duplicada"
            ).update(**form.cleaned_data)
            if not alteradas:
                return _negar_alteracao_duplicada(request, fatura.pk)
            messages.success(request, "Dados da fatura atualizados.")
            return redirect("revisar_fatura", pk=fatura.pk)
    else:
        form = FaturaCabecalhoForm(instance=fatura, workspace=workspace)

    lancamentos = fatura.lancamentos.all()
    soma_lancamentos = (
        fatura.lancamentos.exclude(tipo="pagamento").aggregate(
            total=Sum("valor")
        )["total"]
        or ZERO
    )
    soma_pagamentos = -(
        fatura.lancamentos.filter(tipo="pagamento").aggregate(
            total=Sum("valor")
        )["total"]
        or ZERO
    )
    total_calculado = (fatura.saldo_anterior or ZERO) + soma_lancamentos - soma_pagamentos
    diferenca = (
        fatura.valor_total - total_calculado
        if fatura.valor_total is not None
        else ZERO
    )
    total_dentro_tolerancia = (
        fatura.valor_total is not None and abs(diferenca) <= Decimal("0.05")
    )
    avisos_secoes = fatura.avisos_reconciliacao_secoes()
    reconciliado = total_dentro_tolerancia and not avisos_secoes
    contexto = {
        "fatura": fatura,
        "form": form,
        "lancamentos": lancamentos,
        "reconciliado": reconciliado,
        "diferenca": diferenca,
        "total_calculado": total_calculado,
        "total_dentro_tolerancia": total_dentro_tolerancia,
        "avisos_secoes": avisos_secoes,
        "soma_lancamentos": soma_lancamentos,
        "soma_pagamentos": soma_pagamentos,
        "pdf_url": (
            reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo])
            + "?inline=1"
            if fatura.arquivo
            else None
        ),
    }
    return render(request, "faturas/revisar.html", contexto)


@require_GET
def baixar_fatura(request, pk: int, token: str):
    fatura = get_object_or_404(Fatura, pk=pk, workspace=workspace_atual(request))
    if not hmac.compare_digest(str(fatura.token_arquivo), str(token)):
        raise Http404("Arquivo não encontrado.")
    if not fatura.arquivo:
        raise Http404("Arquivo não encontrado.")
    try:
        stream = abrir_arquivo_fatura(fatura)
    except (FileNotFoundError, OSError):
        raise Http404("Arquivo não encontrado.")

    nome = f"{fatura.banco_detectado or 'fatura'}-{fatura.competencia or 'sem-competencia'}.pdf"
    inline = request.GET.get("inline") == "1"
    resposta = FileResponse(
        stream,
        as_attachment=not inline,
        filename=nome,
        content_type="application/pdf",
    )
    if inline:
        resposta["X-Frame-Options"] = "SAMEORIGIN"
    return resposta


def fatura_detalhe(request, pk: int):
    workspace = workspace_atual(request)
    fatura = get_object_or_404(
        Fatura.objects.select_related("cartao"), pk=pk, workspace=workspace
    )
    resultado = fatura.resultado_juros()
    projecoes = (
        fatura.projecoes_juros()
        if resultado
        and resultado.em_atraso
        and resultado.status != "paga_com_atraso"
        else []
    )
    hoje = timezone.localdate()
    dias_para_vencer = (
        (fatura.data_vencimento - hoje).days if fatura.data_vencimento else 0
    )

    rateios = (
        Rateio.objects.filter(lancamento__fatura=fatura)
        .exclude(lancamento__tipo="pagamento")
        .select_related("categoria", "pessoa")
    )
    por_categoria = list(
        rateios.filter(categoria__isnull=False)
        .values("categoria_id", "categoria__nome", "categoria__cor")
        .annotate(total=Sum("valor"), qtd=Count("lancamento_id", distinct=True))
        .order_by("-total")
    )
    por_pessoa = list(
        rateios.filter(pessoa__isnull=False)
        .values("pessoa_id", "pessoa__nome", "pessoa__cor")
        .annotate(total=Sum("valor"), qtd=Count("lancamento_id", distinct=True))
        .order_by("-total")
    )
    sem_categoria = (
        rateios.filter(categoria__isnull=True).aggregate(total=Sum("valor"))["total"]
        or ZERO
    )
    sem_pessoa = (
        rateios.filter(pessoa__isnull=True).aggregate(total=Sum("valor"))["total"]
        or ZERO
    )
    total_gastos = (
        fatura.lancamentos.exclude(tipo="pagamento").aggregate(total=Sum("valor"))[
            "total"
        ]
        or ZERO
    )

    _preparar_barras(por_categoria, "categoria__cor")
    _preparar_barras(por_pessoa, "pessoa__cor")

    contexto = {
        "fatura": fatura,
        "resultado": resultado,
        "projecoes": projecoes,
        "lancamentos": fatura.lancamentos.prefetch_related(
            "rateios__categoria", "rateios__pessoa"
        ),
        "categorias": Categoria.objects.filter(workspace=workspace),
        "pessoas": Pessoa.objects.filter(workspace=workspace),
        "por_categoria": por_categoria,
        "por_pessoa": por_pessoa,
        "sem_categoria": sem_categoria,
        "sem_pessoa": sem_pessoa,
        "total_gastos": total_gastos,
        "pagamentos": fatura.pagamentos.all(),
        "pagamento_form": PagamentoForm(),
        "reconciliado": fatura.reconciliado,
        "diferenca": fatura.diferenca_reconciliacao,
        "avisos_secoes": fatura.avisos_reconciliacao_secoes(),
        "hoje": hoje,
        "dias_para_vencer": dias_para_vencer,
    }
    return render(request, "faturas/detalhe.html", contexto)


def _aplicar_categorizacao(request, lancamento: Lancamento, rateio: Rateio | None, mensagem: str):
    workspace = workspace_atual(request)
    if lancamento.fatura.status == "duplicada":
        messages.error(request, "Não é possível categorizar lançamentos de fatura duplicada.")
        return redirect("fatura_detalhe", pk=lancamento.fatura_id)

    try:
        categoria_numero = _converter_id_filtro(
            request.POST.get("categoria", "")
        )
        pessoa_numero = _converter_id_filtro(request.POST.get("pessoa", ""))
    except ValueError:
        messages.error(request, "Categoria ou pessoa inválida.")
        return redirect("fatura_detalhe", pk=lancamento.fatura_id)

    if categoria_numero and not Categoria.objects.filter(
        workspace=workspace, pk=categoria_numero
    ).exists():
        messages.error(request, "A categoria selecionada não existe mais.")
        return redirect("fatura_detalhe", pk=lancamento.fatura_id)
    if pessoa_numero and not Pessoa.objects.filter(
        workspace=workspace, pk=pessoa_numero
    ).exists():
        messages.error(request, "A pessoa selecionada não existe mais.")
        return redirect("fatura_detalhe", pk=lancamento.fatura_id)

    try:
        with transaction.atomic():
            if not _reservar_fatura_para_edicao(lancamento.fatura_id):
                return _negar_alteracao_duplicada(request, lancamento.fatura_id)
            if rateio is None:
                rateio = Rateio.objects.create(
                    lancamento=lancamento, valor=lancamento.valor
                )
            rateio.categoria_id = categoria_numero
            rateio.pessoa_id = pessoa_numero
            rateio.save(update_fields=["categoria", "pessoa"])

            if (
                request.POST.get("criar_regra")
                and lancamento.estabelecimento
                and (categoria_numero or pessoa_numero)
            ):
                regra = Regra.objects.filter(
                    workspace=workspace,
                    tipo="contem",
                    padrao__iexact=lancamento.estabelecimento,
                ).first()
                if regra is None:
                    regra = Regra(
                        workspace=workspace,
                        tipo="contem",
                        padrao=lancamento.estabelecimento,
                        nome=f"Auto: {lancamento.estabelecimento}",
                        prioridade=10,
                    )
                regra.categoria_id = categoria_numero
                regra.pessoa_id = pessoa_numero
                regra.ativo = True
                regra.save()
                criou_regra = True
            else:
                criou_regra = False
    except IntegrityError:
        messages.error(
            request,
            "A categoria ou pessoa foi removida durante a operação. Tente novamente.",
        )
        return redirect("fatura_detalhe", pk=lancamento.fatura_id)

    if criou_regra:
        messages.success(
            request,
            f"{mensagem} Regra salva para “{lancamento.estabelecimento}”.",
        )
    else:
        messages.success(request, mensagem)

    padrao = reverse("fatura_detalhe", args=[lancamento.fatura_id])
    return _redirecionar_seguro(request, request.POST.get("next"), padrao)


@require_POST
def categorizar_lancamento(request, pk: int):
    lancamento = get_object_or_404(
        Lancamento.objects.select_related("fatura"),
        pk=pk,
        fatura__workspace=workspace_atual(request),
    )
    return _aplicar_categorizacao(
        request,
        lancamento,
        lancamento.rateios.first(),
        "Lançamento atualizado.",
    )


@require_POST
def categorizar_rateio(request, pk: int):
    rateio = get_object_or_404(
        Rateio.objects.select_related("lancamento__fatura"),
        pk=pk,
        lancamento__fatura__workspace=workspace_atual(request),
    )
    return _aplicar_categorizacao(
        request,
        rateio.lancamento,
        rateio,
        "Parcela atualizada.",
    )


@require_POST
def registrar_pagamento(request, pk: int):
    fatura = get_object_or_404(Fatura, pk=pk, workspace=workspace_atual(request))
    if fatura.status == "duplicada":
        messages.error(request, "Não é possível registrar pagamentos em fatura duplicada.")
        return redirect("fatura_detalhe", pk=pk)
    form = PagamentoForm(request.POST)
    if form.is_valid():
        pagamento = form.save(commit=False)
        with transaction.atomic():
            if not _reservar_fatura_para_edicao(pk):
                return _negar_alteracao_duplicada(request, pk)
            pagamento.fatura = fatura
            pagamento.save()
        messages.success(request, "Pagamento registrado.")
    else:
        messages.error(request, "Não foi possível registrar o pagamento. Confira os campos.")
    return redirect("fatura_detalhe", pk=pk)


@require_POST
def excluir_pagamento(request, pk: int):
    pagamento = get_object_or_404(
        Pagamento.objects.select_related("fatura"),
        pk=pk,
        fatura__workspace=workspace_atual(request),
    )
    if pagamento.fatura.status == "duplicada":
        messages.error(request, "Não é possível alterar pagamentos de fatura duplicada.")
        return redirect("fatura_detalhe", pk=pagamento.fatura_id)
    fatura_id = pagamento.fatura_id
    with transaction.atomic():
        if not _reservar_fatura_para_edicao(fatura_id):
            return _negar_alteracao_duplicada(request, fatura_id)
        pagamento.delete()
    messages.info(request, "Pagamento removido.")
    return redirect("fatura_detalhe", pk=fatura_id)


@require_POST
def reabrir_fatura(request, pk: int):
    fatura = get_object_or_404(Fatura, pk=pk, workspace=workspace_atual(request))
    if fatura.status == "duplicada":
        messages.error(request, "Faturas duplicadas não podem ser reabertas.")
        return redirect("fatura_detalhe", pk=fatura.pk)
    alteradas = Fatura.objects.filter(pk=fatura.pk).exclude(
        status="duplicada"
    ).update(status="revisao")
    if not alteradas:
        return _negar_alteracao_duplicada(request, fatura.pk)
    messages.info(request, "Fatura reaberta para revisão.")
    return redirect("revisar_fatura", pk=pk)


def lancamentos(request):
    workspace = workspace_atual(request)
    consulta = (
        Lancamento.objects.filter(fatura__workspace=workspace)
        .exclude(fatura__status="duplicada")
        .select_related("fatura__cartao")
        .prefetch_related("rateios__categoria", "rateios__pessoa")
        .order_by("-data", "-id")
    )

    busca = request.GET.get("q", "").strip()
    categoria_id = request.GET.get("categoria", "").strip()
    pessoa_id = request.GET.get("pessoa", "").strip()
    fatura_id = request.GET.get("fatura", "").strip()
    competencia = request.GET.get("competencia", "").strip()
    banco = request.GET.get("banco", "").strip()
    cartao_id = request.GET.get("cartao", "").strip()
    status = request.GET.get("status", "").strip()
    somente_gastos = request.GET.get("somente_gastos", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    filtro_invalido = False

    try:
        categoria_numero = _converter_id_filtro(categoria_id)
        pessoa_numero = _converter_id_filtro(pessoa_id)
        fatura_numero = _converter_id_filtro(fatura_id)
        cartao_numero = (
            None if cartao_id in ("", "sem") else _converter_id_filtro(cartao_id)
        )
    except ValueError:
        filtro_invalido = True
        categoria_numero = pessoa_numero = fatura_numero = cartao_numero = None

    bancos_validos = dict(Cartao.BANCOS)
    if banco and banco not in bancos_validos:
        filtro_invalido = True
    if status not in ("", "revisao", "confirmada"):
        filtro_invalido = True
    if somente_gastos not in ("", "0", "1"):
        filtro_invalido = True
    if competencia and not _competencia_valida(competencia):
        filtro_invalido = True
    tipos_validos = {valor for valor, _ in Lancamento.TIPOS}
    if tipo and tipo not in tipos_validos:
        filtro_invalido = True

    if filtro_invalido:
        consulta = consulta.none()

    if busca:
        consulta = consulta.filter(
            Q(descricao_original__icontains=busca)
            | Q(estabelecimento__icontains=busca)
        )
    filtros_rateio = {}
    if categoria_numero is not None:
        filtros_rateio["rateios__categoria_id"] = categoria_numero
    if pessoa_numero is not None:
        filtros_rateio["rateios__pessoa_id"] = pessoa_numero
    if filtros_rateio:
        consulta = consulta.filter(**filtros_rateio)
    if fatura_numero is not None:
        consulta = consulta.filter(fatura_id=fatura_numero)
    if _competencia_valida(competencia):
        consulta = consulta.filter(fatura__competencia=competencia)
    if status in ("revisao", "confirmada"):
        consulta = consulta.filter(fatura__status=status)
    if somente_gastos == "1":
        consulta = consulta.exclude(tipo="pagamento")
    if banco in bancos_validos:
        consulta = consulta.filter(
            Q(fatura__cartao__banco=banco)
            | Q(fatura__cartao__isnull=True, fatura__banco_detectado=banco)
        )
    if cartao_id == "sem":
        consulta = consulta.filter(fatura__cartao__isnull=True)
    elif cartao_numero is not None:
        consulta = consulta.filter(fatura__cartao_id=cartao_numero)
    if tipo:
        consulta = consulta.filter(tipo=tipo)
    if categoria_numero is not None or pessoa_numero is not None:
        consulta = consulta.distinct()

    paginador = Paginator(consulta, 50)
    pagina = paginador.get_page(request.GET.get("page"))

    for lancamento in pagina:
        rateios = list(lancamento.rateios.all())
        if filtros_rateio:
            exibidos = [
                rateio
                for rateio in rateios
                if (
                    categoria_numero is None
                    or rateio.categoria_id == categoria_numero
                )
                and (
                    pessoa_numero is None
                    or rateio.pessoa_id == pessoa_numero
                )
            ]
            valor_exibido = sum(
                (rateio.valor for rateio in exibidos), ZERO
            )
            lancamento.valor_parcial = bool(
                exibidos and valor_exibido != lancamento.valor
            )
        else:
            exibidos = rateios
            valor_exibido = lancamento.valor
            lancamento.valor_parcial = False
        lancamento.rateios_exibicao = exibidos
        lancamento.valor_exibicao = valor_exibido

    faturas_disponiveis = list(
        Fatura.objects.filter(workspace=workspace)
        .exclude(status="duplicada")
        .select_related("cartao")
        .order_by("-data_vencimento", "-criado_em")[:50]
    )
    if fatura_numero and not any(
        fatura.pk == fatura_numero for fatura in faturas_disponiveis
    ):
        selecionada = Fatura.objects.filter(
            workspace=workspace,
            pk=fatura_numero,
            status__in=["revisao", "confirmada"],
        ).select_related("cartao").first()
        if selecionada is not None:
            faturas_disponiveis.append(selecionada)

    competencias_disponiveis = [
        mes
        for mes in Fatura.objects.filter(workspace=workspace)
        .exclude(status="duplicada")
        .exclude(competencia="")
        .values_list("competencia", flat=True)
        .distinct()
        .order_by("-competencia")
        if _competencia_valida(mes)
    ]

    contexto = {
        "pagina": pagina,
        "busca": busca,
        "categoria_id": categoria_id,
        "pessoa_id": pessoa_id,
        "fatura_id": fatura_id,
        "competencia": competencia,
        "competencias_disponiveis": competencias_disponiveis,
        "banco": banco,
        "bancos": Cartao.BANCOS,
        "cartao_id": cartao_id,
        "status": status,
        "somente_gastos": somente_gastos,
        "erro_filtro": filtro_invalido,
        "tipo": tipo,
        "categorias": Categoria.objects.filter(workspace=workspace),
        "pessoas": Pessoa.objects.filter(workspace=workspace),
        "cartoes": Cartao.objects.filter(workspace=workspace),
        "faturas_disponiveis": faturas_disponiveis,
        "tipos": Lancamento.TIPOS,
        "total": consulta.count(),
    }
    return render(request, "faturas/lancamentos.html", contexto)


def cartoes(request):
    workspace = workspace_atual(request)
    form = CartaoForm(request.POST or None, workspace=workspace)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Cartão salvo.")
        return redirect("cartoes")

    contexto = {
        "form": form,
        "cartoes": Cartao.objects.filter(workspace=workspace)
        .select_related("pessoa_padrao")
        .annotate(qtd_faturas=Count("faturas")),
    }
    return render(request, "faturas/cartoes.html", contexto)


def categorias(request):
    workspace = workspace_atual(request)
    form = CategoriaForm(request.POST or None, workspace=workspace)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Categoria criada.")
        return redirect("categorias")

    contexto = {
        "form": form,
        "categorias": Categoria.objects.filter(workspace=workspace).annotate(
            qtd=Count("rateios")
        ),
        "paleta_cores": CORES_PADRAO,
        "rotulo_previa": "Nova categoria",
    }
    return render(request, "faturas/categorias.html", contexto)


@require_POST
def excluir_categoria(request, pk: int):
    categoria = get_object_or_404(
        Categoria, pk=pk, workspace=workspace_atual(request)
    )
    if categoria.rateios.exists():
        messages.error(
            request,
            f"A categoria “{categoria.nome}” está em uso e não pode ser excluída.",
        )
    else:
        categoria.delete()
        messages.info(request, "Categoria excluída.")
    return redirect("categorias")


def _contexto_pessoas(form, workspace, pessoa_em_edicao=None):
    return {
        "form": form,
        "pessoas": Pessoa.objects.filter(workspace=workspace).annotate(
            qtd=Count("rateios")
        ),
        "paleta_cores": CORES_PADRAO,
        "pessoa_em_edicao": pessoa_em_edicao,
        "item_em_edicao": pessoa_em_edicao,
        "rotulo_previa": "Nova pessoa",
    }


def pessoas(request):
    workspace = workspace_atual(request)
    form = PessoaForm(request.POST or None, workspace=workspace)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Pessoa cadastrada.")
        return redirect("pessoas")

    return render(
        request, "faturas/pessoas.html", _contexto_pessoas(form, workspace)
    )


def editar_pessoa(request, pk: int):
    workspace = workspace_atual(request)
    pessoa = get_object_or_404(Pessoa, pk=pk, workspace=workspace)
    form = PessoaForm(request.POST or None, instance=pessoa, workspace=workspace)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Pessoa atualizada.")
        return redirect("pessoas")

    return render(
        request,
        "faturas/pessoas.html",
        _contexto_pessoas(form, workspace, pessoa_em_edicao=pessoa),
    )


@require_POST
def excluir_pessoa(request, pk: int):
    pessoa = get_object_or_404(Pessoa, pk=pk, workspace=workspace_atual(request))
    if pessoa.rateios.exists():
        messages.error(
            request,
            f"A pessoa “{pessoa.nome}” está em uso e não pode ser excluída.",
        )
    else:
        pessoa.delete()
        messages.info(request, "Pessoa excluída.")
    return redirect("pessoas")


def regras(request):
    workspace = workspace_atual(request)
    form = RegraForm(request.POST or None, workspace=workspace)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Regra salva.")
        return redirect("regras")

    contexto = {
        "form": form,
        "regras": Regra.objects.filter(workspace=workspace).select_related(
            "categoria", "pessoa", "cartao"
        ),
    }
    return render(request, "faturas/regras.html", contexto)


@require_POST
def excluir_regra(request, pk: int):
    regra = get_object_or_404(Regra, pk=pk, workspace=workspace_atual(request))
    regra.delete()
    messages.info(request, "Regra excluída.")
    return redirect("regras")


@require_POST
def aplicar_regras_agora(request):
    quantidade = aplicar_regras_em_lote(workspace_atual(request))
    if quantidade:
        messages.success(
            request,
            f"Regras aplicadas a {quantidade} lançamento(s) sem categoria.",
        )
    else:
        messages.info(request, "Nenhum lançamento precisou de ajuste.")
    return redirect("regras")


@login_not_required
@require_GET
def saude(request):
    """Verificação de saúde com acesso ao banco.

    Fica fora do login para poder ser usada por monitoramento externo. Não
    expõe dados da aplicação: a resposta tem apenas o estado geral.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001 - qualquer falha indica banco indisponível
        logger.warning("Verificação de saúde: banco indisponível.", exc_info=True)
        return JsonResponse(
            {"status": "erro", "banco": "indisponivel"},
            status=503,
        )

    return JsonResponse({"status": "ok", "banco": "ok"})

