from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("pagos", "0008_reembolso_resuelto_por"),
    ]

    operations = [
        migrations.AddField(
            model_name="bebida",
            name="descripcion",
            field=models.TextField(blank=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="bebida",
            name="imagen",
            field=models.ImageField(blank=True, default="", upload_to="bebidas/"),
        ),
    ]
