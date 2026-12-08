from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

from .domain.juros import EntradaJuros, ResultadoJuros, calcular, projetar
from .domain.valores import MESES_NOME, formatar_moeda

ZERO = Decimal("0")


class Workspace(models.Model):
    """Espaço financeiro privado que agrupa todos os dados de um usuário."""

    nome = models.CharField("nome", max_length=120)
    criado_em = models.DateTimeField(auto_now_add=True)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "workspace"
        verbose_name_plural = "workspaces"

    def __str__(self) -> str:
        return self.nome


class WorkspaceMembership(models.Model):
    """Relaciona usuários aos espaços de trabalho, com papel e permissões."""

    PAPEIS = [
        ("owner", "Dono"),
        ("admin", "Administrador"),
        ("member", "Membro"),
        ("viewer", "Somente leitura"),
    ]

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="membros",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="workspaces",
    )
    papel = models.CharField(max_length=20, choices=PAPEIS, default="member")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="uniq_membro_workspace_usuario",
            ),
            models.UniqueConstraint(
                fields=["workspace"],
                condition=Q(papel="owner"),
                name="uniq_workspace_um_dono",
            ),
        ]
        verbose_name = "membro do workspace"
        verbose_name_plural = "membros do workspace"

    def __str__(self) -> str:
        return f"{self.user} — {self.workspace}"


class Pessoa(models.Model):
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="pessoas",
    )
    nome = models.CharField("nome", max_length=100)
    cor = models.CharField(max_length=7, default="#475569")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "nome"],
                name="uniq_pessoa_nome_workspace",
            ),
        ]
        verbose_name = "pessoa"
        verbose_name_plural = "pessoas"

    def __str__(self) -> str:
        return self.nome


class Categoria(models.Model):
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="categorias",
    )
    nome = models.CharField("nome", max_length=100)
    cor = models.CharField(max_length=7, default="#475569")
    essencial = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "nome"],
                name="uniq_categoria_nome_workspace",
            ),
        ]
        verbose_name = "categoria"
        verbose_name_plural = "categorias"

    def __str__(self) -> str:
        return self.nome


class Cartao(models.Model):
    BANCOS = [
        ("nubank", "Nubank"),
        ("itau", "Itaú"),
        ("outro", "Outro"),
    ]

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="cartoes",
    )
    nome = models.CharField("nome", max_length=100)
    banco = models.CharField(max_length=20, choices=BANCOS, default="nubank")
    bandeira = models.CharField(max_length=20, blank=True)
    final = models.CharField("final do cartão", max_length=4, blank=True)
    titular = models.CharField(max_length=150, blank=True)
    pessoa_padrao = models.ForeignKey(
        Pessoa,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cartoes",
        verbose_name="pessoa padrão",
    )
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "cartão"
        verbose_name_plural = "cartões"

    def __str__(self) -> str:
        if self.final:
            return f"{self.nome} •••• {self.final}"
        return self.nome


class SenhaBanco(models.Model):
    """Senha de PDF protegido, guardada criptografada por banco e workspace."""

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="senhas",
    )
    banco = models.CharField(max_length=20, choices=Cartao.BANCOS)
    senha_criptografada = models.BinaryField()
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "banco"],
                name="uniq_senha_banco_workspace",
            ),
        ]
        verbose_name = "senha de banco"
        verbose_name_plural = "senhas de bancos"

    def __str__(self) -> str:
        return self.get_banco_display()


class TentativaPdf(models.Model):
    """Controle persistente de tentativas de senha por hash do PDF e workspace."""

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="tentativas_pdf",
    )
    hash_sha256 = models.CharField(max_length=64)
    tentativas = models.PositiveIntegerField(default=0)
    atualizado_em = models.DateTimeField(auto_now=True)
    bloqueado_ate = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "hash_sha256"],
                name="uniq_tentativa_workspace_hash",
            ),
        ]
        verbose_name = "tentativa de PDF"
        verbose_name_plural = "tentativas de PDF"

    def __str__(self) -> str:
        return f"{self.hash_sha256[:12]}… ({self.tentativas})"


class TentativaLogin(models.Model):
    """Controle persistente de tentativas de login por identificador.

    O identificador pode ser um usuário normalizado ou um endereço IP, o que
    permite bloquear tanto força bruta em uma conta quanto rajadas de um IP.
    """

    identificador = models.CharField(max_length=200, primary_key=True)
    tentativas = models.PositiveIntegerField(default=0)
    atualizado_em = models.DateTimeField(auto_now=True)
    bloqueado_ate = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "tentativa de login"
        verbose_name_plural = "tentativas de login"

    def __str__(self) -> str:
        return f"{self.identificador} ({self.tentativas})"


def caminho_arquivo_fatura(instance, filename):
    """Prefixo por workspace para isolar os PDFs e facilitar a exclusão."""
    workspace_id = getattr(instance, "workspace_id", None) or "legado"
    return f"faturas/ws-{workspace_id}/{timezone.now():%Y/%m}/{filename}"


class Fatura(models.Model):
    STATUS = [
        ("revisao", "Em revisão"),
        ("confirmada", "Confirmada"),
        ("duplicada", "Duplicada preservada"),
    ]

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="faturas",
    )
    cartao = models.ForeignKey(
        Cartao,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="faturas",
    )
    competencia = models.CharField(
        "competência",
        max_length=7,
        blank=True,
        help_text="Formato AAAA-MM",
        validators=[
            RegexValidator(
                regex=r"^$|^\d{4}-(0[1-9]|1[0-2])$",
                message="Informe a competência no formato AAAA-MM.",
            )
        ],
    )
    arquivo = models.FileField(upload_to=caminho_arquivo_fatura, blank=True)
    hash_sha256 = models.CharField(max_length=64, blank=True, db_index=True)
    token_arquivo = models.UUIDField(default=uuid4, editable=False)
    banco_detectado = models.CharField(max_length=20, blank=True)
    parser_nome = models.CharField(max_length=50, blank=True)
    parser_versao = models.CharField(max_length=20, blank=True)
    bandeira = models.CharField(max_length=20, blank=True)
    titular = models.CharField(max_length=150, blank=True)

    data_emissao = models.DateField(null=True, blank=True)
    data_fechamento = models.DateField(null=True, blank=True)
    periodo_inicio = models.DateField(null=True, blank=True)
    periodo_fim = models.DateField(null=True, blank=True)
    data_vencimento = models.DateField(null=True, blank=True)

    valor_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    valor_minimo = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    saldo_anterior = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total_compras = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total_iof = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    limite_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    limite_utilizado = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    limite_disponivel = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    taxa_rotativo_mes = models.DecimalField(
        "juros do rotativo (% a.m.)", max_digits=7, decimal_places=3, null=True, blank=True
    )
    taxa_atraso_mes = models.DecimalField(
        "juros e mora por atraso (% a.m.)",
        max_digits=7,
        decimal_places=3,
        null=True,
        blank=True,
    )
    taxa_mora_mes = models.DecimalField(
        "juros de mora (% a.m.)", max_digits=7, decimal_places=3, null=True, blank=True
    )
    taxa_parcelamento_mes = models.DecimalField(
        "parcelamento da fatura (% a.m.)",
        max_digits=7,
        decimal_places=3,
        null=True,
        blank=True,
    )
    multa_pct = models.DecimalField(
        "multa por atraso (%)", max_digits=7, decimal_places=3, null=True, blank=True
    )
    cet_rotativo_ano = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    cet_atraso_ano = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS, default="revisao")
    confianca = models.FloatField(default=0)
    avisos = models.JSONField(default=list, blank=True)
    secoes_impressas = models.JSONField(default=list, blank=True)

    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_vencimento", "-criado_em"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "hash_sha256"],
                condition=~models.Q(hash_sha256=""),
                name="uniq_fatura_hash_workspace",
            ),
            models.UniqueConstraint(
                fields=["token_arquivo"],
                name="uniq_fatura_token_arquivo",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "competencia"],
                name="ix_fatura_ws_competencia",
            ),
        ]
        verbose_name = "fatura"
        verbose_name_plural = "faturas"

    def __str__(self) -> str:
        return f"{self.get_banco_display()} — {self.competencia or 'sem competência'}"

    def get_banco_display(self) -> str:
        return dict(Cartao.BANCOS).get(self.banco_detectado, self.banco_detectado or "—")

    @property
    def banco_efetivo(self) -> str:
        if self.cartao_id:
            return self.cartao.banco
        return self.banco_detectado

    def get_banco_efetivo_display(self) -> str:
        return dict(Cartao.BANCOS).get(self.banco_efetivo, self.banco_efetivo or "—")

    @property
    def mes_referencia(self) -> str:
        if not self.competencia:
            return "—"
        try:
            ano, mes = self.competencia.split("-")
            return f"{MESES_NOME[int(mes)]}/{ano}"
        except (ValueError, KeyError):
            return self.competencia

    # ------------------------------------------------------------------ pagamentos
    @property
    def valor_pago(self) -> Decimal:
        total = self.pagamentos.aggregate(total=Sum("valor"))["total"]
        return total or ZERO

    @property
    def data_ultimo_pagamento(self) -> date | None:
        return self.pagamentos.order_by("-data").values_list("data", flat=True).first()

    # --------------------------------------------------------------- reconciliação
    @property
    def soma_lancamentos(self) -> Decimal:
        total = self.lancamentos.exclude(tipo="pagamento").aggregate(
            total=Sum("valor")
        )["total"]
        return total or ZERO

    @property
    def soma_pagamentos(self) -> Decimal:
        total = self.lancamentos.filter(tipo="pagamento").aggregate(
            total=Sum("valor")
        )["total"]
        return -(total or ZERO)

    @property
    def total_calculado(self) -> Decimal:
        return (
            (self.saldo_anterior or ZERO)
            + self.soma_lancamentos
            - self.soma_pagamentos
        )

    @property
    def diferenca_reconciliacao(self) -> Decimal:
        if self.valor_total is None:
            return ZERO
        return self.valor_total - self.total_calculado

    @property
    def total_dentro_tolerancia(self) -> bool:
        return self.valor_total is not None and abs(
            self.diferenca_reconciliacao
        ) <= Decimal("0.05")

    @property
    def reconciliado(self) -> bool:
        if self.valor_total is None:
            return False
        if not self.total_dentro_tolerancia:
            return False
        return not self.avisos_reconciliacao_secoes()

    def avisos_reconciliacao_secoes(self) -> list[str]:
        """Confere os subtotais impressos contra os lançamentos atuais."""
        subtotais: dict[tuple[str, str | None], Decimal] = {}
        for secao in self.secoes_impressas:
            nome = secao.get("nome")
            valor_impresso = secao.get("subtotal")
            if not nome or valor_impresso is None:
                continue
            try:
                subtotal = Decimal(str(valor_impresso))
            except (InvalidOperation, ValueError):
                continue
            chave = (nome, secao.get("portador"))
            subtotais[chave] = subtotais.get(chave, ZERO) + subtotal

        avisos: list[str] = []
        nomes = {nome for nome, _ in subtotais}
        if not nomes:
            return avisos
        somas = {
            (item["secao"], item["portador"] or None): item["total"] or ZERO
            for item in self.lancamentos.filter(secao__in=nomes)
            .values("secao", "portador")
            .annotate(total=Sum("valor"))
        }
        for (nome, portador), subtotal in subtotais.items():
            soma = somas.get((nome, portador), ZERO)
            if abs(subtotal - soma) > Decimal("0.05"):
                avisos.append(
                    f"Seção “{nome}”: subtotal impresso {formatar_moeda(subtotal)}, "
                    f"lançamentos somam {formatar_moeda(soma)}."
                )
        return avisos

    # ---------------------------------------------------------------------- juros
    def _entrada_juros(self, hoje: date | None = None) -> EntradaJuros | None:
        if self.data_vencimento is None or self.valor_total is None:
            return None
        return EntradaJuros(
            valor_total=self.valor_total,
            data_vencimento=self.data_vencimento,
            hoje=hoje or timezone.localdate(),
            valor_pago=self.valor_pago,
            data_pagamento=self.data_ultimo_pagamento,
            taxa_rotativo_mes=self.taxa_rotativo_mes,
            taxa_atraso_mes=self.taxa_atraso_mes,
            taxa_mora_mes=self.taxa_mora_mes,
            multa_pct=self.multa_pct,
        )

    def resultado_juros(self, hoje: date | None = None) -> ResultadoJuros | None:
        entrada = self._entrada_juros(hoje)
        if entrada is None:
            return None
        return calcular(entrada)

    def projecoes_juros(
        self,
        hoje: date | None = None,
        dias: tuple[int, ...] = (30, 60, 90),
    ) -> list[tuple[int, ResultadoJuros]]:
        entrada = self._entrada_juros(hoje)
        if entrada is None:
            return []
        return projetar(entrada, dias=dias)


class Lancamento(models.Model):
    TIPOS = [
        ("compra", "Compra"),
        ("financiamento", "Financiamento"),
        ("iof", "IOF"),
        ("encargo", "Encargo"),
        ("tarifa", "Tarifa"),
        ("estorno", "Estorno"),
        ("pagamento", "Pagamento"),
        ("outro", "Outro"),
    ]

    fatura = models.ForeignKey(
        Fatura, on_delete=models.CASCADE, related_name="lancamentos"
    )
    data = models.DateField(null=True, blank=True)
    descricao_original = models.TextField()
    estabelecimento = models.CharField(max_length=255, blank=True)
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    tipo = models.CharField(max_length=20, choices=TIPOS, default="compra")
    final_cartao = models.CharField(max_length=4, blank=True)
    portador = models.CharField(max_length=150, blank=True)
    parcela_numero = models.PositiveSmallIntegerField(null=True, blank=True)
    parcela_total = models.PositiveSmallIntegerField(null=True, blank=True)
    moeda = models.CharField(max_length=3, default="BRL")
    valor_original = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cotacao = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    secao = models.CharField(max_length=120, blank=True)
    confianca = models.FloatField(default=1)
    origem = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["data", "id"]
        verbose_name = "lançamento"
        verbose_name_plural = "lançamentos"

    def __str__(self) -> str:
        data = f"{self.data:%d/%m/%Y}" if self.data else "sem data"
        return f"{data} {self.estabelecimento} {self.valor}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if kwargs.get("raw"):
            return
        rateios = list(self.rateios.all())
        if not rateios:
            Rateio.objects.create(lancamento=self, valor=self.valor)
        elif len(rateios) == 1 and rateios[0].valor != self.valor:
            rateios[0].valor = self.valor
            rateios[0].save(update_fields=["valor"])

    @property
    def rateio_principal(self) -> "Rateio | None":
        return self.rateios.first()

    @property
    def categoria(self) -> Categoria | None:
        rateio = self.rateio_principal
        return rateio.categoria if rateio else None

    @property
    def pessoa(self) -> Pessoa | None:
        rateio = self.rateio_principal
        return rateio.pessoa if rateio else None

    @property
    def parcela_label(self) -> str:
        if self.parcela_numero and self.parcela_total:
            return f"{self.parcela_numero}/{self.parcela_total}"
        return ""


class Rateio(models.Model):
    lancamento = models.ForeignKey(
        Lancamento, on_delete=models.CASCADE, related_name="rateios"
    )
    categoria = models.ForeignKey(
        Categoria, null=True, blank=True, on_delete=models.SET_NULL, related_name="rateios"
    )
    pessoa = models.ForeignKey(
        Pessoa, null=True, blank=True, on_delete=models.SET_NULL, related_name="rateios"
    )
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    observacao = models.CharField(max_length=255, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "rateio"
        verbose_name_plural = "rateios"

    def __str__(self) -> str:
        return f"{self.lancamento} — {self.valor}"


class Regra(models.Model):
    TIPOS = [
        ("contem", "Contém o texto"),
        ("regex", "Expressão regular"),
    ]

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="regras",
    )
    nome = models.CharField(max_length=100, blank=True)
    tipo = models.CharField(max_length=10, choices=TIPOS, default="contem")
    padrao = models.CharField("padrão", max_length=200)
    categoria = models.ForeignKey(
        Categoria, null=True, blank=True, on_delete=models.SET_NULL, related_name="regras"
    )
    pessoa = models.ForeignKey(
        Pessoa, null=True, blank=True, on_delete=models.SET_NULL, related_name="regras"
    )
    cartao = models.ForeignKey(
        Cartao, null=True, blank=True, on_delete=models.SET_NULL, related_name="regras"
    )
    prioridade = models.IntegerField(default=0)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-prioridade", "id"]
        verbose_name = "regra"
        verbose_name_plural = "regras"

    def __str__(self) -> str:
        return self.nome or self.padrao

    def corresponde(self, texto: str) -> bool:
        if not self.ativo or not texto:
            return False
        if self.tipo == "regex":
            try:
                return re.search(self.padrao, texto, re.IGNORECASE) is not None
            except re.error:
                return False
        return self.padrao.lower() in texto.lower()


class Pagamento(models.Model):
    fatura = models.ForeignKey(
        Fatura, on_delete=models.CASCADE, related_name="pagamentos"
    )
    data = models.DateField()
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    observacao = models.CharField(max_length=255, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["data"]
        verbose_name = "pagamento"
        verbose_name_plural = "pagamentos"

    def __str__(self) -> str:
        return f"{self.data:%d/%m/%Y} — {self.valor}"
