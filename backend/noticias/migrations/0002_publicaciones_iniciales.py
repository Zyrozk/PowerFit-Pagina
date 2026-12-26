from django.db import migrations


def crear_publicaciones(apps, schema_editor):

    Publicacion = apps.get_model(
        "noticias",
        "Publicacion"
    )

    publicaciones = [
        (
            "NOTICIA",
            "Descubre lo nuevo en PowerFit",
            1
        ),
        (
            "HORARIO",
            "Organiza tu semana con nosotros",
            2
        ),
        (
            "HIDRATACION_1",
            "Tips para mantener tu energía",
            3
        ),
        (
            "HIDRATACION_2",
            "Tips para mantener tu energía",
            4
        ),
        (
            "HIDRATACION_3",
            "Tips para mantener tu energía",
            5
        ),
        (
            "HIDRATACION_4",
            "Tips para mantener tu energía",
            6
        ),
        (
            "HIDRATACION_5",
            "Tips para mantener tu energía",
            7
        ),
        (
            "VALORES",
            "Conoce nuestros valores",
            8
        ),
    ]

    for codigo, titulo, orden in publicaciones:

        Publicacion.objects.using(
            schema_editor.connection.alias
        ).get_or_create(
            codigo=codigo,
            defaults={
                "titulo": titulo,
                "descripcion": "",
                "orden": orden,
            }
        )


class Migration(migrations.Migration):

    dependencies = [
        (
            "noticias",
            "0001_initial"
        ),
    ]

    operations = [
        migrations.RunPython(
            crear_publicaciones,
            migrations.RunPython.noop
        ),
    ]