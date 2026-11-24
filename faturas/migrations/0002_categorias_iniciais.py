from django.db import migrations

CATEGORIAS = [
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


def criar_categorias(apps, schema_editor):
    Categoria = apps.get_model("faturas", "Categoria")
    for nome, cor, essencial in CATEGORIAS:
        Categoria.objects.get_or_create(
            nome=nome, defaults={"cor": cor, "essencial": essencial}
        )


def remover_categorias(apps, schema_editor):
    Categoria = apps.get_model("faturas", "Categoria")
    Categoria.objects.filter(nome__in=[nome for nome, _, _ in CATEGORIAS]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(criar_categorias, remover_categorias),
    ]
