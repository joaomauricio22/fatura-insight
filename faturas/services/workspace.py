"""Criação e resolução de Workspace e suas categorias padrão."""

from __future__ import annotations

from django.contrib.auth import get_user_model

from ..models import Categoria, Workspace, WorkspaceMembership

CATEGORIAS_PADRAO = [
    ("Mercado", "#16a34a", True),
    ("Alimentação", "#d97706", True),
    ("Transporte", "#2563eb", True),
    ("Moradia", "#7c3aed", True),
    ("Saúde", "#dc2626", True),
    ("Educação", "#0891b2", True),
    ("Lazer", "#db2777", False),
    ("Assinaturas", "#4f46e5", False),
    ("Vestuário", "#0d9488", False),
    ("Casa", "#059669", False),
    ("Outros", "#475569", False),
]


def criar_categorias_padrao(workspace: Workspace) -> None:
    """Garante as categorias iniciais dentro do workspace (idempotente)."""
    for nome, cor, essencial in CATEGORIAS_PADRAO:
        Categoria.objects.get_or_create(
            workspace=workspace,
            nome=nome,
            defaults={"cor": cor, "essencial": essencial},
        )


def workspace_do_usuario(user) -> Workspace | None:
    """Devolve o primeiro workspace do usuário, ou ``None``."""
    membro = user.workspaces.select_related("workspace").order_by("criado_em").first()
    return membro.workspace if membro else None


def criar_workspace_para_usuario(user, nome: str | None = None) -> Workspace:
    """Cria um workspace com categorias padrão para o usuário, se ainda não houver.

    Idempotente: devolve o workspace existente quando o usuário já tiver um.
    """
    existente = workspace_do_usuario(user)
    if existente is not None:
        return existente

    workspace = Workspace.objects.create(
        nome=nome or f"Espaço de {user.get_username()}"
    )
    WorkspaceMembership.objects.create(
        workspace=workspace, user=user, papel="owner"
    )
    criar_categorias_padrao(workspace)
    return workspace


def excluir_workspace(workspace: Workspace) -> None:
    """Apaga o workspace, seus dados e os PDFs associados no storage."""
    from .arquivos import remover_arquivo_fatura

    for fatura in workspace.faturas.all():
        if fatura.arquivo:
            remover_arquivo_fatura(fatura.arquivo)
    workspace.delete()


def excluir_conta(user) -> None:
    """Exclui todos os workspaces do usuário e, por fim, a própria conta."""
    for membro in user.workspaces.select_related("workspace"):
        excluir_workspace(membro.workspace)
    user.delete()

