from django.db import migrations


def criar_rateios(apps, schema_editor):
    Lancamento = apps.get_model("faturas", "Lancamento")
    Rateio = apps.get_model("faturas", "Rateio")
    for lancamento in Lancamento.objects.filter(rateios__isnull=True).iterator():
        Rateio.objects.create(lancamento=lancamento, valor=lancamento.valor)


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0011_padronizar_cores_categorias"),
    ]

    operations = [
        migrations.RunPython(criar_rateios, migrations.RunPython.noop),
    ]
