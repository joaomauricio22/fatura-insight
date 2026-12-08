from django.contrib import admin

from .models import (
    Cartao,
    Categoria,
    Fatura,
    Lancamento,
    Pagamento,
    Pessoa,
    Regra,
    SenhaBanco,
    TentativaLogin,
    TentativaPdf,
    Workspace,
    WorkspaceMembership,
)


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("nome", "ativo", "criado_em")
    list_filter = ("ativo",)
    search_fields = ("nome",)


@admin.register(WorkspaceMembership)
class WorkspaceMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "workspace", "papel", "criado_em")
    list_filter = ("papel",)
    search_fields = ("user__username", "workspace__nome")


@admin.register(Fatura)
class FaturaAdmin(admin.ModelAdmin):
    list_display = (
        "competencia",
        "banco_detectado",
        "data_vencimento",
        "valor_total",
        "status",
        "reconciliado",
        "workspace",
    )
    list_filter = ("banco_detectado", "status", "workspace")
    search_fields = ("competencia", "titular")
    readonly_fields = ("hash_sha256", "criado_em", "atualizado_em")


@admin.register(Lancamento)
class LancamentoAdmin(admin.ModelAdmin):
    list_display = ("data", "estabelecimento", "valor", "tipo", "fatura")
    list_filter = ("tipo",)
    search_fields = ("estabelecimento", "descricao_original")


@admin.register(Cartao)
class CartaoAdmin(admin.ModelAdmin):
    list_display = ("nome", "banco", "final", "titular", "ativo", "workspace")
    list_filter = ("banco", "ativo", "workspace")


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nome", "essencial", "workspace")
    list_filter = ("essencial", "workspace")


@admin.register(Pessoa)
class PessoaAdmin(admin.ModelAdmin):
    list_display = ("nome", "workspace")
    list_filter = ("workspace",)


@admin.register(Regra)
class RegraAdmin(admin.ModelAdmin):
    list_display = ("nome", "tipo", "padrao", "ativo", "workspace")
    list_filter = ("tipo", "ativo", "workspace")


@admin.register(Pagamento)
class PagamentoAdmin(admin.ModelAdmin):
    list_display = ("data", "valor", "fatura")


@admin.register(SenhaBanco)
class SenhaBancoAdmin(admin.ModelAdmin):
    list_display = ("banco", "workspace", "atualizado_em")
    list_filter = ("banco", "workspace")


@admin.register(TentativaPdf)
class TentativaPdfAdmin(admin.ModelAdmin):
    list_display = ("hash_sha256", "workspace", "tentativas", "bloqueado_ate")
    list_filter = ("workspace",)


@admin.register(TentativaLogin)
class TentativaLoginAdmin(admin.ModelAdmin):
    list_display = ("identificador", "tentativas", "bloqueado_ate", "atualizado_em")
    search_fields = ("identificador",)


admin.site.site_header = "Fatura Insight — administração"
admin.site.site_title = "Fatura Insight"
