"""Limitação de tentativas de login por usuário e por endereço IP."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from ..models import TentativaLogin

MAX_TENTATIVAS_LOGIN = 5
JANELA_LOGIN_SEGUNDOS = 15 * 60


def obter_ip(request) -> str:
    """Devolve o IP do cliente, respeitando o proxy reverso quando presente."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def _identificadores(request, username: str) -> set[str]:
    identificadores: set[str] = set()
    ip = obter_ip(request)
    if ip:
        identificadores.add(f"ip:{ip}")
    usuario = (username or "").strip().lower()
    if usuario:
        identificadores.add(f"user:{usuario}")
    return identificadores


def login_bloqueado(request, username: str = "") -> bool:
    """True se o IP ou o usuário estiver em cooldown."""
    agora = timezone.now()
    for identificador in _identificadores(request, username):
        registro = TentativaLogin.objects.filter(
            identificador=identificador
        ).first()
        if registro and registro.bloqueado_ate and registro.bloqueado_ate > agora:
            return True
    return False


def registrar_falha_login(request, username: str) -> None:
    """Registra uma falha e aplica cooldown quando o limite é atingido."""
    agora = timezone.now()
    limite = agora - timedelta(seconds=JANELA_LOGIN_SEGUNDOS)
    for identificador in _identificadores(request, username):
        registro, _ = TentativaLogin.objects.get_or_create(
            identificador=identificador
        )
        if registro.bloqueado_ate and registro.bloqueado_ate > agora:
            continue
        tentativas = 1 if registro.atualizado_em < limite else registro.tentativas + 1
        bloqueado_ate = None
        if tentativas >= MAX_TENTATIVAS_LOGIN:
            bloqueado_ate = agora + timedelta(seconds=JANELA_LOGIN_SEGUNDOS)
        TentativaLogin.objects.filter(identificador=identificador).update(
            tentativas=tentativas,
            atualizado_em=agora,
            bloqueado_ate=bloqueado_ate,
        )


def limpar_tentativas_login(request, username: str) -> None:
    """Remove as tentativas do IP e do usuário após um login bem-sucedido."""
    for identificador in _identificadores(request, username):
        TentativaLogin.objects.filter(identificador=identificador).delete()
