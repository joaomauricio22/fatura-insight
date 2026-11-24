from __future__ import annotations

import re

from django import forms
from django.utils import timezone

from .models import Cartao, Categoria, Fatura, Pagamento, Pessoa, Regra

_DATA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")

CORES_PESSOA = [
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


class FaturaCabecalhoForm(forms.ModelForm):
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


class PagamentoForm(forms.ModelForm):
    class Meta:
        model = Pagamento
        fields = ["data", "valor", "observacao"]
        widgets = {"data": _DATA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get("data"):
            self.initial["data"] = timezone.localdate()


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ["nome", "cor", "essencial"]
        widgets = {"cor": forms.TextInput(attrs={"type": "color"})}


class PessoaForm(forms.ModelForm):
    class Meta:
        model = Pessoa
        fields = ["nome", "cor"]
        widgets = {
            "cor": forms.TextInput(
                attrs={
                    "type": "text",
                    "placeholder": "#2563eb",
                    "maxlength": 7,
                    "class": "color-hex",
                }
            )
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            usadas = {cor.lower() for cor in Pessoa.objects.values_list("cor", flat=True)}
            self.initial["cor"] = next(
                (cor for _, cor in CORES_PESSOA if cor not in usadas),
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


class CartaoForm(forms.ModelForm):
    class Meta:
        model = Cartao
        fields = ["nome", "banco", "bandeira", "final", "titular", "pessoa_padrao", "ativo"]


class RegraForm(forms.ModelForm):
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
