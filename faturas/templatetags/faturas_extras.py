from __future__ import annotations

from django import template

from ..domain.valores import formatar_moeda, formatar_percentual
from ..models import Lancamento

register = template.Library()

_STATUS_CLASSES = {
    "paga": "green",
    "paga_com_atraso": "amber",
    "a_vencer": "blue",
    "vence_hoje": "amber",
    "em_atraso": "red",
    "parcial_em_atraso": "red",
    "parcial_a_vencer": "amber",
}

_TIPOS = dict(Lancamento.TIPOS)


@register.filter
def brl(valor):
    return formatar_moeda(valor)


@register.filter
def pct(valor, casas=2):
    try:
        casas = int(casas)
    except (TypeError, ValueError):
        casas = 2
    return formatar_percentual(valor, casas)


@register.filter
def status_classe(status: str) -> str:
    return f"badge-{_STATUS_CLASSES.get(status, 'gray')}"


@register.filter
def tipo_label(tipo: str) -> str:
    return _TIPOS.get(tipo, tipo)


@register.filter
def confianca_pct(valor) -> int:
    try:
        return round(float(valor or 0) * 100)
    except (TypeError, ValueError):
        return 0


@register.filter
def tipo_classe(tipo: str) -> str:
    mapa = {
        "compra": "gray",
        "financiamento": "amber",
        "iof": "gray",
        "encargo": "red",
        "tarifa": "gray",
        "estorno": "blue",
        "pagamento": "green",
    }
    return f"badge-{mapa.get(tipo, 'gray')}"
