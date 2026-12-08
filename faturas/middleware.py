"""Resolução do workspace da requisição e helpers de autorização."""

from __future__ import annotations

from .models import Workspace
from .services.workspace import criar_workspace_para_usuario, workspace_do_usuario

SESSION_WORKSPACE_ID = "workspace_id"


class WorkspaceMiddleware:
    """Atribui ``request.workspace`` para usuários autenticados.

    A seleção é guardada na sessão. Usuários com mais de um vínculo usarão o
    workspace selecionado; caso contrário, o primeiro vínculo.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.workspace = None
        if request.user.is_authenticated:
            request.workspace = self._resolver(request)
        return self.get_response(request)

    def _resolver(self, request) -> Workspace | None:
        workspace_id = request.session.get(SESSION_WORKSPACE_ID)
        membro = None
        if workspace_id:
            membro = (
                request.user.workspaces.filter(workspace_id=workspace_id)
                .select_related("workspace")
                .first()
            )
        if membro is None:
            membro = (
                request.user.workspaces.select_related("workspace")
                .order_by("criado_em")
                .first()
            )
            if membro is not None:
                request.session[SESSION_WORKSPACE_ID] = membro.workspace_id
                request.session.modified = True
        return membro.workspace if membro else None


def workspace_atual(request) -> Workspace:
    """Devolve o workspace do usuário, criando-o se necessário (idempotente).

    Serve de rede de segurança para usuários legados que ainda não tenham
    workspace. Em operação normal o middleware já resolveu ``request.workspace``.
    """
    workspace = getattr(request, "workspace", None)
    if workspace is not None:
        return workspace

    workspace = workspace_do_usuario(request.user)
    if workspace is None:
        workspace = criar_workspace_para_usuario(request.user)
    request.workspace = workspace
    return workspace
