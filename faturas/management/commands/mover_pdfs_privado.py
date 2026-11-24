from django.core.management.base import BaseCommand

from faturas.models import Fatura
from faturas.services.arquivos import garantir_arquivo_privado


class Command(BaseCommand):
    help = "Move PDFs antigos de dados/media para o armazenamento privado."

    def handle(self, *args, **options):
        movidos = 0
        ausentes = 0
        for fatura in Fatura.objects.exclude(arquivo="").iterator():
            caminho = garantir_arquivo_privado(fatura)
            if caminho is None:
                ausentes += 1
            elif caminho.is_file():
                movidos += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"PDFs verificados: {movidos} disponíveis; {ausentes} ausentes."
            )
        )
