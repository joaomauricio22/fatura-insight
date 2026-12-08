from django.apps import AppConfig


class FaturasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "faturas"

    def ready(self) -> None:
        from .services.importacao import limpar_temporarios_antigos

        limpar_temporarios_antigos()

        from . import signals  # noqa: F401
