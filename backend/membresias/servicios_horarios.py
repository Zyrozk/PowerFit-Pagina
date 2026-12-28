from datetime import datetime, timedelta

from django.utils import timezone


VENTANA_RESERVA_ASISTENCIA_MINUTOS = 20
VENTANA_CANCELACION_MINUTOS = 10


def inicio_clase(clase):
    return timezone.make_aware(
        datetime.combine(clase.fecha, clase.hora_inicio),
        timezone.get_current_timezone(),
    )


def fin_clase(clase):
    return timezone.make_aware(
        datetime.combine(clase.fecha, clase.hora_fin),
        timezone.get_current_timezone(),
    )


def puede_reservar_hasta(clase, ahora=None):
    ahora = ahora or timezone.now()
    return ahora < fin_clase(clase) and ahora <= inicio_clase(clase) + timedelta(
        minutes=VENTANA_RESERVA_ASISTENCIA_MINUTOS
    )


def puede_cancelar_hasta(clase, ahora=None):
    ahora = ahora or timezone.now()
    return ahora <= inicio_clase(clase) + timedelta(
        minutes=VENTANA_CANCELACION_MINUTOS
    )


def puede_registrar_asistencia(clase, ahora=None):
    ahora = ahora or timezone.now()
    inicio = inicio_clase(clase)
    return inicio - timedelta(hours=1) <= ahora <= inicio + timedelta(
        minutes=VENTANA_RESERVA_ASISTENCIA_MINUTOS
    )
