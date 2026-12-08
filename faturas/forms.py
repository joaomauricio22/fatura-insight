from __future__ import annotations

import re

from django import forms
from django.utils import timezone

from .models import Cartao, Categoria, Fatura, Pagamento, Pessoa, Regra

_DATA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")

CORES_PADRAO = [
    ("Azul", "#2563eb"),
    ("Índigo", "#4f46e5"),
    ("Violeta", "#7c3aed"),
    ("Rosa", "#db2777"),
    ("Vermelho", "#dc2626"),
    ("Laranja", "#ea580c"),
    ("Âmbar", "#d97706"),
    ("Verde", "#16a34a"),
    ("Esmeralda", "#059669"),
    ("Turquesa", "#0d9488"),
    ("Ciano", "#0891b2"),
    ("Ardósia", "#475569"),
]


def _widget_cor():
    return forms.TextInput(
        attrs={
            "type": "text",
            "placeholder": "#2563eb",
            "maxlength": 7,
            "class": "color-hex",
        }
    )


class WorkspaceFormMixin:
    """Recebe o workspace, filtra chaves estrangeiras e atribui o dono em saves.

    Formulários que o usam devem definir ``campos_workspace`` com os campos que
    apontam para cadastros escopados por workspace.
    """

    campos_workspace: tuple[str, ...] = ()

    def __init__(self, *args, workspace=None, **kwargs):
        self.workspace = workspace
        super().__init__(*args, **kwargs)
        self._filtrar_querysets()

    def _filtrar_querysets(self):
        if self.workspace is None:
            return
        for campo in self.campos_workspace:
            field = self.fields.get(campo)
            if field is not None and hasattr(field, "queryset"):
                field.queryset = field.queryset.filter(workspace=self.workspace)

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.workspace is not None and not obj.pk:
            obj.workspace = self.workspace
        if commit:
            obj.save()
            self._save_m2m()
        return obj


class CorFormMixin:
    """Validação e sugestão de cor compartilhadas por pessoas e categorias."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            modelo = self._meta.model
            queryset = modelo.objects.all()
            workspace = getattr(self, "workspace", None)
            if workspace is not None:
                queryset = queryset.filter(workspace=workspace)
            usadas = {cor.lower() for cor in queryset.values_list("cor", flat=True)}
            self.initial["cor"] = next(
                (cor for _, cor in CORES_PADRAO if cor not in usadas),
                "#475569",
            )

    def clean_cor(self):
        valor = self.cleaned_data["cor"].strip()
        if not valor.startswith("#"):
            valor = f"#{valor}"
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", valor):
            raise forms.ValidationError(
                "Informe uma cor hexadecimal com 6 dígitos, por exemplo #2563eb."
            )
        return valor.lower()


class NomeUnicoMixin:
    """Valida que o nome seja único dentro do workspace (UniqueConstraint)."""

    def clean_nome(self):
        nome = self.cleaned_data.get("nome", "").strip()
        if not nome:
            raise forms.ValidationError("Informe um nome.")
        workspace = getattr(self, "workspace", None)
        if workspace is None:
            return nome
        modelo = self._meta.model
        queryset = modelo.objects.filter(workspace=workspace, nome=nome)
        if self.instance.pk:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise forms.ValidationError("Já existe um registro com este nome.")
        return nome


class ImportarFaturaForm(forms.Form):
    arquivo = forms.FileField(
        label="Arquivo PDF",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,application/pdf"}),
    )
    cartao = forms.ModelChoiceField(
        queryset=Cartao.objects.filter(ativo=True),
        required=False,
        label="Cartão",
        empty_label="Detectar automaticamente",
    )
    senha = forms.CharField(
        required=False,
        label="Senha do PDF",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
        help_text="Preencha apenas se o PDF estiver protegido por senha.",
    )
    lembrar_senha = forms.BooleanField(
        required=False,
        initial=True,
        label="Salvar senha para as próximas faturas deste banco",
        help_text="A senha fica criptografada neste computador e não é exibida.",
    )

    def __init__(self, *args, workspace=None, **kwargs):
        super().__init__(*args, **kwargs)
        if workspace is not None:
            self.fields["cartao"].queryset = Cartao.objects.filter(
                workspace=workspace, ativo=True
            )

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        if not arquivo.name.lower().endswith(".pdf"):
            raise forms.ValidationError("Envie um arquivo PDF.")
        if arquivo.size > 20 * 1024 * 1024:
            raise forms.ValidationError("O arquivo é muito grande (limite de 20 MB).")
        return arquivo


class SenhaPdfForm(forms.Form):
    senha = forms.CharField(
        label="Senha do PDF",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "autofocus": True}
        ),
    )
    lembrar_senha = forms.BooleanField(
        required=False,
        initial=True,
        label="Salvar senha para as próximas faturas deste banco",
        help_text="A senha fica criptografada neste computador e não é exibida.",
    )


class FaturaCabecalhoForm(WorkspaceFormMixin, forms.ModelForm):
    campos_workspace = ("cartao",)

    class Meta:
        model = Fatura
        fields = [
            "cartao",
            "competencia",
            "data_vencimento",
            "data_fechamento",
            "valor_total",
            "valor_minimo",
            "saldo_anterior",
            "taxa_rotativo_mes",
            "taxa_atraso_mes",
            "taxa_mora_mes",
            "taxa_parcelamento_mes",
            "multa_pct",
        ]
        widgets = {
            "data_vencimento": _DATA,
            "data_fechamento": _DATA,
            "competencia": forms.TextInput(attrs={"placeholder": "2026-11"}),
        }
        help_texts = {
            "taxa_atraso_mes": "Taxa combinada de juros + mora informada na fatura.",
            "taxa_mora_mes": "Use apenas se a fatura separar mora do rotativo.",
            "competencia": "Formato AAAA-MM.",
        }

    def clean_competencia(self):
        valor = self.cleaned_data["competencia"].strip()
        if valor and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", valor):
            raise forms.ValidationError("Informe a competência no formato AAAA-MM.")
        return valor


class PagamentoForm(forms.ModelForm):
    class Meta:
        model = Pagamento
        fields = ["data", "valor", "observacao"]
        widgets = {"data": _DATA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get("data"):
            self.initial["data"] = timezone.localdate()


class CategoriaForm(WorkspaceFormMixin, NomeUnicoMixin, CorFormMixin, forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ["nome", "cor", "essencial"]
        widgets = {"cor": _widget_cor()}


class PessoaForm(WorkspaceFormMixin, NomeUnicoMixin, CorFormMixin, forms.ModelForm):
    class Meta:
        model = Pessoa
        fields = ["nome", "cor"]
        widgets = {"cor": _widget_cor()}


class CartaoForm(WorkspaceFormMixin, forms.ModelForm):
    campos_workspace = ("pessoa_padrao",)

    class Meta:
        model = Cartao
        fields = ["nome", "banco", "bandeira", "final", "titular", "pessoa_padrao", "ativo"]


class RegraForm(WorkspaceFormMixin, forms.ModelForm):
    campos_workspace = ("categoria", "pessoa", "cartao")

    class Meta:
        model = Regra
        fields = [
            "nome",
            "tipo",
            "padrao",
            "categoria",
            "pessoa",
            "cartao",
            "prioridade",
            "ativo",
        ]
        help_texts = {
            "padrao": "Texto procurado na descrição ou no estabelecimento do lançamento.",
            "prioridade": "Regras com prioridade maior são avaliadas primeiro.",
        }

    def clean(self):
        dados = super().clean()
        if not dados.get("categoria") and not dados.get("pessoa"):
            raise forms.ValidationError(
                "Informe ao menos uma categoria ou uma pessoa para a regra."
            )
        return dados
