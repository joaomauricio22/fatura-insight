import uuid

from django.db import migrations, models
from django.db.models import Count


def gerar_tokens(apps, schema_editor):
    Fatura = apps.get_model("faturas", "Fatura")
    for fatura in Fatura.objects.filter(token_arquivo__isnull=True):
        fatura.token_arquivo = uuid.uuid4()
        fatura.save(update_fields=["token_arquivo"])


def verificar_hashes_duplicados(apps, schema_editor):
    """Impede a migração silenciosa quando existem faturas duplicadas."""
    Fatura = apps.get_model("faturas", "Fatura")
    duplicados = list(
        Fatura.objects.exclude(hash_sha256="")
        .values("hash_sha256")
        .annotate(total=Count("id"))
        .filter(total__gt=1)
    )
    if duplicados:
        raise RuntimeError(
            "Foram encontradas faturas duplicadas. Para evitar perda de dados, "
            "execute 'manage.py resolver_faturas_duplicadas --manter mais-nova "
            "--confirmar' (ou --manter mais-antiga) e rode as migrações novamente."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0004_alter_cartao_banco_alter_senhabanco_banco"),
    ]

    operations = [
        migrations.AddField(
            model_name="fatura",
            name="token_arquivo",
            field=models.UUIDField(null=True, editable=False),
        ),
        migrations.RunPython(gerar_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="fatura",
            name="token_arquivo",
            field=models.UUIDField(default=uuid.uuid4, editable=False),
        ),
        migrations.RunPython(
            verificar_hashes_duplicados, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="fatura",
            constraint=models.UniqueConstraint(
                condition=models.Q(("hash_sha256", ""), _negated=True),
                fields=("hash_sha256",),
                name="uniq_fatura_hash_nao_vazio",
            ),
        ),
        migrations.AddConstraint(
            model_name="fatura",
            constraint=models.UniqueConstraint(
                fields=("token_arquivo",), name="uniq_fatura_token_arquivo"
            ),
        ),
    ]
