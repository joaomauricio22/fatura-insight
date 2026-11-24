"""Parser de faturas do Nubank (PDF com texto selecionável)."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from ..domain.tipos import FaturaExtraida, LancamentoExtraido, SecaoExtraida
from ..domain.valores import (
    MESES,
    inferir_ano,
    parse_moeda,
    parse_percentual,
    q2,
)
from .base import FalhaParsing, ParserFatura

MES = r"(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)"
VALOR = r"-?R\$\s*[\d.,]+"

PADRAO_TRANSACAO = re.compile(
    rf"^(\d{{1,2}})\s+{MES}\s+"
    rf"(?:(?:•+\s*)?(\d{{4}})\s+)?"
    rf"(.+?)\s+({VALOR})$"
)
PADRAO_SECAO = re.compile(rf"^(.+?)\s+({VALOR})$")
PADRAO_PARCELA = re.compile(r"\s*-\s*Parcela\s+(\d{1,2})/(\d{1,2})\s*$", re.IGNORECASE)
PADRAO_USD = re.compile(r"^USD\s+([\d.,]+)$")
PADRAO_CONVERSAO = re.compile(r"^Convers[aã]o:\s*USD\s*1\s*=\s*R\$\s*([\d.,]+)")

TERMOS_IGNORADOS = (
    "total a pagar:",
    "em cumprimento",
    "como assegurado",
    "login com",
    "financiamentos de saldo",
    "resolução cmn",
    "resolucao cmn",
)


def _primeiro_numero(texto: str, padrao: str) -> Decimal | None:
    achado = re.search(padrao, texto, re.IGNORECASE)
    if not achado:
        return None
    return parse_moeda(achado.group(1))


def _valor_na_linha(texto: str, rotulo: str) -> Decimal | None:
    """Procura um rótulo e devolve o último valor monetário da mesma linha."""
    for linha in texto.splitlines():
        if rotulo.lower() in linha.lower():
            valores = re.findall(VALOR, linha)
            if valores:
                return parse_moeda(valores[-1])
    return None


class NubankParser(ParserFatura):
    banco = "nubank"
    nome = "Nubank"
    versao = "1.0"
    palavras_chave = ("Nu Pagamentos", "Nubank")

    def extrair(self, paginas: list[str]) -> FaturaExtraida:
        texto = "\n".join(paginas)
        fatura = FaturaExtraida(banco=self.banco)

        self._cabecalho(paginas, texto, fatura)
        self._resumo(paginas, fatura)
        self._taxas(paginas, fatura)
        self._lancamentos(paginas, fatura)
        self._finalizar(texto, fatura)
        return fatura

    # ------------------------------------------------------------------ cabeçalho
    def _cabecalho(
        self, paginas: list[str], texto: str, fatura: FaturaExtraida
    ) -> None:
        pagina_um = next(
            (p for p in paginas if "Data de vencimento" in p), paginas[0] if paginas else ""
        )

        achado = re.search(
            rf"Data de vencimento:\s*(\d{{1,2}})\s+{MES}\s+(\d{{4}})",
            pagina_um,
        )
        if achado:
            fatura.data_vencimento = date(
                int(achado.group(3)),
                MESES[achado.group(2)],
                int(achado.group(1)),
            )

        periodo = re.search(
            rf"Per[ií]odo vigente:\s*(\d{{1,2}})\s+{MES}\s+a\s+(\d{{1,2}})\s+{MES}",
            pagina_um,
        )
        if periodo and fatura.data_vencimento:
            venc = fatura.data_vencimento
            mes_fim = MESES[periodo.group(4)]
            ano_fim = venc.year if mes_fim <= venc.month else venc.year - 1
            try:
                fim = date(ano_fim, mes_fim, int(periodo.group(3)))
                mes_ini = MESES[periodo.group(2)]
                ano_ini = fim.year if mes_ini <= fim.month else fim.year - 1
                inicio = date(ano_ini, mes_ini, int(periodo.group(1)))
            except ValueError:
                inicio = fim = None
            if inicio and fim:
                fatura.periodo_inicio = inicio
                fatura.periodo_fim = fim
                fatura.data_fechamento = fim

        fatura.valor_total = _primeiro_numero(
            pagina_um, r"no valor de\s*R\$\s*([\d.,]+)"
        )
        fatura.limite_total = _primeiro_numero(
            texto, r"Limite total do cart[aã]o de cr[eé]dito:\s*R\$\s*([\d.,]+)"
        )

        emissao = re.search(
            rf"EMISS[ÃA]O E ENVIO\s+(\d{{1,2}})\s+{MES}\s+(\d{{4}})", texto
        )
        if emissao:
            fatura.data_emissao = date(
                int(emissao.group(3)),
                MESES[emissao.group(2)],
                int(emissao.group(1)),
            )

        fatura.titular = self._titular(paginas)
        if fatura.data_vencimento:
            fatura.competencia = fatura.data_vencimento.strftime("%Y-%m")
        if "mastercard" in texto.lower():
            fatura.bandeira = "Mastercard"
        elif "visa" in texto.lower():
            fatura.bandeira = "Visa"

    @staticmethod
    def _titular(paginas: list[str]) -> str | None:
        for pagina in paginas[1:4]:
            for linha in pagina.splitlines()[:8]:
                limpa = linha.strip()
                if (
                    limpa
                    and limpa == limpa.upper()
                    and "FATURA" not in limpa
                    and "R$" not in limpa
                    and len(limpa.split()) >= 2
                ):
                    return limpa
        return None

    # -------------------------------------------------------------------- resumo
    def _resumo(self, paginas: list[str], fatura: FaturaExtraida) -> None:
        pagina = next((p for p in paginas if "RESUMO DA FATURA ATUAL" in p), "")
        if not pagina:
            fatura.avisos.append("Página de resumo da fatura não encontrada.")
            return

        fatura.saldo_anterior = _valor_na_linha(pagina, "Fatura anterior")
        fatura.total_compras = _valor_na_linha(
            pagina, "Total de compras de todos os cartões"
        )
        fatura.total_iof = _valor_na_linha(
            pagina, "IOF de compras internacionais"
        )

        total = _valor_na_linha(pagina, "Total a pagar")
        if total is not None:
            fatura.valor_total = total

        fatura.valor_minimo = _valor_na_linha(
            pagina, "Pagamento mínimo para não ficar em atraso"
        )

        for linha in pagina.splitlines():
            if "Limite total" in linha:
                valores = re.findall(VALOR, linha)
                if len(valores) >= 2:
                    utilizado = parse_moeda(valores[0])
                    segundo = parse_moeda(valores[1])
                    fatura.limite_utilizado = utilizado
                    if fatura.limite_total is None:
                        fatura.limite_total = segundo
                    if fatura.limite_total and utilizado is not None:
                        fatura.limite_disponivel = q2(
                            fatura.limite_total - utilizado
                        )
                break

        if fatura.valor_total is None:
            fatura.avisos.append("Total da fatura não encontrado no resumo.")
        if fatura.valor_minimo is None:
            fatura.avisos.append("Pagamento mínimo não encontrado no resumo.")

    # --------------------------------------------------------------------- taxas
    def _taxas(self, paginas: list[str], fatura: FaturaExtraida) -> None:
        pagina = next((p for p in paginas if "Juros rotativo" in p), "")
        if not pagina:
            fatura.avisos.append(
                "Página de encargos não encontrada; as taxas terão de ser informadas."
            )
            return

        rotativo = re.search(
            r"Juros rotativo\s+([\d.,]+)%\s+ao m[eê]s\s+CET\s+([\d.,]+)%\s+ao ano",
            pagina,
            re.IGNORECASE,
        )
        if rotativo:
            fatura.taxa_rotativo_mes = parse_percentual(rotativo.group(1))
            fatura.cet_rotativo_ano = parse_percentual(rotativo.group(2))

        atraso = re.search(
            r"Juros e mora em caso de atraso\s+([\d.,]+)%\s+ao m[eê]s"
            r"\s*\+\s*([\d.,]+)%\s+multa"
            r"(?:\s+CET:?\s+([\d.,]+)%\s+ao ano)?",
            pagina,
            re.IGNORECASE,
        )
        if atraso:
            fatura.taxa_atraso_mes = parse_percentual(atraso.group(1))
            fatura.multa_pct = parse_percentual(atraso.group(2))
            if atraso.group(3):
                fatura.cet_atraso_ano = parse_percentual(atraso.group(3))

        pagina_dois = next((p for p in paginas if "Parcelar em" in p), "")
        parcelamento = re.search(
            r"\(([\d.,]+)%\s*a\.m\.\)", pagina_dois, re.IGNORECASE
        )
        if parcelamento:
            fatura.taxa_parcelamento_mes = parse_percentual(parcelamento.group(1))

        if fatura.taxa_rotativo_mes is None:
            fatura.avisos.append("Taxa do rotativo não encontrada na fatura.")
        if fatura.taxa_atraso_mes is None:
            fatura.avisos.append("Taxa de atraso (juros + mora) não encontrada.")
        if fatura.multa_pct is None:
            fatura.avisos.append("Percentual de multa não encontrado.")

    # --------------------------------------------------------------- lançamentos
    def _lancamentos(self, paginas: list[str], fatura: FaturaExtraida) -> None:
        pagina = next((p for p in paginas if "TRANSAÇÕES DE" in p), "")
        if not pagina:
            fatura.avisos.append(
                "Página de transações não encontrada; nenhum lançamento foi importado."
            )
            return

        secao_atual: str | None = None
        portador_atual: str | None = None
        ultimo: LancamentoExtraido | None = None
        dentro_do_bloco = False

        for linha_original in pagina.splitlines():
            linha = (
                linha_original.replace("−", "-")
                .replace("–", "-")
                .replace("—", "-")
                .strip()
            )
            if not linha:
                continue

            if linha.startswith("TRANSAÇÕES DE"):
                dentro_do_bloco = True
                continue
            if not dentro_do_bloco:
                continue
            if any(termo in linha.lower() for termo in TERMOS_IGNORADOS):
                continue

            transacao = PADRAO_TRANSACAO.match(linha)
            if transacao:
                item = self._montar_lancamento(
                    transacao, fatura, secao_atual, portador_atual, linha_original
                )
                if item is not None:
                    fatura.lancamentos.append(item)
                    ultimo = item
                continue

            if linha.startswith("Conversão") or linha.startswith("Conversao"):
                conversao = PADRAO_CONVERSAO.match(linha)
                if conversao and ultimo is not None:
                    ultimo.cotacao = parse_moeda(conversao.group(1))
                    ultimo.moeda = "USD"
                continue

            moeda = PADRAO_USD.match(linha)
            if moeda and ultimo is not None:
                ultimo.valor_original = parse_moeda(moeda.group(1))
                ultimo.moeda = "USD"
                continue

            secao = PADRAO_SECAO.match(linha)
            if secao:
                nome = secao.group(1).strip()
                subtotal = parse_moeda(secao.group(2))
                if "pagamentos e financiamentos" in nome.lower():
                    secao_atual = nome
                    portador_atual = None
                else:
                    secao_atual = nome
                    portador_atual = nome
                fatura.secoes.append(
                    SecaoExtraida(nome=nome, subtotal=subtotal, portador=portador_atual)
                )
                ultimo = None

    def _montar_lancamento(
        self,
        achado: re.Match[str],
        fatura: FaturaExtraida,
        secao: str | None,
        portador: str | None,
        linha_original: str,
    ) -> LancamentoExtraido | None:
        dia = int(achado.group(1))
        mes = MESES[achado.group(2)]
        final_cartao = achado.group(3)
        descricao = achado.group(4).strip()
        valor = parse_moeda(achado.group(5))
        if valor is None:
            return None

        ano = inferir_ano(
            dia,
            mes,
            fatura.periodo_inicio or fatura.data_fechamento,
            fatura.periodo_fim or fatura.data_vencimento,
        )
        try:
            data = date(ano, mes, dia)
        except ValueError:
            data = None

        parcela = PADRAO_PARCELA.search(descricao)
        numero = total = None
        if parcela:
            numero = int(parcela.group(1))
            total = int(parcela.group(2))
        estabelecimento = PADRAO_PARCELA.sub("", descricao).strip()
        estabelecimento = re.sub(r"\s{2,}", " ", estabelecimento)

        minusculo = descricao.lower()
        if secao and "pagamentos e financiamentos" in secao.lower():
            tipo = "pagamento" if minusculo.startswith("pagamento") else "financiamento"
        elif minusculo.startswith("iof"):
            tipo = "iof"
        elif valor < 0:
            tipo = "estorno"
        else:
            tipo = "compra"

        return LancamentoExtraido(
            data=data,
            descricao=descricao,
            estabelecimento=estabelecimento,
            valor=valor,
            tipo=tipo,
            final_cartao=final_cartao,
            portador=portador,
            parcela_numero=numero,
            parcela_total=total,
            secao=secao,
            origem=linha_original.strip(),
        )

    # ------------------------------------------------------------------ finalizar
    def _finalizar(self, texto: str, fatura: FaturaExtraida) -> None:
        if fatura.valor_total is None and fatura.lancamentos:
            soma = fatura.soma_nao_pagamentos() - fatura.soma_pagamentos()
            fatura.avisos.append(
                "Total da fatura não encontrado; a soma dos lançamentos é "
                f"R$ {soma:.2f}.".replace(".", ",")
            )

        if fatura.data_vencimento is None:
            fatura.avisos.append(
                "Data de vencimento não encontrada; o status de atraso não pode ser calculado."
            )

        if not fatura.lancamentos:
            raise FalhaParsing(
                "Nenhum lançamento foi reconhecido na página de transações."
            )

        # Confiança simples: proporção dos campos essenciais encontrados.
        essenciais = (
            fatura.data_vencimento,
            fatura.valor_total,
            fatura.valor_minimo,
            fatura.taxa_rotativo_mes,
            fatura.taxa_atraso_mes,
            fatura.multa_pct,
        )
        encontrados = sum(1 for campo in essenciais if campo is not None)
        fatura.confianca = round(encontrados / len(essenciais), 2)
