"""Sinais que mantêm as invariantes de Workspace."""

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .services.workspace import criar_workspace_para_usuario


@receiver(
    post_save,
    sender=settings.AUTH_USER_MODEL,
    dispatch_uid="faturas.criar_workspace_ao_criar_usuario",
)
def criar_workspace_ao_criar_usuario(sender, instance, created, raw, **kwargs):
    """Garante que todo usuário novo tenha um workspace próprio."""
    if not created or raw:
        return
    criar_workspace_para_usuario(instance)
