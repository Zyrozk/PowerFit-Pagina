from django.db import transaction
from rest_framework.exceptions import ValidationError

from .models import CreditoClaseParticular, Reserva


def crear_credito_si_corresponde(pago, reserva):
    if pago.estado != pago.EstadoPago.APROBADO:
        return None
    if reserva is None or reserva.pago_id != pago.id:
        return None
    if reserva.clase.categoria not in (
        "DIRIGIDA",
        "MUSCULACION",
    ):
        return None
    credito, _ = CreditoClaseParticular.objects.get_or_create(
        pago=pago,
        defaults={"categoria": reserva.clase.categoria},
    )
    return credito


@transaction.atomic
def devolver_credito_por_reserva(reserva):
    if reserva.credito_particular_id:
        credito = (
            CreditoClaseParticular.objects.select_for_update().get(
                pk=reserva.credito_particular_id
            )
        )
        if (
            credito.estado == CreditoClaseParticular.Estado.CONSUMIDO
            and reserva.asistencia != Reserva.Asistencia.ASISTIO
        ):
            credito.estado = CreditoClaseParticular.Estado.VIGENTE
            credito.save(update_fields=["estado", "fecha_actualizacion"])
        return credito
    if (
        reserva.pago_id
        and reserva.pago.estado == reserva.pago.EstadoPago.APROBADO
        and (
            reserva.estado == Reserva.Estado.CANCELADA
            or reserva.asistencia == Reserva.Asistencia.NO_ASISTIO
        )
    ):
        return crear_credito_si_corresponde(reserva.pago, reserva)
    return None


@transaction.atomic
def consumir_credito_por_asistencia(reserva):
    credito_id = reserva.credito_particular_id
    if not credito_id and reserva.pago_id:
        credito_id = CreditoClaseParticular.objects.filter(
            pago_id=reserva.pago_id
        ).values_list("pk", flat=True).first()
    if not credito_id:
        return None
    credito = CreditoClaseParticular.objects.select_for_update().get(pk=credito_id)
    if credito.estado in (
        CreditoClaseParticular.Estado.BLOQUEADO,
        CreditoClaseParticular.Estado.REEMBOLSADO,
    ):
        raise ValidationError({
            "credito": "El crédito está bloqueado o reembolsado y no puede consumirse."
        })
    if Reserva.objects.filter(
        credito_particular=credito,
        estado=Reserva.Estado.CONFIRMADA,
        asistencia__in=[
            Reserva.Asistencia.PENDIENTE,
            Reserva.Asistencia.ASISTIO,
        ],
    ).exclude(pk=reserva.pk).exists():
        raise ValidationError({
            "credito": "El crédito ya se reutilizó en otra reserva; no se puede consumir dos veces."
        })
    credito.estado = CreditoClaseParticular.Estado.CONSUMIDO
    credito.save(update_fields=["estado", "fecha_actualizacion"])
    return credito
