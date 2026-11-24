from django.db import migrations

CORES_ANTIGAS = {
    "Alimentação": "#f59e0b",
    "Transporte": "#3b82f6",
    "Moradia": "#8b5cf6",
    "Saúde": "#ef4444",
    "Educação": "#0ea5e9",
    "Lazer": "#ec4899",
    "Assinaturas": "#6366f1",
    "Vestuário": "#14b8a6",
    "Casa": "#a855f7",
    "Outros": "#64748b",
}

CORES_PADRAO = {
    "Alimentação": "#d97706",
    "Transporte": "#2563eb",
    "Moradia": "#7c3aed",
    "Saúde": "#dc2626",
    "Educação": "#0891b2",
    "Lazer": "#db2777",
    "Assinaturas": "#4f46e5",
    "Vestuário": "#0d9488",
    "Casa": "#059669",
    "Outros": "#475569",
}


def padronizar(apps, schema_editor):
    Categoria = apps.get_model("faturas", "Categoria")
    for nome, antiga in CORES_ANTIGAS.items():
        Categoria.objects.filter(nome=nome, cor=antiga).update(
            cor=CORES_PADRAO[nome]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0010_alter_fatura_status"),
    ]

    operations = [
        migrations.RunPython(padronizar, migrations.RunPython.noop),
    ]
