from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from faturas.models import Fatura


class Command(BaseCommand):
    help = (
        "Resolve hashes duplicados sem excluir dados: mantém o hash em uma "
        "fatura canônica e marca as demais como duplicadas fora dos totais. "
        "A deduplicação é feita por workspace."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--manter",
            choices=("mais-nova", "mais-antiga"),
            required=True,
            help="Qual fatura mantém o hash usado na deduplicação.",
        )
        parser.add_argument(
            "--confirmar",
            action="store_true",
            help="Confirma a operação. Nenhum lançamento ou pagamento é excluído.",
        )

    def handle(self, *args, **options):
        if not options["confirmar"]:
            raise CommandError(
                "Operação não confirmada. Use --confirmar após revisar as duplicatas."
            )

        duplicados = list(
            Fatura.objects.exclude(hash_sha256="")
            .values("workspace_id", "hash_sha256")
            .annotate(total=Count("id"))
            .filter(total__gt=1)
        )
        if not duplicados:
            self.stdout.write(self.style.SUCCESS("Nenhuma fatura duplicada."))
            return

        ajustadas = 0
        for grupo in duplicados:
            faturas = Fatura.objects.filter(
                workspace_id=grupo["workspace_id"],
                hash_sha256=grupo["hash_sha256"],
            ).order_by("id")
            canonica = (
                faturas.last()
                if options["manter"] == "mais-nova"
                else faturas.first()
            )
            ajustadas += faturas.exclude(pk=canonica.pk).update(
                hash_sha256="",
                status="duplicada",
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"{ajustadas} fatura(s) foram marcadas como duplicadas e tiveram "
                "apenas o hash limpo. Lançamentos, rateios e pagamentos foram "
                "preservados, mas as cópias não entram nos totais."
            )
        )
