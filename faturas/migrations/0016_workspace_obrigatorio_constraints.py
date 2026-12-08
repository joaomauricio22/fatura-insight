"""Torna o workspace obrigatório e aplica as unicidades por workspace."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("faturas", "0015_atribuir_workspace_legado"),
    ]

    operations = [
        # --- Pessoa: nome único por workspace ---
        migrations.AlterField(
            model_name="pessoa",
            name="nome",
            field=models.CharField(max_length=100, verbose_name="nome"),
        ),
        migrations.AlterField(
            model_name="pessoa",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="pessoas",
                to="faturas.workspace",
            ),
        ),
        migrations.AddConstraint(
            model_name="pessoa",
            constraint=models.UniqueConstraint(
                fields=("workspace", "nome"),
                name="uniq_pessoa_nome_workspace",
            ),
        ),
        # --- Categoria: nome único por workspace ---
        migrations.AlterField(
            model_name="categoria",
            name="nome",
            field=models.CharField(max_length=100, verbose_name="nome"),
        ),
        migrations.AlterField(
            model_name="categoria",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="categorias",
                to="faturas.workspace",
            ),
        ),
        migrations.AddConstraint(
            model_name="categoria",
            constraint=models.UniqueConstraint(
                fields=("workspace", "nome"),
                name="uniq_categoria_nome_workspace",
            ),
        ),
        # --- Cartao ---
        migrations.AlterField(
            model_name="cartao",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="cartoes",
                to="faturas.workspace",
            ),
        ),
        # --- SenhaBanco: banco único por workspace ---
        migrations.AlterField(
            model_name="senhabanco",
            name="banco",
            field=models.CharField(
                choices=[
                    ("nubank", "Nubank"),
                    ("itau", "Itaú"),
                    ("outro", "Outro"),
                ],
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="senhabanco",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="senhas",
                to="faturas.workspace",
            ),
        ),
        migrations.AddConstraint(
            model_name="senhabanco",
            constraint=models.UniqueConstraint(
                fields=("workspace", "banco"),
                name="uniq_senha_banco_workspace",
            ),
        ),
        # --- Fatura: hash único por workspace ---
        migrations.AlterField(
            model_name="fatura",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="faturas",
                to="faturas.workspace",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="fatura",
            name="uniq_fatura_hash_nao_vazio",
        ),
        migrations.AddConstraint(
            model_name="fatura",
            constraint=models.UniqueConstraint(
                condition=models.Q(("hash_sha256", ""), _negated=True),
                fields=("workspace", "hash_sha256"),
                name="uniq_fatura_hash_workspace",
            ),
        ),
        migrations.AddIndex(
            model_name="fatura",
            index=models.Index(
                fields=["workspace", "competencia"],
                name="ix_fatura_ws_competencia",
            ),
        ),
        # --- Regra ---
        migrations.AlterField(
            model_name="regra",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="regras",
                to="faturas.workspace",
            ),
        ),
        # --- TentativaPdf: hash único por workspace ---
        migrations.AlterField(
            model_name="tentativapdf",
            name="workspace",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tentativas_pdf",
                to="faturas.workspace",
            ),
        ),
        migrations.AddConstraint(
            model_name="tentativapdf",
            constraint=models.UniqueConstraint(
                fields=("workspace", "hash_sha256"),
                name="uniq_tentativa_workspace_hash",
            ),
        ),
    ]
