
import secrets

from django.core import signing
from django.db import transaction

from .models import DesafioEnrolamientoUtilizado

from .servicios_faciales import (
    procesar_imagen_facial,
    generar_vector_facial,
    comparar_vectores_faciales,
)

from .servicios_secuencia_facial import (
    DIRECCIONES_VALIDAS,
    obtener_secuencia_requerida,
    validar_cantidad_fotogramas,
    validar_secuencia_fotogramas,
)


SALT_ENROLAMIENTO = "powerfit.enrolamiento.prueba.vida.v1"
VIGENCIA_DESAFIO = 180


def generar_desafio_enrolamiento(
    socio_id,
    duena_id,
    fecha_consentimiento,
):
    if fecha_consentimiento is None:
        raise ValueError(
            "El socio no ha confirmado el consentimiento facial."
        )

    direccion = secrets.choice(tuple(DIRECCIONES_VALIDAS))

    datos = {
        "socio_id": int(socio_id),
        "duena_id": int(duena_id),
        "direccion": direccion,
        "fecha_consentimiento": fecha_consentimiento.isoformat(),
        "nonce": secrets.token_urlsafe(32),
    }

    token = signing.dumps(
        datos,
        salt=SALT_ENROLAMIENTO,
    )

    lado = (
        "derecha"
        if direccion == "IZQUIERDA_IMAGEN"
        else "izquierda"
    )

    return {
        "token_desafio": token,
        "direccion": direccion,
        "lado": lado,
        "vigencia_segundos": VIGENCIA_DESAFIO,
        "secuencia": obtener_secuencia_requerida(direccion),
        "instrucciones": [
            "Mira directamente a la cámara con los ojos abiertos.",
            "Cierra completamente ambos ojos.",
            "Abre ambos ojos y mira de frente.",
            f"Gira suavemente la cabeza hacia tu {lado}.",
            "Vuelve a mirar directamente a la cámara.",
        ],
    }


def validar_desafio_enrolamiento(
    token,
    socio_id,
    duena_id,
    fecha_consentimiento,
):
    if fecha_consentimiento is None:
        raise ValueError(
            "El socio no ha confirmado el consentimiento facial."
        )

    if not token or not isinstance(token, str):
        raise ValueError(
            "Debes iniciar una prueba de vida antes del enrolamiento."
        )

    try:
        datos = signing.loads(
            token,
            salt=SALT_ENROLAMIENTO,
            max_age=VIGENCIA_DESAFIO,
        )

    except signing.SignatureExpired as error:
        raise ValueError(
            "La prueba de vida ha expirado. Debes realizarla nuevamente."
        ) from error

    except signing.BadSignature as error:
        raise ValueError(
            "El desafío de prueba de vida no es válido."
        ) from error

    if datos.get("socio_id") != int(socio_id):
        raise ValueError(
            "El desafío no corresponde al socio seleccionado."
        )

    if datos.get("duena_id") != int(duena_id):
        raise ValueError(
            "El desafío no corresponde a la cuenta autorizada."
        )

    if (
        datos.get("fecha_consentimiento")
        != fecha_consentimiento.isoformat()
    ):
        raise ValueError(
            "El consentimiento facial ha cambiado."
        )

    direccion = datos.get("direccion")

    if direccion not in DIRECCIONES_VALIDAS:
        raise ValueError(
            "La dirección del desafío no es válida."
        )

    nonce = datos.get("nonce")

    if (
        not isinstance(nonce, str)
        or not nonce
        or len(nonce) > 64
    ):
        raise ValueError(
            "El identificador del desafío no es válido."
        )

    if DesafioEnrolamientoUtilizado.objects.filter(
        nonce=nonce
    ).exists():
        raise ValueError(
            "Esta prueba de vida ya fue utilizada. "
            "Debes realizar una nueva."
        )

    return datos


def consumir_desafio_enrolamiento(
    token,
    socio_id,
    duena_id,
    fecha_consentimiento,
):
    datos = validar_desafio_enrolamiento(
        token,
        socio_id,
        duena_id,
        fecha_consentimiento,
    )

    with transaction.atomic():
        _, creado = (
            DesafioEnrolamientoUtilizado.objects.get_or_create(
                nonce=datos["nonce"]
            )
        )

        if not creado:
            raise ValueError(
                "Esta prueba de vida ya fue utilizada. "
                "Debes realizar una nueva."
            )

    return datos


def validar_prueba_vida_enrolamiento(
    token,
    socio_id,
    duena_id,
    fecha_consentimiento,
    fotogramas,
    imagen_final,
):
    datos = validar_desafio_enrolamiento(
        token,
        socio_id,
        duena_id,
        fecha_consentimiento,
    )

    validar_cantidad_fotogramas(fotogramas)

    imagenes = []

    for fotograma in fotogramas:
        fotograma.seek(0)

        imagenes.append(
            procesar_imagen_facial(fotograma)
        )

    resultado = validar_secuencia_fotogramas(
        imagenes,
        datos["direccion"],
    )

    if not resultado.get("superada"):
        raise ValueError(
            resultado.get(
                "mensaje",
                "No se superó la prueba de vida.",
            )
        )

    imagen_final.seek(0)

    vector_final = generar_vector_facial(
        imagen_final
    )

    for fotograma in fotogramas:
        fotograma.seek(0)

        vector_fotograma = generar_vector_facial(
            fotograma
        )

        comparacion = comparar_vectores_faciales(
            vector_final,
            vector_fotograma,
        )

        if not comparacion["coincidencia"]:
            raise ValueError(
                "El rostro de la prueba de vida no coincide "
                "con el rostro de la fotografía final. "
                "Debes realizar nuevamente el proceso."
            )

    return {
        "superada": True,
        "vector_facial": vector_final,
        "nonce": datos["nonce"],
        "pasos_completados": resultado["pasos_completados"],
        "pasos_requeridos": resultado["pasos_requeridos"],
    }
