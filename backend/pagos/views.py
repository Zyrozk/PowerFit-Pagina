from datetime import date, datetime, time, timedelta
from io import BytesIO

from django.db import transaction
from django.db.models import Exists, F, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse, FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, parsers, permissions
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from clases.models import Clase
from membresias.models import CreditoClaseParticular, Reserva

from .models import AsistenteExterno, Bebida, Pago, PagoDetalle, Reembolso
from .exportacion_excel import construir_historial_excel
from .serializers import PagoDuenaSerializer, PagoSerializer
from .serializers_productos import (
    AsistenteExternoSerializer,
    BebidaPendienteEntregaSerializer,
    BebidaSerializer,
    PagoDetalleDuenaSerializer,
    PagoDetalleSerializer,
    ReembolsoSerializer,
)
from .services import (
    METODOS_PAGO_NUEVOS,
    agregar_bebidas_al_pago,
    cambiar_estado_pago_producto,
    normalizar_metodo_pago_nuevo,
    parsear_bebidas,
    validar_importes_compra,
    validar_comprobante_transferencia,
    validar_comprobante_reembolso,
)


class EsDuena(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.rol == "DUENA"
        )


def parsear_entero_positivo(valor, campo, requerido=False):
    if valor in (None, "") and not requerido:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, str)):
        raise ValidationError({campo: "Debe ser un entero positivo."})
    texto = str(valor).strip()
    if not texto.isdecimal():
        raise ValidationError({campo: "Debe ser un entero positivo."})
    resultado = int(texto)
    if resultado < 1:
        raise ValidationError({campo: "Debe ser un entero positivo."})
    return resultado



class HistorialPagosView(generics.ListAPIView):
    serializer_class = PagoSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        usuario = self.request.user

        pagos = Pago.objects.select_related("socio").prefetch_related(
            "detalles__bebida",
            "detalles__asistente_externo__clase",
            "asistentes_externos__clase",
            "reembolsos__detalle__bebida",
            "reembolsos__detalle__asistente_externo__clase",
            "reembolsos__credito",
        )

        if usuario.rol == "SOCIO":
            pagos = pagos.filter(socio=usuario)
        elif usuario.rol != "DUENA":
            pagos = pagos.none()

        pagos = pagos.order_by("-fecha_pago")

        fecha_inicio = self.request.query_params.get("fecha_inicio")
        fecha_fin = self.request.query_params.get("fecha_fin")

        def convertir_fecha(valor):
            try:
                return date.fromisoformat(valor)
            except ValueError:
                raise ValidationError({
                    "fecha": "La fecha debe tener el formato AAAA-MM-DD."
                })

        if fecha_inicio:
            inicio = convertir_fecha(fecha_inicio)
        else:
            inicio = None

        if fecha_fin:
            fin = convertir_fecha(fecha_fin)
        else:
            fin = None

        if inicio and fin and inicio > fin:
            raise ValidationError({
                "fecha": "La fecha de inicio no puede ser posterior a la fecha de término."
            })

        if inicio:
            inicio_datetime = timezone.make_aware(
                datetime.combine(inicio, time.min),
                timezone.get_current_timezone()
            )
            pagos = pagos.filter(fecha_pago__gte=inicio_datetime)

        if fin:
            fin_exclusivo = timezone.make_aware(
                datetime.combine(fin + timedelta(days=1), time.min),
                timezone.get_current_timezone()
            )
            pagos = pagos.filter(fecha_pago__lt=fin_exclusivo)

        return pagos


class ExportarPagosExcelView(HistorialPagosView):
    permission_classes = [IsAuthenticated, EsDuena]

    def get(self, request, *args, **kwargs):
        pagos = self.get_queryset().select_related("membresia").prefetch_related(
            "detalles__clase",
            "reembolsos__detalle__clase",
            "reembolsos__duena",
            "reembolsos__resuelto_por",
        )

        def fecha_local(valor):
            return timezone.localtime(valor).replace(tzinfo=None) if valor else None

        libro = construir_historial_excel(pagos, fecha_local)
        archivo = BytesIO()
        libro.save(archivo)
        archivo.seek(0)

        respuesta = HttpResponse(
            archivo.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )
        )

        respuesta["Content-Disposition"] = (
            'attachment; filename="historial_pagos_powerfit.xlsx"'
        )

        return respuesta 

class SoloDuena(permissions.BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.rol == "DUENA"
        )


class PagosDuenaView(generics.ListAPIView):
    permission_classes = [SoloDuena]
    serializer_class = PagoDuenaSerializer

    def get_queryset(self):
        return (
            Pago.objects
            .select_related("socio")
            .prefetch_related(
                "detalles__bebida",
                "detalles__asistente_externo__clase",
                "asistentes_externos__clase",
                "reembolsos",
            )
            .order_by("-fecha_pago")
        )


class DocumentoPagoDuenaView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]

    def get(self, request, pago_id):
        pago = get_object_or_404(Pago, id=pago_id)

        if pago.metodo_pago == Pago.MetodoPago.TRANSFERENCIA:
            documento = pago.comprobante
        else:
            documento = pago.boleta

        if not documento:
            return HttpResponse(
                "Este pago no tiene un documento adjunto.",
                status=404
            )

        try:
            archivo = documento.open("rb")
        except (FileNotFoundError, OSError):
            return HttpResponse(
                "No se encontró el archivo solicitado.",
                status=404
            )

        nombre_archivo = documento.name.rsplit("/", 1)[-1]

        return FileResponse(
            archivo,
            as_attachment=False,
            filename=nombre_archivo
        )


class BoletaPagoDuenaView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]

    def get(self, request, pago_id):
        pago = get_object_or_404(Pago, id=pago_id)
        if not pago.boleta:
            return HttpResponse(
                "Este pago no tiene una boleta adjunta.",
                status=404,
            )

        try:
            archivo = pago.boleta.open("rb")
        except (FileNotFoundError, OSError):
            return HttpResponse(
                "No se encontró el archivo solicitado.",
                status=404,
            )

        nombre_archivo = pago.boleta.name.rsplit("/", 1)[-1]
        return FileResponse(
            archivo,
            as_attachment=False,
            filename=nombre_archivo,
        )


class BebidasView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = BebidaSerializer

    def get_queryset(self):
        if self.request.user.rol in ("SOCIO", "COACH", "DUENA"):
            if self.request.user.rol == "DUENA":
                return Bebida.objects.all().order_by("nombre")
            return Bebida.objects.filter(activa=True).order_by("nombre")
        return Bebida.objects.none()


class DetallesPagoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pago_id):
        pago = get_object_or_404(Pago.objects.select_related("socio"), pk=pago_id)
        if request.user.rol == "SOCIO" and pago.socio_id != request.user.pk:
            raise PermissionDenied("No puedes consultar detalles de otro pago.")
        if request.user.rol not in ("SOCIO", "DUENA"):
            raise PermissionDenied("No tienes permiso para consultar los detalles del pago.")
        detalles = pago.detalles.select_related(
            "bebida",
            "clase",
            "pago__credito_clase_particular",
            "asistente_externo__clase",
        ).prefetch_related(
            "reembolsos",
            "pago__reembolsos",
            "pago__detalles",
            "pago__credito_clase_particular__reembolsos",
            "pago__credito_clase_particular__reservas",
        ).order_by("id")
        serializer_class = (
            PagoDetalleDuenaSerializer
            if request.user.rol == "DUENA"
            else PagoDetalleSerializer
        )
        return Response(
            serializer_class(detalles, many=True).data
        )


class BebidaImagenView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        qs = Bebida.objects.all()
        if request.user.rol in ("SOCIO", "COACH"):
            qs = qs.filter(activa=True)
        elif request.user.rol != "DUENA":
            raise PermissionDenied("No tienes permiso para consultar bebidas.")
        bebida = get_object_or_404(qs, pk=pk)
        if not bebida.imagen:
            raise NotFound("La bebida no tiene imagen.")
        try:
            archivo = bebida.imagen.open("rb")
        except (FileNotFoundError, OSError):
            raise NotFound("No se encontró la imagen.")
        respuesta = FileResponse(archivo, content_type="image/jpeg")
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta


class BebidaDuenaView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request):
        serializer = BebidaSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        bebida = serializer.save()
        return Response(BebidaSerializer(bebida, context={"request": request}).data, status=201)

    def patch(self, request, pk):
        with transaction.atomic():
            bebida = get_object_or_404(
                Bebida.objects.select_for_update(),
                pk=pk,
            )
            imagen_anterior = bebida.imagen.name
            almacenamiento = bebida.imagen.storage
            serializer = BebidaSerializer(
                bebida,
                data=request.data,
                partial=True,
                context={"request": request},
            )
            serializer.is_valid(raise_exception=True)
            bebida = serializer.save()
            if imagen_anterior and imagen_anterior != bebida.imagen.name:
                transaction.on_commit(
                    lambda: almacenamiento.delete(imagen_anterior), robust=True,
                )
        return Response(serializer.data)


class ComprarBebidasView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request):
        if request.user.rol != "SOCIO":
            raise PermissionDenied("Solo socios pueden comprar bebidas.")

        items = parsear_bebidas(
            request.data.get("bebidas", request.data.get("bebidas_json"))
        )
        metodo = normalizar_metodo_pago_nuevo(
            request.data.get("metodo_pago")
        )
        if not items:
            raise ValidationError({"bebidas": "Debes seleccionar al menos una bebida."})
        if metodo not in METODOS_PAGO_NUEVOS:
            raise ValidationError({"metodo_pago": "Método de pago inválido."})

        comprobante = request.FILES.get("comprobante")
        if metodo == Pago.MetodoPago.TRANSFERENCIA:
            validar_comprobante_transferencia(comprobante)
        elif comprobante is not None:
            raise ValidationError({
                "comprobante": "Solo se adjunta un comprobante para transferencia."
            })

        with transaction.atomic():
            validar_importes_compra(
                items,
                request.data.get("total_esperado"),
            )
            pago = Pago.objects.create(
                socio=request.user,
                tipo_pago=Pago.TipoPago.BEBIDAS,
                metodo_pago=metodo,
                monto=0,
                estado=Pago.EstadoPago.PENDIENTE,
                comprobante=comprobante,
            )
            pago.monto = agregar_bebidas_al_pago(pago, items)
            pago.save(update_fields=["monto"])

        return Response({
            "id": pago.id,
            "monto": pago.monto,
            "estado": pago.estado,
            "detalles": PagoDetalleSerializer(pago.detalles.all(), many=True).data,
        }, status=201)


class CancelarCompraBebidasView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pago_id):
        if request.user.rol != "SOCIO":
            raise PermissionDenied("Solo el socio titular puede cancelar esta compra.")
        with transaction.atomic():
            pago = get_object_or_404(Pago.objects.select_for_update(),
                pk=pago_id,
                socio=request.user,
                tipo_pago=Pago.TipoPago.BEBIDAS,
            )
            if pago.estado != Pago.EstadoPago.PENDIENTE:
                raise ValidationError("Solo se cancelan compras de bebidas pendientes.")
            detalles = list(
                PagoDetalle.objects.select_for_update()
                .filter(pago=pago, tipo=PagoDetalle.TipoConcepto.BEBIDA)
                .select_related("bebida")
            )
            for detalle in detalles:
                if detalle.estado_entrega == "PENDIENTE_PAGO":
                    detalle.bebida.stock += detalle.cantidad
                    detalle.bebida.save(update_fields=["stock", "fecha_actualizacion"])
                    detalle.estado_entrega = "ANULADA"
                    detalle.save(update_fields=["estado_entrega"])
            pago.estado = Pago.EstadoPago.CANCELADO
            pago.motivo_rechazo = "Compra cancelada por el socio."
            pago.save(update_fields=["estado", "motivo_rechazo"])
        return Response(PagoSerializer(pago).data)


class ResolverPagoProductoView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request, pago_id):
        decision = request.data.get("decision")
        if decision not in ("APROBAR", "RECHAZAR"):
            raise ValidationError({"decision": "Usa APROBAR o RECHAZAR."})
        with transaction.atomic():
            pago = get_object_or_404(
                Pago.objects.select_for_update(),
                pk=pago_id,
            )
            if pago.tipo_pago not in (
                Pago.TipoPago.BEBIDAS,
                Pago.TipoPago.MIXTO,
                Pago.TipoPago.ASISTENTE_EXTERNO,
            ):
                raise ValidationError(
                    "Este pago debe resolverse desde su flujo de reserva o membresía."
                )
            if (
                pago.tipo_pago == Pago.TipoPago.MIXTO
                and PagoDetalle.objects.filter(
                    pago=pago,
                    reserva__isnull=False,
                ).exists()
            ):
                raise ValidationError(
                    "Este pago debe resolverse desde el flujo de su reserva."
                )
            if pago.estado != Pago.EstadoPago.PENDIENTE:
                raise ValidationError("El pago ya fue resuelto.")
            from membresias.views import validar_resolucion_pago
            boleta, motivo = validar_resolucion_pago(
                pago,
                decision,
                request.data,
                request.FILES,
            )
            if boleta is not None:
                pago.boleta = boleta
            cambiar_estado_pago_producto(pago, decision, motivo)
        return Response(PagoDuenaSerializer(pago).data)


class DetalleEntregaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, detalle_id):
        if request.user.rol not in ("DUENA", "COACH"):
            raise PermissionDenied("Solo la dueña o un coach pueden registrar entregas.")
        with transaction.atomic():
            detalle = (
                PagoDetalle.objects.select_for_update(of=("self",))
                .select_related("pago", "clase", "reserva__clase", "asistente_externo__clase")
                .filter(pk=detalle_id)
                .first()
            )
            if detalle is None:
                raise NotFound("El detalle de pago no existe.")
            if request.user.rol == "COACH":
                clase = detalle.clase
                if detalle.reserva_id:
                    clase = detalle.reserva.clase
                if detalle.asistente_externo_id:
                    clase = detalle.asistente_externo.clase
                if clase is None or clase.coach_id != request.user.pk:
                    raise PermissionDenied(
                        "Solo puedes entregar productos de tus clases asignadas."
                    )
            if detalle.pago.estado != Pago.EstadoPago.APROBADO:
                raise ValidationError("Solo se entrega un producto pagado.")
            if detalle.tipo != PagoDetalle.TipoConcepto.BEBIDA:
                raise ValidationError("Este detalle no corresponde a una bebida.")
            if detalle.estado_entrega == "REEMBOLSO_PENDIENTE":
                raise ValidationError("La entrega está bloqueada por un reembolso pendiente.")
            if detalle.estado_entrega in ("ENTREGADA", "REEMBOLSADA", "ANULADA"):
                raise ValidationError("Esta unidad ya fue entregada.")
            if Reembolso.objects.filter(
                detalle=detalle,
                estado=Reembolso.Estado.PENDIENTE,
            ).exists():
                raise ValidationError("La entrega está bloqueada por un reembolso pendiente.")
            cantidad_reembolsada = sum(
                Reembolso.objects.filter(
                    detalle=detalle,
                    estado=Reembolso.Estado.CONFIRMADO,
                ).values_list("cantidad", flat=True)
            )
            cantidad_pendiente = detalle.cantidad - cantidad_reembolsada
            if cantidad_pendiente <= 0:
                raise ValidationError("No quedan unidades disponibles para entregar.")
            detalle.cantidad_entregada = cantidad_pendiente
            detalle.estado_entrega = "ENTREGADA"
            detalle.save(update_fields=["estado_entrega", "cantidad_entregada"])
        return Response(PagoDetalleSerializer(detalle).data)


class BebidasPendientesEntregaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.rol not in ("DUENA", "COACH"):
            raise PermissionDenied(
                "Solo la duena o un coach pueden consultar entregas pendientes."
            )

        unidades_reembolsadas = Reembolso.objects.filter(
            detalle_id=OuterRef("pk"),
            estado=Reembolso.Estado.CONFIRMADO,
        ).values("detalle_id").annotate(
            total=Sum("cantidad")
        ).values("total")[:1]
        tiene_reembolso_pendiente = Reembolso.objects.filter(
            detalle_id=OuterRef("pk"),
            estado=Reembolso.Estado.PENDIENTE,
        )
        queryset = PagoDetalle.objects.select_related(
            "pago__socio",
            "bebida",
            "clase",
            "reserva__clase",
            "reserva__socio",
            "asistente_externo__clase",
        ).filter(
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            pago__estado=Pago.EstadoPago.APROBADO,
            estado_entrega="PENDIENTE_ENTREGA",
        ).annotate(
            cantidad_reembolsada=Coalesce(
                Subquery(unidades_reembolsadas, output_field=IntegerField()),
                Value(0),
            ),
        ).annotate(
            cantidad_pendiente=(
                F("cantidad")
                - F("cantidad_entregada")
                - F("cantidad_reembolsada")
            ),
        ).filter(
            cantidad_pendiente__gt=0,
        ).filter(
            ~Exists(tiene_reembolso_pendiente),
        )

        if request.user.rol == "COACH":
            queryset = queryset.filter(
                Q(
                    asistente_externo__isnull=False,
                    asistente_externo__clase__coach_id=request.user.pk,
                )
                | Q(
                    asistente_externo__isnull=True,
                    reserva__isnull=False,
                    reserva__clase__coach_id=request.user.pk,
                )
                | Q(
                    asistente_externo__isnull=True,
                    reserva__isnull=True,
                    clase__coach_id=request.user.pk,
                )
            )

        queryset = queryset.order_by("pago__fecha_pago", "pk")
        return Response(
            BebidaPendienteEntregaSerializer(queryset, many=True).data
        )


class RegistrarAsistenteExternoView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request):
        if request.user.rol not in ("DUENA", "COACH"):
            raise PermissionDenied("Solo la dueña o un coach pueden registrar asistentes externos.")

        nombre = (request.data.get("nombre") or "").strip()
        apellido = (request.data.get("apellido") or "").strip()
        telefono = (request.data.get("telefono") or "").strip()
        clase_id = request.data.get("clase_id")
        metodo = normalizar_metodo_pago_nuevo(
            request.data.get("metodo_pago")
        )
        bebidas = parsear_bebidas(
            request.data.get("bebidas", request.data.get("bebidas_json"))
        )

        if not nombre or not apellido or not telefono:
            raise ValidationError("Nombre, apellido y teléfono son obligatorios.")
        if metodo not in METODOS_PAGO_NUEVOS:
            raise ValidationError({"metodo_pago": "Método de pago inválido."})

        comprobante = request.FILES.get("comprobante")
        if metodo == Pago.MetodoPago.TRANSFERENCIA:
            validar_comprobante_transferencia(comprobante)
        elif comprobante is not None:
            raise ValidationError({
                "comprobante": "Solo se adjunta un comprobante para transferencia."
            })

        with transaction.atomic():
            clase = get_object_or_404(
                Clase.objects.select_for_update(),
                pk=clase_id,
            )
            if request.user.rol == "COACH" and clase.coach_id != request.user.pk:
                raise PermissionDenied("Solo puedes registrar asistentes en tus clases asignadas.")
            if not clase.activa:
                raise ValidationError("La clase no está activa.")
            from membresias.servicios_horarios import fin_clase, puede_reservar_hasta
            if timezone.now() >= fin_clase(clase):
                raise ValidationError({"detail": "La clase ya finalizó y no permite registrar asistentes externos."})
            if not puede_reservar_hasta(clase):
                raise ValidationError({"detail": "Solo se puede registrar hasta 20 minutos después del inicio de la clase."})

            inscritos = clase.reservas.filter(
                estado__in=["CONFIRMADA", "PENDIENTE"]
            ).count() + AsistenteExterno.objects.filter(
                clase=clase,
                estado_registro=AsistenteExterno.EstadoRegistro.ACTIVO,
            ).count()
            if inscritos >= clase.cupos:
                raise ValidationError("No quedan cupos disponibles.")

            if AsistenteExterno.objects.filter(
                nombre__iexact=nombre,
                apellido__iexact=apellido,
                telefono=telefono,
                clase=clase,
                estado_registro=AsistenteExterno.EstadoRegistro.ACTIVO,
            ).exists():
                raise ValidationError("Este asistente externo ya fue registrado en la clase.")

            from membresias.servicios_precios import obtener_configuracion_particular
            configuracion = obtener_configuracion_particular(
                clase.categoria,
                bloquear=True,
            )
            validar_importes_compra(
                bebidas,
                request.data.get("total_esperado"),
                precio_particular=configuracion.precio_clp,
                precio_particular_esperado=request.data.get("precio_esperado"),
                requerir_precio_particular=bool(bebidas),
            )

            pago = Pago.objects.create(
                socio=None,
                tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
                metodo_pago=metodo,
                monto=0,
                estado=Pago.EstadoPago.PENDIENTE,
                comprobante=comprobante,
            )
            externo = AsistenteExterno.objects.create(
                nombre=nombre,
                apellido=apellido,
                telefono=telefono,
                clase=clase,
                pago=pago,
                responsable=request.user,
            )

            total = configuracion.precio_clp
            PagoDetalle.objects.create(
                pago=pago,
                tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                asistente_externo=externo,
                clase=clase,
                cantidad=1,
                precio_unitario=configuracion.precio_clp,
                subtotal=configuracion.precio_clp,
                estado_entrega="NO_APLICA",
            )

            total += agregar_bebidas_al_pago(
                pago,
                bebidas,
                asistente_externo=externo,
                clase=clase,
            )

            pago.monto = total
            pago.save(update_fields=["monto"])

        return Response({
            "asistente": AsistenteExternoSerializer(externo).data,
            "monto": pago.monto,
            "estado": pago.estado,
        }, status=201)


class AsistentesExternosView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AsistenteExternoSerializer

    def get_queryset(self):
        user = self.request.user
        if user.rol not in ("DUENA", "COACH"):
            raise PermissionDenied("Solo la dueña o un coach pueden consultar asistentes externos.")
        queryset = AsistenteExterno.objects.select_related(
            "clase", "pago", "responsable"
        ).order_by("-fecha_registro")
        if user.rol == "COACH":
            queryset = queryset.filter(clase__coach=user)
        clase_id = self.request.query_params.get("clase_id")
        if clase_id:
            queryset = queryset.filter(clase_id=clase_id)
        return queryset


class AsistenciaAsistenteExternoView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.rol not in ("DUENA", "COACH"):
            raise PermissionDenied("Solo la dueña o un coach pueden registrar asistencia.")
        asistencia = request.data.get("asistencia")
        if asistencia not in AsistenteExterno.Asistencia.values:
            raise ValidationError({"asistencia": "Usa ASISTIO o NO_ASISTIO."})

        with transaction.atomic():
            externo = (
                AsistenteExterno.objects.select_for_update()
                .select_related("clase", "pago")
                .filter(pk=pk)
                .first()
            )
            if externo is None:
                raise NotFound("El asistente externo no existe.")
            if request.user.rol == "COACH" and externo.clase.coach_id != request.user.pk:
                raise PermissionDenied("Solo puedes registrar asistencia en tus clases asignadas.")
            if not externo.clase.activa:
                raise ValidationError("La clase no está activa.")
            if externo.pago.estado not in (
                Pago.EstadoPago.PENDIENTE,
                Pago.EstadoPago.APROBADO,
            ):
                raise ValidationError(
                    "Solo se registra asistencia con pago pendiente o aprobado."
                )
            if externo.estado_registro != AsistenteExterno.EstadoRegistro.ACTIVO:
                raise ValidationError("El registro externo fue cancelado.")
            from membresias.servicios_horarios import puede_registrar_asistencia
            if not puede_registrar_asistencia(externo.clase):
                raise ValidationError(
                    "El registro normal se permite desde una hora antes hasta 20 minutos después del inicio."
                )
            if externo.asistencia != AsistenteExterno.Asistencia.PENDIENTE:
                raise ValidationError("La asistencia externa ya fue registrada.")
            externo.asistencia = asistencia
            externo.fecha_registro_asistencia = timezone.now()
            externo.save(update_fields=["asistencia", "fecha_registro_asistencia"])
        return Response(AsistenteExternoSerializer(externo).data)


class RegularizarPagoAsistenteExternoView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request, pk):
        metodo = normalizar_metodo_pago_nuevo(
            request.data.get("metodo_pago")
        )
        if metodo not in METODOS_PAGO_NUEVOS:
            raise ValidationError({"metodo_pago": "Método de pago inválido."})

        comprobante = request.FILES.get("comprobante")
        if metodo == Pago.MetodoPago.TRANSFERENCIA:
            validar_comprobante_transferencia(comprobante)
        elif comprobante is not None:
            raise ValidationError({
                "comprobante": "Solo se adjunta un comprobante para transferencia."
            })

        with transaction.atomic():
            externo = get_object_or_404(
                AsistenteExterno.objects.select_for_update().select_related(
                    "pago",
                    "clase",
                ),
                pk=pk,
            )
            if externo.asistencia != AsistenteExterno.Asistencia.ASISTIO:
                raise ValidationError(
                    "Solo se regulariza una asistencia externa ya registrada."
                )
            if externo.estado_registro != AsistenteExterno.EstadoRegistro.ACTIVO:
                raise ValidationError("El registro externo fue cancelado.")
            if (
                externo.pago.tipo_pago != Pago.TipoPago.ASISTENTE_EXTERNO
                or externo.pago.estado != Pago.EstadoPago.RECHAZADO
            ):
                raise ValidationError(
                    "La regularización requiere un pago original rechazado."
                )

            intentos = list(
                PagoDetalle.objects.select_for_update()
                .filter(
                    asistente_externo=externo,
                    tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                    pago__tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
                )
                .select_related("pago")
                .order_by("pago__fecha_pago", "pago_id", "pk")
            )
            detalle_original = next(
                (
                    detalle
                    for detalle in intentos
                    if detalle.pago_id == externo.pago_id
                ),
                None,
            )
            if detalle_original is None or detalle_original.subtotal <= 0:
                raise ValidationError(
                    "No se encontró el precio histórico de la clase externa."
                )

            pagos_intento = {
                detalle.pago_id: detalle.pago
                for detalle in intentos
            }
            if any(
                pago.estado == Pago.EstadoPago.APROBADO
                for pago in pagos_intento.values()
            ):
                raise ValidationError(
                    "La clase externa ya tiene un pago aprobado."
                )
            if any(
                pago_id != externo.pago_id
                and pago.estado == Pago.EstadoPago.PENDIENTE
                for pago_id, pago in pagos_intento.items()
            ):
                raise ValidationError(
                    "Ya existe un intento de regularización pendiente."
                )

            pago = Pago.objects.create(
                socio=None,
                tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
                metodo_pago=metodo,
                monto=detalle_original.subtotal,
                estado=Pago.EstadoPago.PENDIENTE,
                comprobante=comprobante,
            )
            PagoDetalle.objects.create(
                pago=pago,
                tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                asistente_externo=externo,
                clase=externo.clase,
                cantidad=1,
                precio_unitario=detalle_original.precio_unitario,
                subtotal=detalle_original.subtotal,
                estado_entrega="NO_APLICA",
            )

        return Response(PagoDuenaSerializer(pago).data, status=201)


class ReembolsosView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request):
        pago_id = parsear_entero_positivo(
            request.data.get("pago_id"),
            "pago_id",
            requerido=True,
        )
        detalle_id = parsear_entero_positivo(
            request.data.get("detalle_id"),
            "detalle_id",
        )
        credito_id = parsear_entero_positivo(
            request.data.get("credito_id"),
            "credito_id",
        )
        cantidad = parsear_entero_positivo(
            request.data.get("cantidad", 1),
            "cantidad",
            requerido=True,
        )
        motivo = (request.data.get("motivo") or "").strip()
        metodo = request.data.get("metodo")

        if not motivo:
            raise ValidationError({"motivo": "El motivo del reembolso es obligatorio."})
        if len(motivo) > 1000:
            raise ValidationError({"motivo": "El motivo no puede superar los 1000 caracteres."})
        if metodo not in Reembolso.Metodo.values:
            raise ValidationError({"metodo": "Método de devolución inválido."})
        if (not detalle_id and not credito_id) or (detalle_id and credito_id):
            raise ValidationError("Indica exactamente un detalle o un crédito a reembolsar.")
        comprobante = request.FILES.get("comprobante")
        if comprobante is not None:
            validar_comprobante_reembolso(comprobante)

        with transaction.atomic():
            pago = get_object_or_404(
                Pago.objects.select_for_update(),
                pk=pago_id,
            )
            if pago.estado != Pago.EstadoPago.APROBADO:
                raise ValidationError("Solo se reembolsan pagos aprobados.")

            detalle = None
            credito = None
            cantidad_reembolso = 1
            monto = 0
            if detalle_id:
                detalle = (
                    PagoDetalle.objects.select_for_update(of=("self",))
                    .select_related("bebida", "asistente_externo")
                    .filter(pk=detalle_id, pago=pago)
                    .first()
                )
                if detalle is None:
                    raise NotFound("El detalle no pertenece al pago.")
                if detalle.tipo == PagoDetalle.TipoConcepto.BEBIDA:
                    if detalle.estado_entrega != "PENDIENTE_ENTREGA":
                        raise ValidationError(
                            "Solo se reembolsan bebidas pagadas y no entregadas."
                        )
                    cantidades_previas = Reembolso.objects.filter(
                        detalle=detalle,
                        estado__in=[
                            Reembolso.Estado.PENDIENTE,
                            Reembolso.Estado.CONFIRMADO,
                        ],
                    ).aggregate(total=Sum("cantidad"))["total"] or 0
                    if cantidad > detalle.cantidad - cantidades_previas:
                        raise ValidationError(
                            "La cantidad supera las unidades disponibles para reembolso."
                        )
                    cantidad_reembolso = cantidad
                    monto = detalle.precio_unitario * cantidad
                elif (
                    detalle.tipo == PagoDetalle.TipoConcepto.CLASE_PARTICULAR
                    and detalle.asistente_externo_id
                ):
                    if detalle.estado_entrega != "NO_APLICA":
                        raise ValidationError("Este producto ya está siendo reembolsado o fue reembolsado.")
                    if Reembolso.objects.filter(
                        detalle=detalle,
                        estado__in=[
                            Reembolso.Estado.PENDIENTE,
                            Reembolso.Estado.CONFIRMADO,
                        ],
                    ).exists():
                        raise ValidationError("Este producto ya tiene un reembolso registrado.")
                    externo = (
                        AsistenteExterno.objects.select_for_update()
                        .get(pk=detalle.asistente_externo_id)
                    )
                    if (
                        externo.asistencia == AsistenteExterno.Asistencia.ASISTIO
                        or externo.estado_registro != AsistenteExterno.EstadoRegistro.ACTIVO
                    ):
                        raise ValidationError(
                            "No se reembolsa una clase externa ya asistida o cancelada."
                        )
                    if cantidad != 1:
                        raise ValidationError("La clase externa corresponde a una unidad.")
                    monto = detalle.subtotal
                    cantidad_reembolso = 1
                else:
                    raise ValidationError(
                        "Este concepto no es reembolsable mediante este flujo."
                    )
            if credito_id:
                credito = (
                    CreditoClaseParticular.objects.select_for_update()
                    .filter(pk=credito_id, pago=pago)
                    .first()
                )
                if credito is None:
                    raise NotFound("El crédito no pertenece al pago.")
                if credito.estado != CreditoClaseParticular.Estado.VIGENTE:
                    raise ValidationError("Solo se reembolsan créditos todavía no utilizados.")
                if credito.reservas.filter(
                    estado=Reserva.Estado.CONFIRMADA,
                    asistencia__in=[
                        Reserva.Asistencia.PENDIENTE,
                        Reserva.Asistencia.ASISTIO,
                    ],
                ).exists():
                    raise ValidationError("No se puede reembolsar un crédito asignado a una reserva activa.")
                detalle_clase = PagoDetalle.objects.select_for_update().filter(
                    pago=pago,
                    tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                ).first()
                if detalle_clase is None:
                    raise ValidationError("El pago no tiene el detalle histórico de la clase.")
                monto = detalle_clase.subtotal
                cantidad_reembolso = 1

            reembolsado = Reembolso.objects.filter(
                pago=pago,
                estado__in=[
                    Reembolso.Estado.PENDIENTE,
                    Reembolso.Estado.CONFIRMADO,
                ],
            ).aggregate(total=Sum("monto"))["total"] or 0
            if monto <= 0 or reembolsado + monto > pago.monto:
                raise ValidationError(
                    "El monto excede el importe pagado todavía disponible."
                )

            reembolso = Reembolso.objects.create(
                pago=pago,
                detalle=detalle,
                credito=credito,
                cantidad=cantidad_reembolso,
                monto=monto,
                motivo=motivo,
                metodo=metodo,
                comprobante=comprobante,
                duena=request.user,
            )
            if credito:
                credito.estado = "BLOQUEADO"
                credito.save(update_fields=["estado", "fecha_actualizacion"])
            if detalle:
                detalle.estado_entrega = "REEMBOLSO_PENDIENTE"
                detalle.save(update_fields=["estado_entrega"])

        return Response(ReembolsoSerializer(reembolso).data, status=201)

    def get(self, request):
        queryset = Reembolso.objects.select_related(
            "pago", "detalle", "credito", "duena"
        ).order_by("-fecha_creacion")
        return Response(ReembolsoSerializer(queryset, many=True).data)


class ResolverReembolsoView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser, parsers.JSONParser]

    def post(self, request, pk):
        decision = request.data.get("decision")
        if decision not in ("CONFIRMAR", "RECHAZAR"):
            raise ValidationError({"decision": "Usa CONFIRMAR o RECHAZAR."})
        comprobante = request.FILES.get("comprobante")
        if comprobante is not None:
            validar_comprobante_reembolso(comprobante)

        with transaction.atomic():
            reembolso = get_object_or_404(
                Reembolso.objects.select_for_update(),
                pk=pk,
            )
            if reembolso.estado != Reembolso.Estado.PENDIENTE:
                raise ValidationError("El reembolso ya fue resuelto.")
            pago = get_object_or_404(
                Pago.objects.select_for_update(),
                pk=reembolso.pago_id,
            )
            detalle = None
            credito = None
            if reembolso.detalle_id:
                detalle = get_object_or_404(
                    PagoDetalle.objects.select_for_update(of=("self",)).select_related(
                    "bebida", "asistente_externo"
                    ),
                    pk=reembolso.detalle_id,
                )
            if reembolso.credito_id:
                credito = get_object_or_404(
                    CreditoClaseParticular.objects.select_for_update(),
                    pk=reembolso.credito_id,
                )

            if decision == "CONFIRMAR":
                if reembolso.metodo == Reembolso.Metodo.TRANSFERENCIA:
                    if comprobante is None and not reembolso.comprobante:
                        raise ValidationError({
                            "comprobante": "Adjunta el comprobante de devolución para confirmar."
                        })
                if comprobante is not None:
                    reembolso.comprobante = comprobante
                reembolso.estado = Reembolso.Estado.CONFIRMADO
                if credito:
                    if credito.estado != "BLOQUEADO":
                        raise ValidationError("El crédito ya no está bloqueado para este reembolso.")
                    credito.estado = "REEMBOLSADO"
                    credito.save(update_fields=["estado", "fecha_actualizacion"])
                if detalle and detalle.tipo == PagoDetalle.TipoConcepto.BEBIDA:
                    bebida = Bebida.objects.select_for_update().get(pk=detalle.bebida_id)
                    bebida.stock += reembolso.cantidad
                    bebida.save(update_fields=["stock", "fecha_actualizacion"])
                    refunded_quantity = (
                        Reembolso.objects.filter(
                            detalle=detalle,
                            estado__in=[
                                Reembolso.Estado.PENDIENTE,
                                Reembolso.Estado.CONFIRMADO,
                            ],
                        ).aggregate(total=Sum("cantidad"))["total"] or 0
                    )
                    detalle.estado_entrega = (
                        "REEMBOLSADA"
                        if refunded_quantity >= detalle.cantidad
                        else "PENDIENTE_ENTREGA"
                    )
                    detalle.save(update_fields=["estado_entrega"])
                elif detalle:
                    detalle.estado_entrega = "REEMBOLSADA"
                    detalle.save(update_fields=["estado_entrega"])
                    if detalle.asistente_externo_id:
                        AsistenteExterno.objects.filter(
                            pk=detalle.asistente_externo_id
                        ).update(estado_registro=AsistenteExterno.EstadoRegistro.CANCELADO)
            else:
                reembolso.estado = Reembolso.Estado.RECHAZADO
                if credito and credito.estado == "BLOQUEADO":
                    credito.estado = "VIGENTE"
                    credito.save(update_fields=["estado", "fecha_actualizacion"])
                if detalle:
                    detalle.estado_entrega = (
                        "PENDIENTE_ENTREGA"
                        if detalle.tipo == PagoDetalle.TipoConcepto.BEBIDA
                        else "NO_APLICA"
                    )
                    detalle.save(update_fields=["estado_entrega"])

            reembolso.fecha_resolucion = timezone.now()
            reembolso.resuelto_por = request.user
            reembolso.save(update_fields=[
                "estado",
                "comprobante",
                "fecha_resolucion",
                "resuelto_por",
            ])
        return Response(ReembolsoSerializer(reembolso).data)


class ReembolsoDocumentoView(APIView):
    permission_classes = [IsAuthenticated, EsDuena]

    def get(self, request, pk):
        reembolso = get_object_or_404(Reembolso, pk=pk)
        if not reembolso.comprobante:
            raise NotFound("El reembolso no tiene comprobante.")
        try:
            archivo = reembolso.comprobante.open("rb")
        except (FileNotFoundError, OSError):
            raise NotFound("No se encontró el archivo solicitado.")
        return FileResponse(
            archivo,
            as_attachment=False,
            filename=reembolso.comprobante.name.rsplit("/", 1)[-1],
        )


class BoletaPagoSocioView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pago_id):
        if request.user.rol != "SOCIO":
            return HttpResponse(
                "No tienes permiso para consultar esta boleta.",
                status=403
            )

        pago = get_object_or_404(
            Pago,
            id=pago_id,
            socio=request.user
        )

        if pago.estado != "APROBADO":
            return HttpResponse(
                "La boleta no está disponible para este pago.",
                status=404
            )

        if not pago.boleta:
            return HttpResponse(
                "Este pago no tiene una boleta adjunta.",
                status=404
            )

        try:
            archivo = pago.boleta.open("rb")
        except (FileNotFoundError, OSError):
            return HttpResponse(
                "No se encontró el archivo solicitado.",
                status=404
            )

        nombre_archivo = pago.boleta.name.rsplit("/", 1)[-1]

        return FileResponse(
            archivo,
            as_attachment=False,
            filename=nombre_archivo
        )
