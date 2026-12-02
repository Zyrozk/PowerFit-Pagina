from .models import Reserva


def puede_registrar_asistencia_facial(reserva):

    if reserva.estado != Reserva.Estado.CONFIRMADA:
        return False

    if reserva.asistencia == Reserva.Asistencia.PENDIENTE:
        return True

    if reserva.asistencia != Reserva.Asistencia.NO_ASISTIO:
        return False

    ultimo_cambio = (
        reserva.cambios_excepcionales
        .order_by("-fecha_cambio", "-id")
        .first()
    )

    return (
        ultimo_cambio is not None
        and ultimo_cambio.asistencia_anterior
        == Reserva.Asistencia.ASISTIO
        and ultimo_cambio.asistencia_nueva
        == Reserva.Asistencia.NO_ASISTIO
    )