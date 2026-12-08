from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from faturas.views_contas import LoginView, excluir_conta_view, minha_conta

urlpatterns = [
    path("admin/", admin.site.urls),
    path("contas/entrar/", LoginView.as_view(), name="login"),
    path("contas/sair/", auth_views.LogoutView.as_view(), name="logout"),
    path("contas/", minha_conta, name="minha_conta"),
    path("contas/excluir/", excluir_conta_view, name="excluir_conta"),
    path("", include("faturas.urls")),
]
