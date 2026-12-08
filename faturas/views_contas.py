"""Views de conta: login com limite de tentativas, dados e exclusão."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .services.login import (
    limpar_tentativas_login,
    login_bloqueado,
    registrar_falha_login,
)
from .services.workspace import excluir_conta


class LoginView(auth_views.LoginView):
    """Login padrão com limitação de tentativas por usuário e por IP."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("bloqueado", login_bloqueado(self.request))
        return context

    def post(self, request, *args, **kwargs):
        username = request.POST.get("username", "")
        if login_bloqueado(request, username):
            form = self.get_form()
            form.add_error(
                None,
                "Muitas tentativas de login. Aguarde alguns minutos e tente novamente.",
            )
            return self.render_to_response(
                self.get_context_data(form=form, bloqueado=True)
            )
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        limpar_tentativas_login(self.request, self.request.POST.get("username", ""))
        return super().form_valid(form)

    def form_invalid(self, form):
        registrar_falha_login(self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)


def minha_conta(request):
    form = PasswordChangeForm(user=request.user, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        update_session_auth_hash(request, form.user)
        messages.success(request, "Senha alterada com sucesso.")
        return redirect("minha_conta")

    return render(
        request,
        "faturas/conta.html",
        {"form": form, "workspace": getattr(request, "workspace", None)},
    )


@require_POST
def excluir_conta_view(request):
    usuario = request.user
    excluir_conta(usuario)
    logout(request)
    return redirect("login")
