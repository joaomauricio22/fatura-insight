from django.db import migrations

CATEGORIAS = [
    ("Mercado", "#16a34a", True),
    ("Alimentação", "#f59e0b", True),
    ("Transporte", "#3b82f6", True),
    ("Moradia", "#8b5cf6", True),
    ("Saúde", "#ef4444", True),
    ("Educação", "#0ea5e9", True),
    ("Lazer", "#ec4899", False),
    ("Assinaturas", "#6366f1", False),
    ("Vestuário", "#14b8a6", False),
    ("Casa", "#a855f7", False),
    ("Outros", "#64748b", False),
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
