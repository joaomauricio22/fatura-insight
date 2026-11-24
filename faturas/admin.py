from django.contrib import admin

from .models import Cartao, Categoria, Fatura, Lancamento, Pagamento, Pessoa, Rateio, Regra, SenhaBanco, TentativaPdf


@admin.register(Fatura)
class FaturaAdmin(admin.ModelAdmin):
    list_display = (
        "competencia",
        "banco_detectado",
        "data_vencimento",
        "valor_total",
        "status",
        "reconciliado",
    )
    list_filter = ("banco_detectado", "status")
    search_fields = ("competencia", "titular")
    readonly_fields = ("hash_sha256", "criado_em", "atualizado_em")


@admin.register(Lancamento)
class LancamentoAdmin(admin.ModelAdmin):
    list_display = ("data", "estabelecimento", "valor", "tipo", "fatura")
    list_filter = ("tipo",)
    search_fields = ("estabelecimento", "descricao_original")


admin.site.register([Cartao, Categoria, Pessoa, Rateio, Regra, Pagamento, SenhaBanco, TentativaPdf])

admin.site.site_header = "Fatura Insight — administração"
admin.site.site_title = "Fatura Insight"
