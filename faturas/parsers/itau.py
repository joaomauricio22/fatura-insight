"""Parser de faturas do Itaú (PDF com texto selecionável)."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from decimal import Decimal

from ..domain.tipos import FaturaExtraida, LancamentoExtraido, SecaoExtraida
from ..domain.valores import parse_moeda, parse_percentual, q2
from .base import FalhaParsing, ParserFatura

VALOR_BR = r"-?[\d.]+,\d{2}"

PADRAO_TRANSACAO = re.compile(
    rf"^(\d{{2}})/(\d{{2}})\s+(.+?)\s+({VALOR_BR})$"
)
PADRAO_PAGAMENTO = re.compile(
    rf"^(\d{{2}})/(\d{{2}})\s+Pagamento\s+via\s+conta\s+({VALOR_BR})$",
    re.IGNORECASE,
)
PADRAO_PAGAMENTO_RESUMO = re.compile(
    rf"Pagamento\s*efetuado\s*em\s*(\d{{2}})/(\d{{2}})/(\d{{4}})\s+({VALOR_BR})",
    re.IGNORECASE,
)
PADRAO_PARCELA = re.compile(r"(\d{2})/(\d{2})$")
PADRAO_PORTADOR = re.compile(r"^(.+?)\(final(\d{4})\)$", re.IGNORECASE)
PADRAO_SUBTOTAL_CARTAO = re.compile(
    rf"Lançamentos\s*no\s*cartão(?:\s*\(final(\d{{4}})\))?\s+({VALOR_BR})$",
    re.IGNORECASE,
)

TERMOS_ENCARGOS = (
    ("jurosdorotativo", "Juros do rotativo", "encargo"),
    ("jurosdemora", "Juros de mora", "encargo"),
    ("multaporatraso", "Multa por atraso", "encargo"),
    ("iofdefinanciamento", "IOF de financiamento", "iof"),
)


def _compacto(texto: str) -> str:
    return re.sub(r"\s+", "", texto).lower()


def _regex_rotulo(rotulo: str) -> str:
    """Aceita rótulos com ou sem espaços (o PDF de 2025 os remove)."""
    return r"\s*".join(re.escape(char) for char in rotulo if not char.isspace())


def _valor_apos_rotulo(texto: str, rotulo: str) -> Decimal | None:
    achado = re.search(
        _regex_rotulo(rotulo) + rf"[^\d\-]{{0,80}}({VALOR_BR})",
        texto,
        re.IGNORECASE,
    )
    return parse_moeda(achado.group(1)) if achado else None


def _data_apos_rotulo(texto: str, rotulo: str) -> date | None:
    achado = re.search(
        _regex_rotulo(rotulo) + r"\s*:?\s*(\d{2})/(\d{2})/(\d{4})",
        texto,
        re.IGNORECASE,
    )
    if not achado:
        return None
    try:
        return date(int(achado.group(3)), int(achado.group(2)), int(achado.group(1)))
    except ValueError:
        return None


def _percentuais_linha(linha: str) -> list[Decimal]:
    return [
        valor
        for valor in (parse_percentual(item) for item in re.findall(r"([\d.,]+)\s*%", linha))
        if valor is not None
    ]


def _linha_com(texto: str, termo: str) -> str | None:
    compacto = _compacto(termo)
    return next(
        (linha for linha in texto.splitlines() if compacto in _compacto(linha)),
        None,
    )


class ItauParser(ParserFatura):
    banco = "itau"
    nome = "Itaú"
    versao = "1.2"
    palavras_chave = ("Itaú", "Itau Unibanco", "itaucard", "Banco Itaú")
    colunas = True

    def extrair(self, paginas: list[str]) -> FaturaExtraida:
        texto = "\n".join(paginas)
        fatura = FaturaExtraida(banco=self.banco)

        final_cartao = self._cabecalho(texto, fatura)
        self._resumo(texto, fatura)
        self._taxas(texto, fatura)
        self._pagamentos(paginas, fatura)
        self._lancamentos(paginas, fatura, final_cartao)
        self._encargos(paginas, fatura)
        self._finalizar(texto, fatura)
        return fatura

    # ------------------------------------------------------------------ cabeçalho
    def _cabecalho(self, texto: str, fatura: FaturaExtraida) -> str | None:
        fatura.data_vencimento = _data_apos_rotulo(texto, "Vencimento")
        fatura.data_emissao = _data_apos_rotulo(texto, "Emissão")
        fatura.data_fechamento = fatura.data_emissao
        fatura.titular = self._titular(texto)

        cartao = re.search(
            r"Cart[aã]o\s*\d{4}\.X+\.X+\.(\d{4})", texto, re.IGNORECASE
        )
        final_cartao = cartao.group(1) if cartao else None

        if fatura.data_vencimento:
            fatura.competencia = fatura.data_vencimento.strftime("%Y-%m")

        texto_minusculo = texto.lower()
        if re.search(r"\bmastercard\b", texto_minusculo):
            fatura.bandeira = "Mastercard"
        elif re.search(r"\bvisa\b", texto_minusculo):
            fatura.bandeira = "Visa"
        elif re.search(r"\belo\b", texto_minusculo):
            fatura.bandeira = "Elo"

        return final_cartao

    @staticmethod
    def _titular(texto: str) -> str | None:
        achado = re.search(
            _regex_rotulo("Titular") + r"\s*(.+?)(?=\s*Cart[aã]o|$)",
            texto,
            re.IGNORECASE | re.MULTILINE,
        )
        if not achado:
            return None
        nome = achado.group(1).strip()
        if nome and " " not in nome:
            for linha in texto.splitlines():
                candidato = linha.strip()
                if (
                    len(candidato.split()) >= 2
                    and candidato == candidato.upper()
                    and _compacto(candidato) == _compacto(nome)
                ):
                    return candidato
        return nome or None

    # -------------------------------------------------------------------- resumo
    def _resumo(self, texto: str, fatura: FaturaExtraida) -> None:
        fatura.valor_total = _valor_apos_rotulo(texto, "Total desta fatura")
        fatura.saldo_anterior = _valor_apos_rotulo(texto, "Total da fatura anterior")
        fatura.valor_minimo = _valor_apos_rotulo(texto, "Pagamento mínimo")
        fatura.total_compras = _valor_apos_rotulo(texto, "Lançamentos atuais")
        fatura.limite_total = _valor_apos_rotulo(texto, "Limite total de crédito")
        fatura.limite_disponivel = _valor_apos_rotulo(texto, "Limite disponível")
        fatura.limite_utilizado = _valor_apos_rotulo(texto, "Limite total utilizado")

        if fatura.valor_total is None:
            fatura.avisos.append("Total da fatura não encontrado no resumo.")
        if fatura.saldo_anterior is None:
            fatura.saldo_anterior = Decimal("0")
            fatura.avisos.append(
                "Total da fatura anterior não encontrado; considerado zero na reconciliação."
            )

    # --------------------------------------------------------------------- taxas
    def _taxas(self, texto: str, fatura: FaturaExtraida) -> None:
        for termo, atributo in (
            ("Juros do rotativo", "taxa_rotativo_mes"),
            ("Juros de mora", "taxa_mora_mes"),
            ("Multa por atraso", "multa_pct"),
        ):
            linha = _linha_com(texto, termo)
            if linha:
                percentuais = _percentuais_linha(linha)
                if percentuais:
                    setattr(fatura, atributo, percentuais[0])

        contrato = _linha_com(texto, "Juros Máximos do contrato")
        if contrato:
            percentuais = _percentuais_linha(contrato)
            if percentuais:
                if fatura.taxa_rotativo_mes is None:
                    fatura.taxa_rotativo_mes = percentuais[0]
                if len(percentuais) >= 2:
                    fatura.cet_rotativo_ano = percentuais[-1]

        for linha in texto.splitlines():
            compacto = _compacto(linha)
            if compacto.startswith(("juros:", "jurosmáximos:")):
                percentuais = _percentuais_linha(linha)
                if percentuais:
                    fatura.taxa_parcelamento_mes = percentuais[0]
                break

        if fatura.taxa_rotativo_mes is None:
            fatura.avisos.append("Taxa do rotativo não encontrada na fatura.")
        if fatura.taxa_mora_mes is None:
            fatura.avisos.append("Taxa de mora não encontrada na fatura.")
        if fatura.multa_pct is None:
            fatura.avisos.append("Percentual de multa não encontrado.")

    # ----------------------------------------------------------------- pagamentos
    def _pagamentos(self, paginas: list[str], fatura: FaturaExtraida) -> None:
        resumo: Counter[tuple[date | None, Decimal]] = Counter()
        detalhe: Counter[tuple[date | None, Decimal]] = Counter()

        for pagina in paginas:
            for achado in PADRAO_PAGAMENTO_RESUMO.finditer(pagina):
                try:
                    data = date(
                        int(achado.group(3)),
                        int(achado.group(2)),
                        int(achado.group(1)),
                    )
                except ValueError:
                    data = None
                valor = parse_moeda(achado.group(4))
                if valor is not None:
                    resumo[(data, -abs(valor))] += 1

            for linha_original in pagina.splitlines():
                achado = PADRAO_PAGAMENTO.match(linha_original.strip())
                if not achado:
                    continue
                data = self._data_sem_ano(
                    int(achado.group(1)), int(achado.group(2)), fatura
                )
                valor = parse_moeda(achado.group(3))
                if valor is not None:
                    detalhe[(data, -abs(valor))] += 1

        # A união por contagem preserva pagamentos legítimos repetidos e remove
        # apenas a duplicidade entre o resumo e a lista detalhada.
        for (data, valor), quantidade in (resumo | detalhe).items():
            for _ in range(quantidade):
                fatura.lancamentos.append(
                    LancamentoExtraido(
                        data=data,
                        descricao="Pagamento via conta",
                        estabelecimento="Pagamento via conta",
                        valor=valor,
                        tipo="pagamento",
                        secao="Pagamentos",
                        origem=(
                            f"Pagamento em {data:%d/%m/%Y}"
                            if data
                            else "Pagamento"
                        ),
                    )
                )

        total_impresso = _valor_apos_rotulo(
            "\n".join(paginas), "Total dos pagamentos"
        )
        soma = -sum(
            (
                item.valor
                for item in fatura.lancamentos
                if item.tipo == "pagamento"
            ),
            Decimal("0"),
        )
        subtotal = total_impresso if total_impresso is not None else -soma
        if subtotal:
            fatura.secoes.append(
                SecaoExtraida(nome="Pagamentos", subtotal=subtotal)
            )

    # --------------------------------------------------------------- lançamentos
    def _lancamentos(
        self,
        paginas: list[str],
        fatura: FaturaExtraida,
        final_cartao: str | None,
    ) -> None:
        portador_atual = fatura.titular
        final_atual = final_cartao
        secao_atual = "compras"
        em_tabela = False
        subtotal_produtos_impresso: Decimal | None = None

        for pagina in paginas:
            marcador_pagina = "lançamentos:comprasesaques" in _compacto(pagina)
            if not marcador_pagina and not em_tabela:
                continue

            for linha_original in pagina.splitlines():
                linha = linha_original.strip()
                if not linha:
                    continue
                compacto = _compacto(linha)

                if any(
                    marcador in compacto
                    for marcador in (
                        "comprasparceladas",
                        "simulação",
                        "encargoscobradosnestafatura",
                        "limitesdecrédito",
                    )
                ):
                    break

                if "lançamentos:comprasesaques" in compacto:
                    secao_atual = "compras"
                    continue

                if (
                    "dataestabelecimento" in compacto
                    or "dataprodutos/serviços" in compacto
                ):
                    em_tabela = True
                    continue

                portador = PADRAO_PORTADOR.match(linha)
                if portador:
                    nome = portador.group(1).strip()
                    if (
                        fatura.titular
                        and _compacto(nome) == _compacto(fatura.titular)
                    ):
                        nome = fatura.titular
                    portador_atual = nome
                    final_atual = portador.group(2)
                    secao_atual = "compras"
                    continue

                if "lançamentos:produtoseserviços" in compacto:
                    secao_atual = "produtos"
                    final_atual = None
                    em_tabela = False
                    continue

                subtotal = PADRAO_SUBTOTAL_CARTAO.match(linha)
                if subtotal:
                    final_secao = subtotal.group(1) or final_atual or ""
                    self._adicionar_secao(
                        fatura,
                        f"Cartão {final_secao}".strip(),
                        parse_moeda(subtotal.group(2)),
                        portador_atual,
                    )
                    continue

                if "lançamentosprodutoseserviços" in compacto:
                    subtotal_produtos_impresso = _valor_apos_rotulo(
                        linha, "Lançamentos produtos e serviços"
                    )
                    continue

                achado = PADRAO_TRANSACAO.match(linha) if em_tabela else None
                if not achado:
                    continue

                data = self._data_sem_ano(
                    int(achado.group(1)), int(achado.group(2)), fatura
                )
                descricao = achado.group(3).strip()
                valor = parse_moeda(achado.group(4))
                if valor is None:
                    continue

                parcela = PADRAO_PARCELA.search(descricao)
                numero = total = None
                if parcela:
                    numero = int(parcela.group(1))
                    total = int(parcela.group(2))
                estabelecimento, nome_ajustado = self._limpar_estabelecimento(
                    PADRAO_PARCELA.sub("", descricao).strip()
                )

                compacto_descricao = _compacto(descricao)
                if valor < 0:
                    tipo = "estorno"
                elif "financiamfat" in compacto_descricao:
                    tipo = "financiamento"
                elif secao_atual == "produtos" or "encargos" in compacto_descricao:
                    tipo = "encargo"
                else:
                    tipo = "compra"

                nome_secao = (
                    "Produtos e serviços"
                    if secao_atual == "produtos"
                    else f"Cartão {final_atual}" if final_atual else "Compras"
                )
                fatura.lancamentos.append(
                    LancamentoExtraido(
                        data=data,
                        descricao=descricao,
                        estabelecimento=estabelecimento,
                        valor=valor,
                        tipo=tipo,
                        final_cartao=final_atual,
                        portador=portador_atual,
                        parcela_numero=numero,
                        parcela_total=total,
                        secao=nome_secao,
                        confianca=0.8 if nome_ajustado else 1.0,
                        origem=linha_original.strip(),
                    )
                )

        if subtotal_produtos_impresso is None:
            subtotal_produtos_impresso = sum(
                (
                    item.valor
                    for item in fatura.lancamentos
                    if item.secao == "Produtos e serviços"
                ),
                Decimal("0"),
            )
            fatura.avisos.append(
                "Subtotal impresso de produtos e serviços não encontrado; "
                "a conferência da seção usou a soma dos lançamentos."
            )
        self._adicionar_secao(
            fatura,
            "Produtos e serviços",
            subtotal_produtos_impresso,
            portador_atual,
        )

    @staticmethod
    def _adicionar_secao(
        fatura: FaturaExtraida,
        nome: str,
        subtotal: Decimal | None,
        portador: str | None,
    ) -> None:
        if subtotal is None:
            return
        for secao in fatura.secoes:
            if secao.nome == nome and secao.portador == portador:
                secao.subtotal = q2((secao.subtotal or Decimal("0")) + subtotal)
                return
        fatura.secoes.append(
            SecaoExtraida(nome=nome, subtotal=subtotal, portador=portador)
        )

    @staticmethod
    def _limpar_estabelecimento(nome: str) -> tuple[str, bool]:
        original = nome
        limpo = re.sub(
            r"(?:DUQUE\s+DE(?:\s+CA.*)?|PETR[ÓO]POLIS.*|S[ÃA]O\s+PAULO.*)$",
            "",
            nome,
            flags=re.IGNORECASE,
        )
        correcoes = {
            "PLANETANIMAL": "PLANET ANIMAL",
            "MERCADOMODESTO": "MERCADO MODESTO",
        }
        substituido = correcoes.get(limpo.upper())
        if substituido:
            limpo = substituido
        limpo = re.sub(r"\s{2,}", " ", limpo).strip()
        return limpo, limpo != original

    # ------------------------------------------------------------------ encargos
    def _encargos(self, paginas: list[str], fatura: FaturaExtraida) -> None:
        soma = Decimal("0")
        em_encargos = False
        for pagina in paginas:
            for linha_original in pagina.splitlines():
                linha = linha_original.strip()
                compacto = _compacto(linha)
                if "encargoscobradosnestafatura" in compacto:
                    em_encargos = True
                    continue
                if not em_encargos:
                    continue
                if "totaldeencargos" in compacto:
                    em_encargos = False
                    break
                if any(
                    marcador in compacto
                    for marcador in ("limitesdecrédito", "simulação", "comprasparceladas")
                ):
                    em_encargos = False
                    continue

                for termo, nome, tipo in TERMOS_ENCARGOS:
                    if termo not in compacto:
                        continue
                    valores = re.findall(VALOR_BR, linha)
                    if not valores:
                        break
                    valor = parse_moeda(valores[-1])
                    if valor is None or valor == 0:
                        break
                    soma += valor
                    fatura.lancamentos.append(
                        LancamentoExtraido(
                            data=fatura.data_fechamento or fatura.data_vencimento,
                            descricao=nome,
                            estabelecimento=nome,
                            valor=valor,
                            tipo=tipo,
                            secao="Encargos",
                            origem=linha_original.strip(),
                        )
                    )
                    break

        total_impresso = _valor_apos_rotulo(
            "\n".join(paginas), "Total de encargos"
        )
        subtotal = total_impresso if total_impresso is not None else soma
        if subtotal:
            fatura.secoes.append(
                SecaoExtraida(nome="Encargos", subtotal=q2(subtotal))
            )
            fatura.total_iof = sum(
                (
                    item.valor
                    for item in fatura.lancamentos
                    if item.tipo == "iof" and item.secao == "Encargos"
                ),
                Decimal("0"),
            )

    # ------------------------------------------------------------------ finalizar
    @staticmethod
    def _data_sem_ano(dia: int, mes: int, fatura: FaturaExtraida) -> date | None:
        referencia = fatura.data_fechamento or fatura.data_vencimento
        if referencia is None:
            return None
        ano = referencia.year
        if (mes, dia) > (referencia.month, referencia.day):
            ano -= 1
        try:
            return date(ano, mes, dia)
        except ValueError:
            return None

    def _finalizar(self, texto: str, fatura: FaturaExtraida) -> None:
        if not fatura.lancamentos:
            raise FalhaParsing(
                "Nenhum lançamento foi reconhecido na fatura do Itaú."
            )
        if fatura.data_vencimento is None:
            fatura.avisos.append(
                "Data de vencimento não encontrada; o status de atraso não pode ser calculado."
            )

        essenciais = (
            fatura.data_vencimento,
            fatura.valor_total,
            fatura.valor_minimo,
            fatura.taxa_rotativo_mes,
            fatura.taxa_mora_mes,
            fatura.multa_pct,
        )
        encontrados = sum(1 for campo in essenciais if campo is not None)
        fatura.confianca = round(encontrados / len(essenciais), 2)
