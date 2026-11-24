from django.db import migrations


def limpar_avisos(apps, schema_editor):
    Fatura = apps.get_model("faturas", "Fatura")
    prefixos = ("Conferido:", "Divergência de", "Seção “")
    for fatura in Fatura.objects.exclude(avisos=[]):
        novos = [
            aviso
            for aviso in fatura.avisos
            if not str(aviso).startswith(prefixos)
        ]
        if len(novos) != len(fatura.avisos):
            fatura.avisos = novos
            fatura.save(update_fields=["avisos"])


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0005_fatura_token_arquivo_and_more"),
    ]

    operations = [
        migrations.RunPython(limpar_avisos, migrations.RunPython.noop),
    ]
