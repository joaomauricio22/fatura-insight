from datetime import date
from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.urls import reverse

from faturas.models import Cartao, Categoria, Fatura, Lancamento, Pagamento, Pessoa, Rateio, Regra
from faturas.services.categorizacao import aplicar_regras

from .utils import cliente_logado


@pytest.fixture
def fatura(workspace):
    cartao = Cartao.objects.create(workspace=workspace, nome="Nubank", banco="nubank")
    fatura = Fatura.objects.create(
        workspace=workspace,
        cartao=cartao,
        competencia="2026-11",
        banco_detectado="nubank",
        data_vencimento=date(2026, 11, 23),
        valor_total=Decimal("1000.00"),
        valor_minimo=Decimal("150.00"),
        taxa_rotativo_mes=Decimal("16.1"),
        taxa_atraso_mes=Decimal("17.1"),
        multa_pct=Decimal("2"),
        status="confirmada",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        data=date(2026, 10, 15),
        descricao_original="Mercado Teste",
        estabelecimento="Mercado Teste",
        valor=Decimal("1000.00"),
        tipo="compra",
    )
    return fatura


@pytest.mark.django_db
def test_reconciliacao_do_modelo(fatura):
    assert fatura.reconciliado
    assert fatura.total_calculado == Decimal("1000.00")
    assert fatura.diferenca_reconciliacao == Decimal("0.00")


@pytest.mark.django_db
def test_resultado_juros_do_modelo(fatura):
    resultado = fatura.resultado_juros(hoje=date(2026, 11, 24))
    assert resultado is not None
    assert resultado.status == "em_atraso"
    assert resultado.dias_atraso == 1
    assert resultado.total_encargos > 0


@pytest.mark.django_db
def test_pagamento_altera_resultado(fatura):
    Pagamento.objects.create(
        fatura=fatura, data=date(2026, 11, 20), valor=Decimal("1000.00")
    )
    resultado = fatura.resultado_juros(hoje=date(2026, 11, 24))
    assert resultado.status == "paga"
    assert resultado.total_encargos == Decimal("0.00")


@pytest.mark.django_db
def test_paginas_principais_respondem(client, fatura):
    paginas = [
        reverse("dashboard"),
        reverse("importar"),
        reverse("lancamentos"),
        reverse("cartoes"),
        reverse("categorias"),
        reverse("pessoas"),
        reverse("regras"),
        reverse("fatura_detalhe", args=[fatura.pk]),
        reverse("revisar_fatura", args=[fatura.pk]),
    ]
    for url in paginas:
        resposta = client.get(url)
        assert resposta.status_code == 200, f"{url} retornou {resposta.status_code}"


@pytest.mark.django_db
def test_categorizar_lancamento(client, fatura):
    categoria = Categoria.objects.get(nome="Mercado")
    pessoa = Pessoa.objects.create(workspace=fatura.workspace, nome="João")
    lancamento = fatura.lancamentos.first()

    resposta = client.post(
        reverse("categorizar_lancamento", args=[lancamento.pk]),
        {"categoria": categoria.pk, "pessoa": pessoa.pk},
    )

    assert resposta.status_code == 302
    rateio = lancamento.rateios.first()
    rateio.refresh_from_db()
    assert rateio.categoria == categoria
    assert rateio.pessoa == pessoa


@pytest.mark.django_db
def test_categorizar_rateio_individual_nao_altera_outras_parcelas(client, workspace):
    categoria_a = Categoria.objects.get(nome="Mercado")
    categoria_b = Categoria.objects.get(nome="Transporte")
    joao = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    maria = Pessoa.objects.create(workspace=workspace, nome="Maria", cor="#db2777")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra dividida",
        valor=Decimal("30.00"),
    )
    primeiro = Rateio.objects.update_or_create(
        lancamento=lancamento,
        defaults={
            "valor": Decimal("10.00"),
            "categoria": categoria_a,
            "pessoa": joao,
        },
    )[0]
    segundo = Rateio.objects.create(
        lancamento=lancamento,
        valor=Decimal("20.00"),
        categoria=categoria_a,
        pessoa=maria,
    )

    resposta = client.post(
        reverse("categorizar_rateio", args=[segundo.pk]),
        {"categoria": categoria_b.pk, "pessoa": joao.pk},
    )
    assert resposta.status_code == 302

    primeiro.refresh_from_db()
    segundo.refresh_from_db()
    assert primeiro.categoria == categoria_a
    assert primeiro.pessoa == joao
    assert segundo.categoria == categoria_b
    assert segundo.pessoa == joao

    conteudo = client.get(reverse("fatura_detalhe", args=[fatura.pk])).content.decode()
    assert reverse("categorizar_rateio", args=[primeiro.pk]) in conteudo
    assert reverse("categorizar_rateio", args=[segundo.pk]) in conteudo
    assert "Lançamento dividido em 2 parcelas" in conteudo


@pytest.mark.django_db
def test_categorizar_com_ids_inexistentes_nao_quebra(client, fatura):
    lancamento = fatura.lancamentos.first()
    rateio = lancamento.rateios.get()

    resposta = client.post(
        reverse("categorizar_lancamento", args=[lancamento.pk]),
        {"categoria": "999999", "pessoa": ""},
    )
    assert resposta.status_code == 302
    rateio.refresh_from_db()
    assert rateio.categoria_id is None

    resposta = client.post(
        reverse("categorizar_lancamento", args=[lancamento.pk]),
        {"categoria": "", "pessoa": "999999"},
    )
    assert resposta.status_code == 302
    rateio.refresh_from_db()
    assert rateio.pessoa_id is None


@pytest.mark.django_db
def test_categorizar_criando_regra(client, fatura):
    categoria = Categoria.objects.get(nome="Mercado")
    lancamento = fatura.lancamentos.first()

    client.post(
        reverse("categorizar_lancamento", args=[lancamento.pk]),
        {"categoria": categoria.pk, "criar_regra": "1"},
    )

    regra = Regra.objects.get(padrao="Mercado Teste")
    assert regra.categoria == categoria


@pytest.mark.django_db
def test_registrar_pagamento(client, fatura):
    resposta = client.post(
        reverse("registrar_pagamento", args=[fatura.pk]),
        {"data": "2026-11-24", "valor": "250.00", "observacao": "parcial"},
    )
    assert resposta.status_code == 302
    pagamento = fatura.pagamentos.first()
    assert pagamento.valor == Decimal("250.00")
    assert fatura.valor_pago == Decimal("250.00")


@pytest.mark.django_db
def test_excluir_pagamento(client, fatura):
    pagamento = Pagamento.objects.create(
        fatura=fatura, data=date(2026, 11, 20), valor=Decimal("100.00")
    )
    resposta = client.post(reverse("excluir_pagamento", args=[pagamento.pk]))
    assert resposta.status_code == 302
    assert not Pagamento.objects.filter(pk=pagamento.pk).exists()


@pytest.mark.django_db
def test_fatura_sem_dados_de_juros_nao_quebra(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="nubank",
        status="confirmada",
    )
    resposta = client.get(reverse("fatura_detalhe", args=[fatura.pk]))
    assert resposta.status_code == 200


@pytest.mark.django_db
def test_fatura_sem_total_nao_e_reconciliada(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="nubank",
        valor_total=None,
        status="revisao",
    )
    assert not fatura.reconciliado

    for url in (
        reverse("fatura_detalhe", args=[fatura.pk]),
        reverse("revisar_fatura", args=[fatura.pk]),
    ):
        resposta = client.get(url)
        assert resposta.status_code == 200
        assert "Total da fatura não encontrado" in resposta.content.decode()


@pytest.mark.django_db
def test_pdf_so_e_baixado_com_token_valido(tmp_path, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        valor_total=Decimal("100.00"),
    )
    fatura.arquivo.save("fatura.pdf", ContentFile(b"%PDF-teste"), save=True)

    cliente = cliente_logado()
    url = reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo])
    resposta = cliente.get(url)
    assert resposta.status_code == 200
    assert resposta["Content-Type"] == "application/pdf"
    assert resposta["Content-Disposition"].startswith("attachment;")
    assert b"".join(resposta.streaming_content) == b"%PDF-teste"

    url_errada = reverse("baixar_fatura", args=[fatura.pk, uuid4()])
    assert cliente.get(url_errada).status_code == 404
    assert cliente.get(fatura.arquivo.url).status_code == 404


@pytest.mark.django_db
def test_download_migra_pdf_do_local_antigo(tmp_path, settings, workspace):
    settings.BASE_DIR = tmp_path
    settings.MEDIA_ROOT = tmp_path / "privado"
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        valor_total=Decimal("100.00"),
        arquivo="faturas/antigo.pdf",
    )
    antigo = tmp_path / "dados" / "media" / "faturas" / "antigo.pdf"
    antigo.parent.mkdir(parents=True)
    antigo.write_bytes(b"%PDF-antigo")

    cliente = cliente_logado()
    resposta = cliente.get(
        reverse("baixar_fatura", args=[fatura.pk, fatura.token_arquivo])
    )

    assert resposta.status_code == 200
    assert b"".join(resposta.streaming_content) == b"%PDF-antigo"
    assert not antigo.exists()
    assert (tmp_path / "privado" / "faturas" / "antigo.pdf").is_file()


@pytest.mark.django_db
def test_divergencia_por_secao_aparece_mesmo_com_total_correto(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        valor_total=Decimal("100.00"),
        saldo_anterior=Decimal("0"),
        status="revisao",
        secoes_impressas=[
            {"nome": "Cartão 4362", "subtotal": "100.00", "portador": "João"}
        ],
    )
    Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra A",
        valor=Decimal("150.01"),
        secao="Cartão 4362",
        portador="João",
    )
    Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Estorno",
        valor=Decimal("-50.00"),
        secao="Outros",
    )

    assert fatura.total_dentro_tolerancia
    assert not fatura.reconciliado
    avisos = fatura.avisos_reconciliacao_secoes()
    assert len(avisos) == 1
    assert "Cartão 4362" in avisos[0]

    resposta = client.get(reverse("revisar_fatura", args=[fatura.pk]))
    assert resposta.status_code == 200
    assert "O total geral bate, mas há divergências por seção" in resposta.content.decode()
    assert "Divergência de R$ 0,01" not in resposta.content.decode()


@pytest.mark.django_db
def test_secoes_repetidas_do_mesmo_portador_sao_agregadas(workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="nubank",
        valor_total=Decimal("200.00"),
        saldo_anterior=Decimal("0"),
        secoes_impressas=[
            {"nome": "Maria Silva", "subtotal": "100.00", "portador": "Maria Silva"},
            {"nome": "Maria Silva", "subtotal": "100.00", "portador": "Maria Silva"},
        ],
    )
    for final in ("1111", "2222"):
        Lancamento.objects.create(
            fatura=fatura,
            estabelecimento="Compra",
            valor=Decimal("100.00"),
            secao="Maria Silva",
            portador="Maria Silva",
            final_cartao=final,
        )

    assert fatura.reconciliado
    assert fatura.avisos_reconciliacao_secoes() == []


@pytest.mark.django_db
def test_fatura_duplicada_nao_entra_nos_totais(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="duplicada",
        valor_total=Decimal("100.00"),
    )
    Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra duplicada",
        valor=Decimal("100.00"),
    )

    painel = client.get(reverse("dashboard"))
    lancamentos = client.get(reverse("lancamentos"))
    assert "Compra duplicada" not in painel.content.decode()
    assert "Compra duplicada" not in lancamentos.content.decode()


@pytest.mark.django_db
def test_barras_interativas_e_degrade_proporcional(client, workspace):
    cartao = Cartao.objects.create(workspace=workspace, nome="Itaú", banco="itau")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        cartao=cartao,
        valor_total=Decimal("600.00"),
        status="confirmada",
    )
    mercado = Categoria.objects.get(nome="Mercado")
    lazer = Categoria.objects.get(nome="Lazer")
    transporte = Categoria.objects.get(nome="Transporte")
    casa = Categoria.objects.get(nome="Casa")
    joao = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    maria = Pessoa.objects.create(workspace=workspace, nome="Maria", cor="#db2777")

    for estabelecimento, valor, categoria, pessoa in (
        ("Mercado grande", Decimal("300.00"), mercado, joao),
        ("Lazer médio", Decimal("200.00"), lazer, maria),
        ("Transporte pequeno", Decimal("100.00"), transporte, joao),
        ("Casa zero", Decimal("0.00"), casa, maria),
    ):
        lancamento = Lancamento.objects.create(
            fatura=fatura,
            estabelecimento=estabelecimento,
            valor=valor,
        )
        Rateio.objects.update_or_create(
            lancamento=lancamento,
            defaults={
                "valor": valor,
                "categoria": categoria,
                "pessoa": pessoa,
            },
        )

    painel = client.get(reverse("dashboard")).content.decode()
    assert "linear-gradient" in painel
    assert "data-tooltip" in painel
    assert f"/lancamentos/?status=confirmada&amp;somente_gastos=1&amp;competencia=2026-11&amp;categoria={mercado.pk}" in painel
    assert f"/lancamentos/?status=confirmada&amp;somente_gastos=1&amp;competencia=2026-11&amp;pessoa={joao.pk}" in painel
    assert "width: 33.3%" in painel
    assert "width: 66.7%" in painel
    assert "width: 100.0%" in painel
    assert "width: 0.0%" in painel
    assert "width: 33,3%" not in painel

    detalhe = client.get(reverse("fatura_detalhe", args=[fatura.pk])).content.decode()
    assert f"?fatura={fatura.pk}&amp;somente_gastos=1&amp;categoria={mercado.pk}" in detalhe
    assert f"?fatura={fatura.pk}&amp;somente_gastos=1&amp;pessoa={joao.pk}" in detalhe
    assert "linear-gradient" in detalhe


@pytest.mark.django_db
def test_painel_nao_conta_pagamentos_como_gastos_da_pessoa(client, workspace):
    pessoa = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )
    for tipo, valor in (("compra", Decimal("100.00")), ("pagamento", Decimal("-20.00"))):
        lancamento = Lancamento.objects.create(
            fatura=fatura,
            estabelecimento="Compra" if tipo == "compra" else "Pagamento",
            valor=valor,
            tipo=tipo,
        )
        Rateio.objects.update_or_create(
            lancamento=lancamento,
            defaults={"valor": valor, "pessoa": pessoa},
        )

    resposta = client.get(reverse("dashboard"))
    item = next(
        item for item in resposta.context["por_pessoa"] if item["pessoa_id"] == pessoa.pk
    )
    assert item["total"] == Decimal("100.00")
    assert item["qtd"] == 1


@pytest.mark.django_db
def test_filtros_de_escopo_status_e_somente_gastos(client, workspace):
    confirmada = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="confirmada",
    )
    revisao = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-10",
        banco_detectado="itau",
        status="revisao",
    )
    Lancamento.objects.create(
        fatura=confirmada,
        estabelecimento="Compra confirmada",
        valor=Decimal("100.00"),
    )
    pagamento = Lancamento.objects.create(
        fatura=confirmada,
        estabelecimento="Pagamento confirmado",
        valor=Decimal("-20.00"),
        tipo="pagamento",
    )
    Lancamento.objects.create(
        fatura=revisao,
        estabelecimento="Compra em revisão",
        valor=Decimal("50.00"),
    )

    conteudo = client.get(
        reverse("lancamentos"), {"status": "confirmada"}
    ).content.decode()
    assert "Compra confirmada" in conteudo
    assert "Pagamento confirmado" in conteudo
    assert "Compra em revisão" not in conteudo

    conteudo = client.get(
        reverse("lancamentos"), {"somente_gastos": "1"}
    ).content.decode()
    assert "Compra confirmada" in conteudo
    assert "Pagamento confirmado" not in conteudo
    assert "Compra em revisão" in conteudo
    assert pagamento.estabelecimento not in conteudo


@pytest.mark.django_db
def test_barras_de_fatura_duplicada_nao_tem_link(client, workspace):
    categoria = Categoria.objects.get(nome="Mercado")
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="duplicada",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra",
        valor=Decimal("10.00"),
    )
    Rateio.objects.update_or_create(
        lancamento=lancamento,
        defaults={"valor": Decimal("10.00"), "categoria": categoria},
    )

    conteudo = client.get(reverse("fatura_detalhe", args=[fatura.pk])).content.decode()
    assert 'class="bar-link bar-static"' in conteudo
    assert 'tabindex="0"' in conteudo
    assert 'role="img"' in conteudo
    assert "Resumo de Mercado" in conteudo
    assert f"?fatura={fatura.pk}&amp;somente_gastos=1" not in conteudo


@pytest.mark.django_db
def test_filtro_de_fatura_nos_lancamentos(client, workspace):
    cartao = Cartao.objects.create(workspace=workspace, nome="Itaú", banco="itau")
    fatura_1 = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-10",
        banco_detectado="itau",
        cartao=cartao,
    )
    fatura_2 = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        cartao=cartao,
    )
    Lancamento.objects.create(
        fatura=fatura_1,
        estabelecimento="Compra outubro",
        valor=Decimal("10.00"),
    )
    Lancamento.objects.create(
        fatura=fatura_2,
        estabelecimento="Compra novembro",
        valor=Decimal("20.00"),
    )

    resposta = client.get(reverse("lancamentos"), {"fatura": fatura_1.pk})
    conteudo = resposta.content.decode()
    assert "Compra outubro" in conteudo
    assert "Compra novembro" not in conteudo


@pytest.mark.django_db
def test_lancamento_novo_recebe_rateio_automatico(workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra",
        valor=Decimal("25.00"),
    )
    assert lancamento.rateios.count() == 1
    assert lancamento.rateios.get().valor == Decimal("25.00")


@pytest.mark.django_db
def test_competencia_invalida_e_rejeitada_pelo_modelo(workspace):
    from django.core.exceptions import ValidationError

    fatura = Fatura.objects.create(
        workspace=workspace, competencia="invalida", banco_detectado="itau"
    )
    with pytest.raises(ValidationError):
        fatura.full_clean()


@pytest.mark.django_db
def test_rateio_principal_acompanha_valor_e_e_recriado_se_removido(workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra",
        valor=Decimal("25.00"),
    )
    rateio = lancamento.rateios.get()

    lancamento.valor = Decimal("30.00")
    lancamento.save(update_fields=["valor"])
    rateio.refresh_from_db()
    assert rateio.valor == Decimal("30.00")

    rateio.delete()
    assert not lancamento.rateios.exists()
    lancamento.save(update_fields=["valor"])
    assert lancamento.rateios.get().valor == Decimal("30.00")


@pytest.mark.django_db
def test_filtros_categoria_e_pessoa_usam_o_mesmo_rateio(client, workspace):
    categoria_a = Categoria.objects.get(nome="Mercado")
    categoria_b = Categoria.objects.get(nome="Lazer")
    joao = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    maria = Pessoa.objects.create(workspace=workspace, nome="Maria", cor="#db2777")
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra dividida",
        valor=Decimal("30.00"),
    )
    Rateio.objects.update_or_create(
        lancamento=lancamento,
        defaults={
            "valor": Decimal("10.00"),
            "categoria": categoria_a,
            "pessoa": joao,
        },
    )
    Rateio.objects.create(
        lancamento=lancamento,
        valor=Decimal("20.00"),
        categoria=categoria_b,
        pessoa=maria,
    )

    resposta = client.get(
        reverse("lancamentos"),
        {"categoria": categoria_a.pk, "pessoa": maria.pk},
    )
    assert "Compra dividida" not in resposta.content.decode()

    resposta = client.get(
        reverse("lancamentos"),
        {"categoria": categoria_a.pk, "pessoa": joao.pk},
    )
    assert "Compra dividida" in resposta.content.decode()
    item = resposta.context["pagina"][0]
    assert item.valor_exibicao == Decimal("10.00")
    assert item.valor_parcial is True
    assert [rateio.categoria for rateio in item.rateios_exibicao] == [categoria_a]

    resposta = client.get(
        reverse("lancamentos"),
        {"categoria": categoria_b.pk, "pessoa": maria.pk},
    )
    item = resposta.context["pagina"][0]
    assert item.valor_exibicao == Decimal("20.00")
    assert item.valor_parcial is True
    assert [rateio.pessoa for rateio in item.rateios_exibicao] == [maria]


@pytest.mark.django_db
def test_lista_lancamentos_mostra_parcelas_sem_classificacao(client, workspace):
    categoria = Categoria.objects.get(nome="Mercado")
    pessoa = Pessoa.objects.create(workspace=workspace, nome="João", cor="#2563eb")
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra parcialmente classificada",
        valor=Decimal("30.00"),
    )
    Rateio.objects.update_or_create(
        lancamento=lancamento,
        defaults={
            "valor": Decimal("10.00"),
            "categoria": categoria,
            "pessoa": pessoa,
        },
    )
    Rateio.objects.create(lancamento=lancamento, valor=Decimal("20.00"))

    resposta = client.get(reverse("lancamentos"))
    conteudo = resposta.content.decode()
    assert "Sem categoria" in conteudo
    assert "Sem pessoa" in conteudo
    assert "R$ 20,00" in conteudo
    assert len(resposta.context["pagina"][0].rateios_exibicao) == 2


@pytest.mark.django_db
def test_filtro_de_tipo_invalido_mostra_erro(client):
    resposta = client.get(reverse("lancamentos"), {"tipo": "inexistente"})
    assert "Filtro inválido" in resposta.content.decode()


@pytest.mark.django_db
def test_remover_lancamento_com_id_invalido_nao_quebra(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    resposta = client.post(
        reverse("revisar_fatura", args=[fatura.pk]),
        {"acao": "excluir_lancamento", "lancamento": "abc"},
    )
    assert resposta.status_code == 302


@pytest.mark.django_db
def test_confirmacoes_escapam_nomes_com_aspas(client, workspace):
    Categoria.objects.create(workspace=workspace, nome="D'Água", cor="#2563eb")
    Pessoa.objects.create(workspace=workspace, nome="D'Água", cor="#2563eb")
    Fatura.objects.create(workspace=workspace, competencia="d'água", banco_detectado="itau")

    for url in (reverse("categorias"), reverse("pessoas"), reverse("importar")):
        resposta = client.get(url)
        assert resposta.status_code == 200
        assert "\\u0027" in resposta.content.decode()


@pytest.mark.django_db
def test_filtro_de_cartao_ou_banco_nos_lancamentos(client, workspace):
    cartao_itau = Cartao.objects.create(workspace=workspace, nome="Itaú Platinum", banco="itau", final="4362")
    cartao_nu = Cartao.objects.create(workspace=workspace, nome="Nubank", banco="nubank", final="1234")
    fatura_itau = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        cartao=cartao_itau,
    )
    fatura_nu = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="nubank",
        cartao=cartao_nu,
    )
    cartao_itau_2 = Cartao.objects.create(workspace=workspace, nome="Itaú Latam", banco="itau", final="1111")
    fatura_itau_2 = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-10",
        banco_detectado="itau",
        cartao=cartao_itau_2,
    )
    fatura_sem_cartao = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-09",
        banco_detectado="itau",
    )
    Lancamento.objects.create(
        fatura=fatura_itau,
        estabelecimento="Compra Itaú",
        valor=Decimal("10.00"),
    )
    Lancamento.objects.create(
        fatura=fatura_nu,
        estabelecimento="Compra Nubank",
        valor=Decimal("20.00"),
    )
    Lancamento.objects.create(
        fatura=fatura_itau_2,
        estabelecimento="Compra Itaú 2",
        valor=Decimal("40.00"),
    )
    Lancamento.objects.create(
        fatura=fatura_sem_cartao,
        estabelecimento="Compra sem cartão",
        valor=Decimal("30.00"),
    )

    resposta = client.get(reverse("lancamentos"), {"cartao": cartao_itau.pk})
    assert resposta.status_code == 200
    conteudo = resposta.content.decode()
    assert "Compra Itaú" in conteudo
    assert "Compra Nubank" not in conteudo
    assert "Compra sem cartão" not in conteudo

    resposta = client.get(reverse("lancamentos"), {"banco": "itau"})
    conteudo = resposta.content.decode()
    assert "Compra Itaú" in conteudo
    assert "Compra Itaú 2" in conteudo
    assert "Compra sem cartão" in conteudo
    assert "Compra Nubank" not in conteudo

    resposta = client.get(
        reverse("lancamentos"),
        {"banco": "itau", "cartao": cartao_itau.pk},
    )
    conteudo = resposta.content.decode()
    assert "Compra Itaú" in conteudo
    assert "Compra Itaú 2" not in conteudo
    assert "Compra sem cartão" not in conteudo

    resposta = client.get(reverse("lancamentos"), {"cartao": "sem"})
    conteudo = resposta.content.decode()
    assert "Compra sem cartão" in conteudo
    assert "Compra Itaú" not in conteudo
    assert "Compra Nubank" not in conteudo


@pytest.mark.django_db
def test_filtro_invalido_nao_ignora_parametro(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", banco_detectado="itau"
    )
    Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra visível sem filtro",
        valor=Decimal("10.00"),
    )

    for valor in ("abc", "²", "999999999999999999999999"):
        resposta = client.get(reverse("lancamentos"), {"cartao": valor})
        assert resposta.status_code == 200
        assert "Filtro inválido" in resposta.content.decode()
        assert "Compra visível sem filtro" not in resposta.content.decode()


@pytest.mark.django_db
def test_fatura_duplicada_nao_pode_ser_reativada(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="duplicada",
    )

    resposta = client.post(
        reverse("revisar_fatura", args=[fatura.pk]),
        {"acao": "confirmar"},
    )
    assert resposta.status_code == 302
    assert resposta.url == reverse("fatura_detalhe", args=[fatura.pk])
    fatura.refresh_from_db()
    assert fatura.status == "duplicada"

    resposta = client.post(reverse("reabrir_fatura", args=[fatura.pk]))
    assert resposta.status_code == 302
    fatura.refresh_from_db()
    assert fatura.status == "duplicada"


@pytest.mark.django_db
def test_excluir_lancamento_nao_aceita_id_de_outra_fatura(client, workspace):
    fatura_a = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-10",
        banco_detectado="itau",
        status="revisao",
    )
    fatura_b = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="revisao",
    )
    lancamento_b = Lancamento.objects.create(
        fatura=fatura_b,
        estabelecimento="Compra da outra fatura",
        valor=Decimal("10.00"),
    )

    resposta = client.post(
        reverse("revisar_fatura", args=[fatura_a.pk]),
        {"acao": "excluir_lancamento", "lancamento": lancamento_b.pk},
    )

    assert resposta.status_code == 302
    assert Lancamento.objects.filter(pk=lancamento_b.pk).exists()


@pytest.mark.django_db
def test_fatura_duplicada_nao_aceita_pagamento_nem_categorizacao(client, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="duplicada",
    )
    lancamento = Lancamento.objects.create(
        fatura=fatura,
        estabelecimento="Compra",
        valor=Decimal("100.00"),
    )
    rateio = lancamento.rateios.get()
    categoria = Categoria.objects.get(nome="Mercado")

    resposta = client.post(
        reverse("registrar_pagamento", args=[fatura.pk]),
        {"data": "2026-11-24", "valor": "10.00"},
    )
    assert resposta.status_code == 302
    assert not fatura.pagamentos.exists()

    resposta = client.post(
        reverse("categorizar_lancamento", args=[lancamento.pk]),
        {"categoria": categoria.pk},
    )
    assert resposta.status_code == 302
    rateio.refresh_from_db()
    assert rateio.categoria_id is None

    regra = Regra.objects.create(
        workspace=workspace,
        padrao="Compra",
        categoria=categoria,
    )
    assert not aplicar_regras(lancamento, [regra])
    rateio.refresh_from_db()
    assert rateio.categoria_id is None


@pytest.mark.django_db
def test_resolver_duplicadas_exige_confirmacao_e_nao_altera_sem_duplicatas(workspace):
    fatura = Fatura.objects.create(
        workspace=workspace, competencia="2026-11", hash_sha256="unico"
    )

    with pytest.raises(CommandError):
        call_command("resolver_faturas_duplicadas", manter="mais-nova")

    call_command(
        "resolver_faturas_duplicadas",
        manter="mais-nova",
        confirmar=True,
        stdout=StringIO(),
    )

    fatura.refresh_from_db()
    assert fatura.hash_sha256 == "unico"


@pytest.mark.django_db
def test_hash_duplicado_e_bloqueado_no_banco(workspace):
    Fatura.objects.create(workspace=workspace, competencia="2026-11", hash_sha256="abc123")
    with transaction.atomic():
        with pytest.raises(IntegrityError):
            Fatura.objects.create(workspace=workspace, competencia="2026-12", hash_sha256="abc123")
