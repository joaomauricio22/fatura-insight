from datetime import date, timedelta
from decimal import Decimal
import os
import time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from faturas import views
from faturas.domain.tipos import FaturaExtraida, LancamentoExtraido
from faturas.models import Cartao, Fatura, SenhaBanco, TentativaPdf
from faturas.parsers.base import ErroImportacao, PdfProtegido
from faturas.parsers.itau import ItauParser
from faturas.services.importacao import (
    _tmp_dir,
    importar_pdf_de_caminho,
    limpar_temporarios_antigos,
)
from faturas.services.senhas import obter_senha_banco, salvar_senha_banco

from .utils import cliente_logado


def _cliente():
    return cliente_logado()


def _fatura_extraida():
    return FaturaExtraida(
        banco="itau",
        competencia="2026-11",
        data_vencimento=date(2026, 11, 10),
        valor_total=Decimal("10.00"),
        valor_minimo=Decimal("2.00"),
        saldo_anterior=Decimal("0"),
        lancamentos=[
            LancamentoExtraido(
                descricao="Compra teste",
                estabelecimento="Compra teste",
                valor=Decimal("10.00"),
                data=date(2026, 10, 10),
                tipo="compra",
            )
        ],
    )


@pytest.mark.django_db
def test_importacao_salva_senha_do_banco_detectado(tmp_path, monkeypatch, settings, workspace):
    settings.MEDIA_ROOT = tmp_path

    def extrair_falso(caminho, senha=None, on_banco_detectado=None):
        if senha != "certa":
            raise PdfProtegido("PDF protegido")
        if on_banco_detectado:
            on_banco_detectado("itau")
        return _fatura_extraida(), ItauParser()

    monkeypatch.setattr("faturas.services.importacao.extrair", extrair_falso)
    caminho = tmp_path / "entrada.pdf"
    caminho.write_bytes(b"pdf-falso-1")

    fatura = importar_pdf_de_caminho(
        caminho,
        senha="certa",
        lembrar_senha=True,
        workspace=workspace,
    )

    assert fatura.banco_detectado == "itau"
    assert obter_senha_banco(workspace, "itau") == "certa"
    registro = SenhaBanco.objects.get(workspace=workspace, banco="itau")
    assert bytes(registro.senha_criptografada) != b"certa"


@pytest.mark.django_db
def test_senha_correta_fica_salva_mesmo_se_parser_falhar(tmp_path, monkeypatch, settings, workspace):
    settings.MEDIA_ROOT = tmp_path

    def extrair_falso(caminho, senha=None, on_banco_detectado=None):
        if senha != "certa":
            raise PdfProtegido("PDF protegido")
        if on_banco_detectado:
            on_banco_detectado("itau")
        from faturas.parsers.base import FalhaParsing

        raise FalhaParsing("Layout não mapeado")

    monkeypatch.setattr("faturas.services.importacao.extrair", extrair_falso)
    caminho = tmp_path / "entrada-falha.pdf"
    caminho.write_bytes(b"pdf-falso-falha")

    from faturas.parsers.base import FalhaParsing

    with pytest.raises(FalhaParsing):
        importar_pdf_de_caminho(
            caminho, senha="certa", lembrar_senha=True, workspace=workspace
        )

    assert obter_senha_banco(workspace, "itau") == "certa"


@pytest.mark.django_db
def test_importacao_reutiliza_senha_salva(tmp_path, monkeypatch, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    salvar_senha_banco(workspace, "itau", "certa")

    def extrair_falso(caminho, senha=None, on_banco_detectado=None):
        if senha != "certa":
            raise PdfProtegido("PDF protegido")
        return _fatura_extraida(), ItauParser()

    monkeypatch.setattr("faturas.services.importacao.extrair", extrair_falso)
    caminho = tmp_path / "entrada-2.pdf"
    caminho.write_bytes(b"pdf-falso-2")

    fatura = importar_pdf_de_caminho(caminho, senha=None, workspace=workspace)
    assert fatura.pk is not None


@pytest.mark.django_db
def test_fluxo_token_senha_errada_e_acerto(tmp_path, monkeypatch, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="revisao",
    )

    def importar_falso(caminho, senha=None, cartao=None, hash_sha256=None, lembrar_senha=False, workspace=None):
        if senha != "certa":
            raise PdfProtegido("PDF protegido")
        return fatura

    monkeypatch.setattr(views, "importar_pdf_de_caminho", importar_falso)
    cliente = _cliente()
    arquivo = SimpleUploadedFile("itau.pdf", b"pdf-protegido-falso", content_type="application/pdf")

    resposta = cliente.post(
        reverse("importar"),
        {"arquivo": arquivo, "cartao": "", "senha": "", "lembrar_senha": "on"},
    )
    assert resposta.status_code == 302
    assert resposta.url == reverse("informar_senha_pdf")

    dados = cliente.session[views.SESSION_PDF_PENDENTE]
    caminho = views._caminho_pdf_pendente(dados["token"])
    assert caminho.is_file()

    resposta = cliente.get(reverse("informar_senha_pdf"))
    assert resposta.status_code == 200
    assert b"Senha incorreta" not in resposta.content

    resposta = cliente.post(
        reverse("informar_senha_pdf"),
        {"senha": "errada", "lembrar_senha": "on"},
    )
    assert resposta.status_code == 200
    assert b"Senha incorreta" in resposta.content
    assert caminho.is_file()

    token_anterior = cliente.session[views.SESSION_PDF_PENDENTE]["token"]
    resposta = cliente.post(
        reverse("importar"),
        {
            "arquivo": SimpleUploadedFile(
                "itau.pdf", b"pdf-protegido-falso", content_type="application/pdf"
            ),
            "cartao": "",
            "senha": "",
            "lembrar_senha": "on",
        },
    )
    assert resposta.url == reverse("informar_senha_pdf")
    pendente = cliente.session[views.SESSION_PDF_PENDENTE]
    assert pendente["token"] == token_anterior
    assert pendente["tentativas"] == 2

    resposta = cliente.post(
        reverse("informar_senha_pdf"),
        {"senha": "certa", "lembrar_senha": "on"},
    )
    assert resposta.status_code == 302
    assert resposta.url == reverse("revisar_fatura", args=[fatura.pk])
    assert views.SESSION_PDF_PENDENTE not in cliente.session
    assert not caminho.exists()


@pytest.mark.django_db
def test_reupload_com_senha_correta_nao_usa_atalho(monkeypatch, workspace):
    fatura = Fatura.objects.create(
        workspace=workspace,
        competencia="2026-11",
        banco_detectado="itau",
        status="revisao",
    )

    def importar_falso(caminho, senha=None, cartao=None, hash_sha256=None, lembrar_senha=False, workspace=None):
        if senha != "certa":
            raise PdfProtegido("PDF protegido")
        return fatura

    monkeypatch.setattr(views, "importar_pdf_de_caminho", importar_falso)
    cliente = _cliente()
    conteudo = b"pdf-protegido-falso"
    cliente.post(
        reverse("importar"),
        {"arquivo": SimpleUploadedFile("itau.pdf", conteudo), "cartao": "", "senha": ""},
    )

    resposta = cliente.post(
        reverse("importar"),
        {
            "arquivo": SimpleUploadedFile("itau.pdf", conteudo),
            "cartao": "",
            "senha": "certa",
            "lembrar_senha": "on",
        },
    )
    assert resposta.status_code == 302
    assert resposta.url == reverse("revisar_fatura", args=[fatura.pk])


@pytest.mark.django_db
def test_token_expira_e_arquivo_e_removido(monkeypatch):
    from django.test import RequestFactory

    def importar_falso(*args, **kwargs):
        raise PdfProtegido("PDF protegido")

    monkeypatch.setattr(views, "importar_pdf_de_caminho", importar_falso)
    cliente = _cliente()
    arquivo = SimpleUploadedFile("itau.pdf", b"pdf-protegido-falso")
    cliente.post(reverse("importar"), {"arquivo": arquivo, "cartao": "", "senha": ""})

    dados = cliente.session[views.SESSION_PDF_PENDENTE]
    caminho = views._caminho_pdf_pendente(dados["token"])
    dados["criado_em"] = time.time() - views.PRAZO_PDF_PENDENTE_SEGUNDOS - 1

    request = RequestFactory().get(reverse("informar_senha_pdf"))
    request.session = {views.SESSION_PDF_PENDENTE: dados}

    assert views._obter_pdf_pendente(request) is None
    assert not caminho.exists()
    assert views.SESSION_PDF_PENDENTE not in request.session


@pytest.mark.django_db
def test_limite_de_tentativas_remove_arquivo(monkeypatch):
    def importar_falso(*args, **kwargs):
        raise PdfProtegido("PDF protegido")

    monkeypatch.setattr(views, "importar_pdf_de_caminho", importar_falso)
    cliente = _cliente()
    arquivo = SimpleUploadedFile("itau.pdf", b"pdf-protegido-falso")
    cliente.post(reverse("importar"), {"arquivo": arquivo, "cartao": "", "senha": ""})

    dados = cliente.session[views.SESSION_PDF_PENDENTE]
    caminho = views._caminho_pdf_pendente(dados["token"])
    for _ in range(views.MAX_TENTATIVAS_SENHA):
        resposta = cliente.post(
            reverse("informar_senha_pdf"),
            {"senha": "errada", "lembrar_senha": "on"},
        )

    assert resposta.status_code == 302
    assert resposta.url == reverse("importar")
    assert not caminho.exists()
    assert views.SESSION_PDF_PENDENTE not in cliente.session

    resposta = cliente.post(
        reverse("importar"),
        {"arquivo": SimpleUploadedFile("itau.pdf", b"pdf-protegido-falso"), "cartao": "", "senha": ""},
    )
    assert resposta.status_code == 302
    assert resposta.url == reverse("importar")
    assert views.SESSION_PDF_PENDENTE not in cliente.session


@pytest.mark.django_db
def test_cancelar_remove_arquivo_temporario(monkeypatch):
    def importar_falso(*args, **kwargs):
        raise PdfProtegido("PDF protegido")

    monkeypatch.setattr(views, "importar_pdf_de_caminho", importar_falso)
    cliente = _cliente()
    arquivo = SimpleUploadedFile("itau.pdf", b"pdf-protegido-falso")
    cliente.post(reverse("importar"), {"arquivo": arquivo, "cartao": "", "senha": ""})

    dados = cliente.session[views.SESSION_PDF_PENDENTE]
    caminho = views._caminho_pdf_pendente(dados["token"])
    resposta = cliente.post(reverse("cancelar_senha_pdf"))

    assert resposta.status_code == 302
    assert not caminho.exists()
    assert views.SESSION_PDF_PENDENTE not in cliente.session


@pytest.mark.django_db
def test_falha_na_importacao_remove_arquivo_criado(tmp_path, monkeypatch, settings, workspace):
    settings.MEDIA_ROOT = tmp_path

    def extrair_falso(caminho, senha=None, on_banco_detectado=None):
        return _fatura_extraida(), ItauParser()

    def registrar_falso(*args, **kwargs):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr("faturas.services.importacao.extrair", extrair_falso)
    monkeypatch.setattr(
        "faturas.services.importacao._registrar_lancamentos", registrar_falso
    )
    caminho = tmp_path / "entrada.pdf"
    caminho.write_bytes(b"pdf-falso")

    with pytest.raises(RuntimeError):
        importar_pdf_de_caminho(caminho, workspace=workspace)

    assert not Fatura.objects.exists()
    assert list((tmp_path / "faturas").rglob("*.pdf")) == []


@pytest.mark.django_db
def test_cartao_selecionado_de_outro_banco_e_rejeitado(tmp_path, monkeypatch, settings, workspace):
    settings.MEDIA_ROOT = tmp_path
    cartao = Cartao.objects.create(workspace=workspace, nome="Nubank", banco="nubank")

    def extrair_falso(caminho, senha=None, on_banco_detectado=None):
        return _fatura_extraida(), ItauParser()

    monkeypatch.setattr("faturas.services.importacao.extrair", extrair_falso)
    caminho = tmp_path / "entrada.pdf"
    caminho.write_bytes(b"pdf-falso")

    with pytest.raises(ErroImportacao, match="cartão selecionado"):
        importar_pdf_de_caminho(caminho, cartao=cartao, workspace=workspace)


@pytest.mark.django_db
def test_contador_de_tentativas_expira_apos_quinze_minutos(workspace):
    hash_arquivo = "a" * 64
    assert views._reservar_tentativa_hash(workspace, hash_arquivo) == (1, False)
    TentativaPdf.objects.filter(workspace=workspace, hash_sha256=hash_arquivo).update(
        atualizado_em=timezone.now() - timedelta(minutes=16)
    )
    assert views._reservar_tentativa_hash(workspace, hash_arquivo) == (1, False)


@pytest.mark.django_db
def test_cooldown_bloqueia_novas_reservas(workspace):
    hash_arquivo = "b" * 64
    for tentativa in range(1, views.MAX_TENTATIVAS_SENHA + 1):
        assert views._reservar_tentativa_hash(workspace, hash_arquivo) == (
            tentativa,
            False,
        )
    views._marcar_cooldown_hash(workspace, hash_arquivo)
    assert views._reservar_tentativa_hash(workspace, hash_arquivo) == (
        views.MAX_TENTATIVAS_SENHA,
        True,
    )


def test_limpeza_remove_temporarios_antigos():
    diretorio = _tmp_dir()
    antigo = diretorio / "antigo-teste.pdf"
    recente = diretorio / "recente-teste.pdf"
    antigo_tmp = diretorio / "antigo-teste.tmp"
    antigo.write_bytes(b"antigo")
    recente.write_bytes(b"recente")
    antigo_tmp.write_bytes(b"antigo-tmp")
    os.utime(antigo, (time.time() - 3600, time.time() - 3600))
    os.utime(antigo_tmp, (time.time() - 3600, time.time() - 3600))
    try:
        limpar_temporarios_antigos(minutos=15)
        assert not antigo.exists()
        assert not antigo_tmp.exists()
        assert recente.exists()
    finally:
        antigo.unlink(missing_ok=True)
        antigo_tmp.unlink(missing_ok=True)
        recente.unlink(missing_ok=True)
