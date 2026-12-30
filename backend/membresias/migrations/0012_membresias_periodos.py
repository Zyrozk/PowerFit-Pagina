from django.db import migrations, models
from django.db.models import F


def conservar_condiciones(apps, schema_editor):
    Membresia = apps.get_model("membresias", "Membresia")
    Membresia.objects.using(schema_editor.connection.alias).update(
        clases_por_mes=F("clases_totales")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("membresias", "0011_alter_creditoclaseparticular_estado"),
    ]

    operations = [
        migrations.AddField(
            model_name="planmembresia",
            name="duracion_meses",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="membresia",
            name="duracion_meses",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="membresia",
            name="clases_por_mes",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="membresia",
            name="periodo_cupos",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="membresia",
            name="saldos_periodos_anteriores",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.RunPython(conservar_condiciones, migrations.RunPython.noop),
    ]
