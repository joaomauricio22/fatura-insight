from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("saude/", views.saude, name="saude"),
    path("importar/", views.importar, name="importar"),
    path("importar/senha/", views.informar_senha_pdf, name="informar_senha_pdf"),
    path(
        "importar/senha/cancelar/",
        views.cancelar_senha_pdf,
        name="cancelar_senha_pdf",
    ),
    path(
        "senhas/<str:banco>/excluir/",
        views.esquecer_senha_banco,
        name="esquecer_senha_banco",
    ),
    path("faturas/<int:pk>/", views.fatura_detalhe, name="fatura_detalhe"),
    path(
        "faturas/<int:pk>/arquivo/<uuid:token>/",
        views.baixar_fatura,
        name="baixar_fatura",
    ),
    path("faturas/<int:pk>/revisar/", views.revisar_fatura, name="revisar_fatura"),
    path("faturas/<int:pk>/reabrir/", views.reabrir_fatura, name="reabrir_fatura"),
    path("faturas/<int:pk>/excluir/", views.excluir_fatura, name="excluir_fatura"),
    path(
        "faturas/<int:pk>/pagamentos/",
        views.registrar_pagamento,
        name="registrar_pagamento",
    ),
    path(
        "pagamentos/<int:pk>/excluir/",
        views.excluir_pagamento,
        name="excluir_pagamento",
    ),
    path("lancamentos/", views.lancamentos, name="lancamentos"),
    path(
        "lancamentos/<int:pk>/categorizar/",
        views.categorizar_lancamento,
        name="categorizar_lancamento",
    ),
    path(
        "rateios/<int:pk>/categorizar/",
        views.categorizar_rateio,
        name="categorizar_rateio",
    ),
    path("cartoes/", views.cartoes, name="cartoes"),
    path("categorias/", views.categorias, name="categorias"),
    path(
        "categorias/<int:pk>/excluir/",
        views.excluir_categoria,
        name="excluir_categoria",
    ),
    path("pessoas/", views.pessoas, name="pessoas"),
    path("pessoas/<int:pk>/editar/", views.editar_pessoa, name="editar_pessoa"),
    path("pessoas/<int:pk>/excluir/", views.excluir_pessoa, name="excluir_pessoa"),
    path("regras/", views.regras, name="regras"),
    path("regras/<int:pk>/excluir/", views.excluir_regra, name="excluir_regra"),
    path("regras/aplicar/", views.aplicar_regras_agora, name="aplicar_regras"),
]
