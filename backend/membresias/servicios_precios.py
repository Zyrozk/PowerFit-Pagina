from rest_framework.exceptions import ValidationError

from clases.models import CategoriaClase

from .models import ConfiguracionPrecio


CONFIGURACIONES_PARTICULARES = {
    CategoriaClase.DIRIGIDA: (
        "CLASE_PARTICULAR",
        3500
    ),
    CategoriaClase.MUSCULACION: (
        "CLASE_PARTICULAR_MUSCULACION",
        7000
    ),
}


def validar_categoria(categoria):

    if categoria not in CONFIGURACIONES_PARTICULARES:
        raise ValidationError({
            "categoria": "La categoría seleccionada no es válida."
        })

    return categoria


def obtener_configuracion_particular(
    categoria,
    bloquear=False
):

    categoria = validar_categoria(categoria)

    clave, precio_inicial = (
        CONFIGURACIONES_PARTICULARES[categoria]
    )

    configuracion, _ = (
        ConfiguracionPrecio.objects.get_or_create(
            clave=clave,
            defaults={
                "precio_clp": precio_inicial
            }
        )
    )

    if bloquear:

        configuracion = (
            ConfiguracionPrecio.objects
            .select_for_update()
            .get(pk=configuracion.pk)
        )

    return configuracion


def obtener_precios_particulares():

    configuraciones = dict(
        ConfiguracionPrecio.objects.filter(
            clave__in=[
                configuracion[0]
                for configuracion in
                CONFIGURACIONES_PARTICULARES.values()
            ]
        ).values_list(
            "clave",
            "precio_clp"
        )
    )

    return {
        categoria: configuraciones.get(
            clave,
            precio_inicial
        )
        for categoria, (
            clave,
            precio_inicial
        ) in CONFIGURACIONES_PARTICULARES.items()
    }


def validar_precio_esperado(
    datos,
    precio_actual,
    categoria
):

    precio_esperado = datos.get(
        "precio_esperado"
    )

    if precio_esperado is None or precio_esperado == "":

        if categoria == CategoriaClase.MUSCULACION:
            raise ValidationError({
                "precio_esperado": (
                    "Actualiza la aplicación y confirma "
                    "el valor de Musculación."
                )
            })

        return

    if (
        isinstance(precio_esperado, bool)
        or not isinstance(precio_esperado, (str, int))
        or not str(precio_esperado).isascii()
        or not str(precio_esperado).isdigit()
        or len(str(precio_esperado)) > 10
        or int(precio_esperado) <= 0
    ):
        raise ValidationError({
            "precio_esperado": "El precio informado no es válido."
        })

    if int(precio_esperado) != precio_actual:
        raise ValidationError({
            "precio_esperado": (
                "El precio ha sido actualizado. "
                "Vuelve a consultar el valor antes de continuar."
            )
        })