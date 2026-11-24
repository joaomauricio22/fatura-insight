from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .domain.valores import formatar_moeda
from .forms import (
    CartaoForm,
    CategoriaForm,
    FaturaCabecalhoForm,
    ImportarFaturaForm,
    PagamentoForm,
    PessoaForm,
    RegraForm,
)
from .models import Cartao, Categoria, Fatura, Lancamento, Pagamento, Pessoa, Rateio, Regra
from .parsers.base import ErroImportacao
from .services.categorizacao import aplicar_regras_em_lote
from .services.importacao import FaturaDuplicada, importar_pdf

ZERO = Decimal("0")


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
    faturas = list(
        Fatura.objects.select_related("cartao").order_by("-data_vencimento", "-criado_em")[:12]
    )
    for fatura in faturas:
        fatura.resultado = fatura.resultado_juros()

    em_atraso = [
        f
        for f in faturas
        if f.resultado and f.resultado.status in ("em_atraso", "parcial_em_atraso")
    ]
    total_encargos = sum(
        (f.resultado.total_encargos for f in em_atraso), ZERO
    )

    rateios = Rateio.objects.filter(lancamento__fatura__status="confirmada")
    por_categoria = list(
        rateios.filter(categoria__isnull=False)
        .values("categoria__nome", "categoria__cor")
        .annotate(total=Sum("valor"))
        .order_by("-total")[:10]
    )
    por_pessoa = list(
        rateios.filter(pessoa__isnull=False)
        .values("pessoa__nome", "pessoa__cor")
        .annotate(total=Sum("valor"))
        .order_by("-total")[:10]
    )

    maior_categoria = max(
        (abs(item["total"]) for item in por_categoria), default=Decimal("0")
    )
    for item in por_categoria:
        item["pct"] = (
            round(float(abs(item["total"])) / float(maior_categoria) * 100, 1)
            if maior_categoria
            else 0
        )

    contexto = {
        "faturas": faturas,
        "em_atraso": em_atraso,
        "total_encargos": total_encargos,
        "por_categoria": por_categoria,
        "por_pessoa": por_pessoa,
        "hoje": timezone.localdate(),
        "total_faturas": Fatura.objects.count(),
    }
    return render(request, "faturas/dashboard.html", contexto)


def importar(request):
    form = ImportarFaturaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            fatura = importar_pdf(
                form.cleaned_data["arquivo"],
                senha=form.cleaned_data.get("senha") or None,
                cartao=form.cleaned_data.get("cartao"),
            )
        except FaturaDuplicada as exc:
            messages.warning(request, str(exc))
            return redirect("fatura_detalhe", pk=exc.fatura_id)
        except ErroImportacao as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                "Fatura importada. Confira os dados e os lançamentos antes de confirmar.",
            )
            return redirect("revisar_fatura", pk=fatura.pk)

    return render(request, "faturas/importar.html", {"form": form})


def revisar_fatura(request, pk: int):
    fatura = get_object_or_404(Fatura.objects.select_related("cartao"), pk=pk)

    if request.method == "POST":
        acao = request.POST.get("acao", "salvar")
        if acao == "confirmar":
            fatura.status = "confirmada"
            fatura.save(update_fields=["status"])
            messages.success(request, "Fatura confirmada. Agora você pode categorizar os gastos.")
            return redirect("fatura_detalhe", pk=fatura.pk)
        if acao == "excluir_lancamento":
            lancamento_id = request.POST.get("lancamento")
            Lancamento.objects.filter(pk=lancamento_id, fatura=fatura).delete()
            messages.info(request, "Lançamento removido da fatura.")
            return redirect("revisar_fatura", pk=fatura.pk)

        form = FaturaCabecalhoForm(request.POST, instance=fatura)
        if form.is_valid():
            form.save()
            messages.success(request, "Dados da fatura atualizados.")
            return redirect("revisar_fatura", pk=fatura.pk)
    else:
        form = FaturaCabecalhoForm(instance=fatura)

    lancamentos = fatura.lancamentos.prefetch_related(
        "rateios__categoria", "rateios__pessoa"
    )
    contexto = {
        "fatura": fatura,
        "form": form,
        "lancamentos": lancamentos,
        "reconciliado": fatura.reconciliado,
        "diferenca": fatura.diferenca_reconciliacao,
    }
    return render(request, "faturas/revisar.html", contexto)


def fatura_detalhe(request, pk: int):
    fatura = get_object_or_404(Fatura.objects.select_related("cartao"), pk=pk)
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
        .values("categoria__nome", "categoria__cor")
        .annotate(total=Sum("valor"))
        .order_by("-total")
    )
    por_pessoa = list(
        rateios.filter(pessoa__isnull=False)
        .values("pessoa__nome", "pessoa__cor")
        .annotate(total=Sum("valor"))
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

    maior_categoria = max(
        (abs(item["total"]) for item in por_categoria), default=ZERO
    )
    for item in por_categoria:
        item["pct"] = (
            round(float(abs(item["total"])) / float(maior_categoria) * 100, 1)
            if maior_categoria
            else 0
        )
    maior_pessoa = max((abs(item["total"]) for item in por_pessoa), default=ZERO)
    for item in por_pessoa:
        item["pct"] = (
            round(float(abs(item["total"])) / float(maior_pessoa) * 100, 1)
            if maior_pessoa
            else 0
        )

    contexto = {
        "fatura": fatura,
        "resultado": resultado,
        "projecoes": projecoes,
        "lancamentos": fatura.lancamentos.prefetch_related(
            "rateios__categoria", "rateios__pessoa"
        ),
        "categorias": Categoria.objects.all(),
        "pessoas": Pessoa.objects.all(),
        "por_categoria": por_categoria,
        "por_pessoa": por_pessoa,
        "sem_categoria": sem_categoria,
        "sem_pessoa": sem_pessoa,
        "total_gastos": total_gastos,
        "pagamentos": fatura.pagamentos.all(),
        "pagamento_form": PagamentoForm(),
        "reconciliado": fatura.reconciliado,
        "diferenca": fatura.diferenca_reconciliacao,
        "hoje": hoje,
        "dias_para_vencer": dias_para_vencer,
    }
    return render(request, "faturas/detalhe.html", contexto)


@require_POST
def categorizar_lancamento(request, pk: int):
    lancamento = get_object_or_404(
        Lancamento.objects.select_related("fatura"), pk=pk
    )
    rateio = lancamento.rateios.first()
    if rateio is None:
        rateio = Rateio.objects.create(lancamento=lancamento, valor=lancamento.valor)

    categoria_id = request.POST.get("categoria") or None
    pessoa_id = request.POST.get("pessoa") or None

    if categoria_id and not Categoria.objects.filter(pk=categoria_id).exists():
        categoria_id = None
    if pessoa_id and not Pessoa.objects.filter(pk=pessoa_id).exists():
        pessoa_id = None

    rateio.categoria_id = categoria_id
    rateio.pessoa_id = pessoa_id
    rateio.save(update_fields=["categoria", "pessoa"])

    if (
        request.POST.get("criar_regra")
        and lancamento.estabelecimento
        and (categoria_id or pessoa_id)
    ):
        regra = Regra.objects.filter(
            tipo="contem", padrao__iexact=lancamento.estabelecimento
        ).first()
        if regra is None:
            regra = Regra(
                tipo="contem",
                padrao=lancamento.estabelecimento,
                nome=f"Auto: {lancamento.estabelecimento}",
                prioridade=10,
            )
        regra.categoria_id = categoria_id
        regra.pessoa_id = pessoa_id
        regra.ativo = True
        regra.save()
        messages.success(
            request,
            f"Lançamento atualizado e regra salva para “{lancamento.estabelecimento}”.",
        )
    else:
        messages.success(request, "Lançamento atualizado.")

    padrao = reverse("fatura_detalhe", args=[lancamento.fatura_id])
    return _redirecionar_seguro(request, request.POST.get("next"), padrao)


@require_POST
def registrar_pagamento(request, pk: int):
    fatura = get_object_or_404(Fatura, pk=pk)
    form = PagamentoForm(request.POST)
    if form.is_valid():
        pagamento = form.save(commit=False)
        pagamento.fatura = fatura
        pagamento.save()
        messages.success(request, "Pagamento registrado.")
    else:
        messages.error(request, "Não foi possível registrar o pagamento. Confira os campos.")
    return redirect("fatura_detalhe", pk=pk)


@require_POST
def excluir_pagamento(request, pk: int):
    pagamento = get_object_or_404(Pagamento.objects.select_related("fatura"), pk=pk)
    fatura_id = pagamento.fatura_id
    pagamento.delete()
    messages.info(request, "Pagamento removido.")
    return redirect("fatura_detalhe", pk=fatura_id)


@require_POST
def reabrir_fatura(request, pk: int):
    fatura = get_object_or_404(Fatura, pk=pk)
    fatura.status = "revisao"
    fatura.save(update_fields=["status"])
    messages.info(request, "Fatura reaberta para revisão.")
    return redirect("revisar_fatura", pk=pk)


def lancamentos(request):
    consulta = (
        Lancamento.objects.select_related("fatura")
        .prefetch_related("rateios__categoria", "rateios__pessoa")
        .order_by("-data", "-id")
    )

    busca = request.GET.get("q", "").strip()
    categoria_id = request.GET.get("categoria", "").strip()
    pessoa_id = request.GET.get("pessoa", "").strip()
    tipo = request.GET.get("tipo", "").strip()

    if busca:
        consulta = consulta.filter(
            Q(descricao_original__icontains=busca)
            | Q(estabelecimento__icontains=busca)
        )
    if categoria_id:
        consulta = consulta.filter(rateios__categoria_id=categoria_id)
    if pessoa_id:
        consulta = consulta.filter(rateios__pessoa_id=pessoa_id)
    if tipo:
        consulta = consulta.filter(tipo=tipo)
    if categoria_id or pessoa_id:
        consulta = consulta.distinct()

    paginador = Paginator(consulta, 50)
    pagina = paginador.get_page(request.GET.get("page"))

    contexto = {
        "pagina": pagina,
        "busca": busca,
        "categoria_id": categoria_id,
        "pessoa_id": pessoa_id,
        "tipo": tipo,
        "categorias": Categoria.objects.all(),
        "pessoas": Pessoa.objects.all(),
        "tipos": Lancamento.TIPOS,
        "total": consulta.count(),
    }
    return render(request, "faturas/lancamentos.html", contexto)


def cartoes(request):
    form = CartaoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Cartão salvo.")
        return redirect("cartoes")

    contexto = {
        "form": form,
        "cartoes": Cartao.objects.select_related("pessoa_padrao").annotate(
            qtd_faturas=Count("faturas")
        ),
    }
    return render(request, "faturas/cartoes.html", contexto)


def categorias(request):
    form = CategoriaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Categoria criada.")
        return redirect("categorias")

    contexto = {
        "form": form,
        "categorias": Categoria.objects.annotate(qtd=Count("rateios")),
    }
    return render(request, "faturas/categorias.html", contexto)


@require_POST
def excluir_categoria(request, pk: int):
    categoria = get_object_or_404(Categoria, pk=pk)
    if categoria.rateios.exists():
        messages.error(
            request,
            f"A categoria “{categoria.nome}” está em uso e não pode ser excluída.",
        )
    else:
        categoria.delete()
        messages.info(request, "Categoria excluída.")
    return redirect("categorias")


def pessoas(request):
    form = PessoaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Pessoa cadastrada.")
        return redirect("pessoas")

    contexto = {
        "form": form,
        "pessoas": Pessoa.objects.annotate(qtd=Count("rateios")),
    }
    return render(request, "faturas/pessoas.html", contexto)


@require_POST
def excluir_pessoa(request, pk: int):
    pessoa = get_object_or_404(Pessoa, pk=pk)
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
    form = RegraForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Regra salva.")
        return redirect("regras")

    contexto = {
        "form": form,
        "regras": Regra.objects.select_related("categoria", "pessoa", "cartao"),
    }
    return render(request, "faturas/regras.html", contexto)


@require_POST
def excluir_regra(request, pk: int):
    regra = get_object_or_404(Regra, pk=pk)
    regra.delete()
    messages.info(request, "Regra excluída.")
    return redirect("regras")


@require_POST
def aplicar_regras_agora(request):
    quantidade = aplicar_regras_em_lote()
    if quantidade:
        messages.success(
            request,
            f"Regras aplicadas a {quantidade} lançamento(s) sem categoria.",
        )
    else:
        messages.info(request, "Nenhum lançamento precisou de ajuste.")
    return redirect("regras")
