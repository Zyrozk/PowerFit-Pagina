import unicodedata

from django.db import migrations


def normalizar_nombre(nombre):

    nombre = unicodedata.normalize(
        "NFD",
        nombre or ""
    )

    nombre = "".join(
        caracter
        for caracter in nombre
        if unicodedata.category(caracter) != "Mn"
    )

    return nombre.strip().casefold()


def configurar_musculacion(apps, schema_editor):

    TipoClase = apps.get_model(
        "clases",
        "TipoClase"
    )

    PlanMembresia = apps.get_model(
        "membresias",
        "PlanMembresia"
    )

    Membresia = apps.get_model(
        "membresias",
        "Membresia"
    )

    ConfiguracionPrecio = apps.get_model(
        "membresias",
        "ConfiguracionPrecio"
    )

    alias = schema_editor.connection.alias

    tipos = [
        tipo
        for tipo in TipoClase.objects.using(alias).all()
        if (
            tipo.codigo == "MUSCULACION"
            or normalizar_nombre(tipo.nombre) == "musculacion"
        )
    ]

    if len(tipos) > 1:
        raise RuntimeError(
            "Existen varios tipos de clase de Musculación. "
            "Debes revisar el catálogo antes de continuar."
        )

    if tipos:

        tipo = tipos[0]

        tipo.categoria = "MUSCULACION"

        campos = ["categoria"]

        if not tipo.codigo:

            tipo.codigo = "MUSCULACION"

            campos.append("codigo")

        tipo.save(
            using=alias,
            update_fields=campos
        )

    else:

        TipoClase.objects.using(alias).create(
            codigo="MUSCULACION",
            nombre="Musculación",
            categoria="MUSCULACION",
            cupos_predeterminados=None,
            activa=False
        )

    nombres_plan = (
        "musculacion",
        "plan musculacion",
        "membresia musculacion",
        "membresia de musculacion"
    )

    planes = [
        plan
        for plan in PlanMembresia.objects.using(alias).all()
        if (
            plan.codigo == "PLAN_MUSCULACION"
            or normalizar_nombre(plan.nombre) in nombres_plan
        )
    ]

    if len(planes) > 1:
        raise RuntimeError(
            "Existen varios planes de Musculación. "
            "Debes revisar el catálogo de membresías."
        )

    if planes:

        plan = planes[0]

        plan.categoria = "MUSCULACION"

        plan.save(
            using=alias,
            update_fields=["categoria"]
        )

    else:

        plan = PlanMembresia.objects.using(alias).create(
            codigo="PLAN_MUSCULACION",
            nombre="Musculación",
            categoria="MUSCULACION",
            precio_clp=50000,
            clases=12
        )

    Membresia.objects.using(alias).filter(
        plan=plan.codigo
    ).update(
        categoria="MUSCULACION"
    )

    ConfiguracionPrecio.objects.using(alias).get_or_create(
        clave="CLASE_PARTICULAR",
        defaults={
            "precio_clp": 3500
        }
    )

    ConfiguracionPrecio.objects.using(alias).get_or_create(
        clave="CLASE_PARTICULAR_MUSCULACION",
        defaults={
            "precio_clp": 7000
        }
    )


class Migration(migrations.Migration):

    dependencies = [
        (
            "clases",
            "0006_alter_clase_cupos_and_more"
        ),
        (
            "membresias",
            "0008_categorias_membresias"
        ),
    ]

    operations = [
        migrations.RunPython(
            configurar_musculacion,
            migrations.RunPython.noop
        ),
    ]