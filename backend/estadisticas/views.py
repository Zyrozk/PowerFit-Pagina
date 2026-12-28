from calendar import monthrange
from datetime import date, timedelta

from django.db.models import (
    Count,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from clases.models import CategoriaClase, Clase, TipoClase
from membresias.models import CreditoClaseParticular, Membresia, Reserva
from pagos.models import AsistenteExterno, Pago, PagoDetalle, Reembolso


def restar_meses(fecha, cantidad):
    total = fecha.year * 12 + fecha.month - 1 - cantidad
    anio, mes_cero = divmod(total, 12)
    mes = mes_cero + 1
    dia = min(fecha.day, monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def obtener_inicio_periodo(periodo, hoy):
    if periodo == "semana":
        return hoy - timedelta(days=hoy.weekday())

    if periodo == "mes":
        return hoy.replace(day=1)

    if periodo == "3_meses":
        return restar_meses(hoy, 3)

    if periodo == "6_meses":
        return restar_meses(hoy, 6)

    if periodo == "anio":
        return restar_meses(hoy, 12)

    return None


def construir_grafico(inicio, hoy, periodo, asistencias):
    fechas = [item["clase__fecha"] for item in asistencias]

    if periodo == "semana":
        return [
            {
                "etiqueta": (inicio + timedelta(days=desplazamiento)).strftime("%d/%m"),
                "valor": fechas.count(inicio + timedelta(days=desplazamiento)),
            }
            for desplazamiento in range((hoy - inicio).days + 1)
        ]

    if periodo == "mes":
        puntos = []
        comienzo = inicio
        numero = 1

        while comienzo <= hoy:
            fin = min(comienzo + timedelta(days=6), hoy)
            puntos.append({
                "etiqueta": f"Sem {numero}",
                "valor": sum(comienzo <= fecha <= fin for fecha in fechas),
            })
            comienzo = fin + timedelta(days=1)
            numero += 1

        return puntos

    puntos = []
    cursor = inicio.replace(day=1)

    while cursor <= hoy:
        fin_mes = cursor.replace(day=monthrange(cursor.year, cursor.month)[1])
        desde = max(cursor, inicio)
        hasta = min(fin_mes, hoy)
        puntos.append({
            "etiqueta": cursor.strftime("%m/%Y"),
            "valor": sum(desde <= fecha <= hasta for fecha in fechas),
        })
        cursor = (
            date(cursor.year + 1, 1, 1)
            if cursor.month == 12
            else date(cursor.year, cursor.month + 1, 1)
        )

    return puntos


class EstadisticasDuenaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if getattr(request.user, "rol", None) != "DUENA":
            return Response(
                {"detail": "No tienes permiso para consultar estas estadísticas."},
                status=403,
            )

        periodo = request.query_params.get("periodo", "mes")
        hoy = timezone.localdate()
        inicio = obtener_inicio_periodo(periodo, hoy)
        if inicio is None:
            return Response(
                {"detail": "El período seleccionado no es válido."},
                status=400,
            )

        ahora = timezone.localtime()
        hora_actual = ahora.time().replace(tzinfo=None)
        reservas_asistidas = Reserva.objects.filter(
            estado=Reserva.Estado.CONFIRMADA,
            asistencia=Reserva.Asistencia.ASISTIO,
            clase__fecha__range=(inicio, hoy),
        )
        externos_periodo = AsistenteExterno.objects.filter(
            clase__fecha__range=(inicio, hoy),
        )
        externos_registrados = externos_periodo.filter(
            estado_registro=AsistenteExterno.EstadoRegistro.ACTIVO,
        )
        externos_asistidos = externos_periodo.filter(
            asistencia=AsistenteExterno.Asistencia.ASISTIO,
        )
        externos_ausentes = externos_periodo.filter(
            asistencia=AsistenteExterno.Asistencia.NO_ASISTIO,
        )
        pagos_externos_periodo = Pago.objects.filter(
            tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
        ).filter(
            Q(asistentes_externos__clase__fecha__range=(inicio, hoy))
            | Q(
                detalles__tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                detalles__asistente_externo__clase__fecha__range=(inicio, hoy),
            )
        ).distinct()
        externos_pagos_pendientes = pagos_externos_periodo.filter(
            estado=Pago.EstadoPago.PENDIENTE,
        )
        externos_pagos_aprobados = pagos_externos_periodo.filter(
            estado=Pago.EstadoPago.APROBADO,
        )
        externos_pagos_rechazados = pagos_externos_periodo.filter(
            estado=Pago.EstadoPago.RECHAZADO,
        )
        externos_con_pago_aprobado = PagoDetalle.objects.filter(
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            asistente_externo__in=externos_asistidos,
            pago__tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
            pago__estado=Pago.EstadoPago.APROBADO,
        ).values("asistente_externo_id")
        externos_pendientes_regularizacion = externos_asistidos.filter(
            pago__estado=Pago.EstadoPago.RECHAZADO,
        ).exclude(
            pk__in=externos_con_pago_aprobado,
        )
        asistencias_por_fecha = (
            list(reservas_asistidas.values("clase__fecha"))
            + list(externos_asistidos.values("clase__fecha"))
        )

        membresias_activas = Membresia.objects.filter(
            estado=Membresia.Estado.ACTIVA,
            fecha_vencimiento__gt=hoy,
        )
        membresias_nuevas = Membresia.objects.filter(
            fecha_aprobacion__date__range=(inicio, hoy),
            estado=Membresia.Estado.ACTIVA,
        )
        membresias_por_categoria = {
            categoria: {
                "socios_unicos_activos": membresias_activas.filter(
                    categoria=categoria
                ).values("socio_id").distinct().count(),
                "nuevas": membresias_nuevas.filter(
                    categoria=categoria
                ).count(),
            }
            for categoria in CategoriaClase.values
        }

        clases_periodo = Clase.objects.filter(
            fecha__range=(inicio, hoy),
            activa=True,
        )
        clases_realizadas = clases_periodo.filter(
            Q(fecha__lt=hoy) | Q(fecha=hoy, hora_fin__lte=hora_actual)
        )
        codigos_musculacion = list(
            TipoClase.objects.filter(
                categoria=CategoriaClase.MUSCULACION
            ).values_list("codigo", flat=True)
        )
        codigos_musculacion.append("MUSCULACION")
        dirigidas = Q(tipo__in=codigos_musculacion)
        clases_por_categoria = {
            CategoriaClase.DIRIGIDA: {
                "programadas": clases_periodo.exclude(dirigidas).count(),
                "realizadas": clases_realizadas.exclude(dirigidas).count(),
            },
            CategoriaClase.MUSCULACION: {
                "programadas": clases_periodo.filter(dirigidas).count(),
                "realizadas": clases_realizadas.filter(dirigidas).count(),
            },
        }

        reservas_inscritas = Reserva.objects.filter(
            clase__fecha__range=(inicio, hoy),
            estado__in=[
                Reserva.Estado.CONFIRMADA,
                Reserva.Estado.PENDIENTE,
            ],
        )
        pagos_aprobados = Pago.objects.filter(
            estado=Pago.EstadoPago.APROBADO,
            fecha_pago__date__range=(inicio, hoy),
        )
        reembolsos_confirmados = Reembolso.objects.filter(
            estado=Reembolso.Estado.CONFIRMADO,
            fecha_resolucion__date__range=(inicio, hoy),
        )
        ingresos_brutos = pagos_aprobados.aggregate(
            total=Sum("monto")
        )["total"] or 0
        total_reembolsos = reembolsos_confirmados.aggregate(
            total=Sum("monto")
        )["total"] or 0

        ventas_bebidas = PagoDetalle.objects.filter(
            pago__in=pagos_aprobados,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
        )
        bebidas_unidades = ventas_bebidas.aggregate(
            total=Sum("cantidad")
        )["total"] or 0
        bebidas_ingresos = ventas_bebidas.aggregate(
            total=Sum("subtotal")
        )["total"] or 0
        unidades_reembolsadas = Reembolso.objects.filter(
            detalle_id=OuterRef("pk"),
            estado=Reembolso.Estado.CONFIRMADO,
        ).values("detalle_id").annotate(
            total=Sum("cantidad")
        ).values("total")[:1]
        productos_pendientes = PagoDetalle.objects.filter(
            pago__estado=Pago.EstadoPago.APROBADO,
            pago__fecha_pago__date__range=(inicio, hoy),
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            estado_entrega="PENDIENTE_ENTREGA",
        ).annotate(
            cantidad_reembolsada=Coalesce(
                Subquery(
                    unidades_reembolsadas,
                    output_field=IntegerField(),
                ),
                Value(0),
            )
        ).aggregate(
            total=Sum(
                F("cantidad")
                - F("cantidad_entregada")
                - F("cantidad_reembolsada")
            )
        )["total"] or 0

        creditos = CreditoClaseParticular.objects.all()
        creditos_por_estado = {
            estado: creditos.filter(estado=estado).count()
            for estado in CreditoClaseParticular.Estado.values
        }
        creditos_por_estado["disponibles"] = creditos.filter(
            estado=CreditoClaseParticular.Estado.VIGENTE
        ).exclude(
            reservas__estado=Reserva.Estado.CONFIRMADA,
            reservas__asistencia__in=[
                Reserva.Asistencia.PENDIENTE,
                Reserva.Asistencia.ASISTIO,
            ],
        ).distinct().count()
        no_asistencias_socio = Reserva.objects.filter(
            estado=Reserva.Estado.CONFIRMADA,
            asistencia=Reserva.Asistencia.NO_ASISTIO,
            clase__fecha__range=(inicio, hoy),
        ).count()
        cancelaciones = Reserva.objects.filter(
            estado=Reserva.Estado.CANCELADA,
            fecha_cancelacion_socio__date__range=(inicio, hoy),
        ).count() + AsistenteExterno.objects.filter(
            estado_registro=AsistenteExterno.EstadoRegistro.CANCELADO,
            clase__fecha__range=(inicio, hoy),
        ).count()

        ranking = {}
        for queryset in (reservas_asistidas, externos_asistidos):
            for item in (
                queryset.values("clase__tipo").annotate(
                    asistencias=Count("id")
                )
            ):
                tipo = item["clase__tipo"]
                ranking[tipo] = ranking.get(tipo, 0) + item["asistencias"]

        nombres_clases = dict(Clase.Tipo.choices)
        nombres_clases.update(
            dict(TipoClase.objects.values_list("codigo", "nombre"))
        )
        clases_mayor_asistencia = [
            {
                "nombre": nombres_clases.get(tipo, tipo),
                "asistencias": cantidad,
            }
            for tipo, cantidad in sorted(
                ranking.items(),
                key=lambda item: (-item[1], item[0]),
            )
        ]

        return Response({
            "periodo": periodo,
            "fecha_inicio": inicio.isoformat(),
            "fecha_fin": hoy.isoformat(),
            "socios_inscritos": reservas_inscritas.values(
                "socio_id"
            ).distinct().count(),
            "asistentes_externos": externos_registrados.count(),
            "asistentes_externos_pagos_pendientes": externos_pagos_pendientes.count(),
            "asistentes_externos_pagos_aprobados": externos_pagos_aprobados.count(),
            "asistentes_externos_pagos_rechazados": externos_pagos_rechazados.count(),
            "asistentes_externos_pendientes_regularizacion": (
                externos_pendientes_regularizacion.count()
            ),
            "asistentes_externos_asistieron": externos_asistidos.count(),
            "asistencias": reservas_asistidas.count() + externos_asistidos.count(),
            "inasistencias": no_asistencias_socio + externos_ausentes.count(),
            "cancelaciones": cancelaciones,
            "socios_activos": membresias_activas.values(
                "socio_id"
            ).distinct().count(),
            "clases_realizadas": clases_realizadas.count(),
            "clases_por_categoria": clases_por_categoria,
            "membresias_nuevas": membresias_nuevas.count(),
            "membresias_por_categoria": membresias_por_categoria,
            "ventas_bebidas": {
                "unidades": bebidas_unidades,
                "ingresos_brutos_clp": bebidas_ingresos,
            },
            "productos_pendientes_entrega_unidades": productos_pendientes,
            "creditos_clase_particular": creditos_por_estado,
            "ingresos_brutos_clp": ingresos_brutos,
            "reembolsos_confirmados_clp": total_reembolsos,
            "ingresos_netos_clp": ingresos_brutos - total_reembolsos,
            "grafico_asistencias": construir_grafico(
                inicio,
                hoy,
                periodo,
                asistencias_por_fecha,
            ),
            "clases_mayor_asistencia": clases_mayor_asistencia,
        })
