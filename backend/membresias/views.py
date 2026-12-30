from datetime import datetime, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from rest_framework import generics, permissions, status
from rest_framework.exceptions import (
    ValidationError,
    PermissionDenied,
    NotFound,
)
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.parsers import (
    MultiPartParser,
    FormParser,
    JSONParser,
)

from PIL import Image, UnidentifiedImageError

from clases.models import Clase, CategoriaClase
from pagos.models import AsistenteExterno, Pago, PagoDetalle
from pagos.services import (
    METODOS_PAGO_NUEVOS,
    agregar_bebidas_al_pago,
    cambiar_estado_pago_producto,
    normalizar_metodo_pago_nuevo,
    parsear_bebidas,
    validar_importes_compra,
)

from .models import (
    Membresia,
    Reserva,
    PlanMembresia,
    CreditoClaseParticular,
    sumar_meses,
)

from .serializers import (
    MembresiaSerializer,
    ReservaSerializer,
)

from .servicios_precios import (
    obtener_configuracion_particular,
    validar_precio_esperado,
)
from .servicios_creditos import (
    crear_credito_si_corresponde,
    devolver_credito_por_reserva,
    consumir_credito_por_asistencia,
)
from .servicios_horarios import puede_cancelar_hasta, puede_registrar_asistencia

from notificaciones.services import (
    notificar_solicitud_membresia,
    notificar_reserva_particular,
    notificar_resultado_membresia,
    notificar_resultado_reserva_particular,
)


class SoloDuena(permissions.BasePermission):

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.rol == "DUENA"
        )


def verificar_socio(user):

    if user.rol != "SOCIO":
        raise PermissionDenied(
            "Esta acción está disponible solo para socios."
        )


def validar_resolucion_pago(pago, decision, datos, archivos):

    if decision == "RECHAZAR":

        motivo = datos.get("motivo_rechazo", "")

        if not isinstance(motivo, str):
            raise ValidationError({
                "motivo_rechazo": "Debes ingresar un motivo válido."
            })

        motivo = motivo.strip()

        if not motivo:
            raise ValidationError({
                "motivo_rechazo": "Debes indicar el motivo del rechazo."
            })

        if len(motivo) > 1000:
            raise ValidationError({
                "motivo_rechazo": (
                    "El motivo no puede superar los 1000 caracteres."
                )
            })

        return None, motivo

    if decision != "APROBAR":
        raise ValidationError({
            "decision": "Usa APROBAR o RECHAZAR."
        })

    if pago.metodo_pago == Pago.MetodoPago.TRANSFERENCIA:

        if not pago.comprobante:
            raise ValidationError({
                "comprobante": (
                    "El pago no tiene comprobante de transferencia."
                )
            })

        return None, ""

    boleta = archivos.get("boleta")

    if boleta is None:
        raise ValidationError({
            "boleta": "Debes adjuntar la boleta antes de aprobar."
        })

    if boleta.size > 10 * 1024 * 1024:
        raise ValidationError({
            "boleta": "La boleta no puede superar los 10 MB."
        })

    extension = Path(boleta.name).suffix.lower()

    if extension not in (
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".pdf"
    ):
        raise ValidationError({
            "boleta": "Solo se permiten archivos JPG, PNG, WEBP o PDF."
        })

    boleta.seek(0)

    if extension == ".pdf":

        if boleta.read(5) != b"%PDF-":
            raise ValidationError({
                "boleta": "El archivo no parece ser un PDF válido."
            })

    else:

        try:

            with Image.open(boleta) as imagen:

                formato = imagen.format

                imagen.verify()

            if formato not in (
                "JPEG",
                "PNG",
                "WEBP"
            ):
                raise ValidationError({
                    "boleta": "El formato de imagen no es válido."
                })

        except (
            UnidentifiedImageError,
            OSError,
            ValueError
        ):
            raise ValidationError({
                "boleta": "La imagen no es válida."
            })

    boleta.seek(0)

    return boleta, ""


def validar_identificador(valor, campo):

    if (
        isinstance(valor, bool)
        or not isinstance(valor, (str, int))
        or not str(valor).isascii()
        or not str(valor).isdigit()
        or len(str(valor)) > 19
        or not 1 <= int(valor) <= 9223372036854775807
    ):
        raise ValidationError({
            campo: "Debes indicar un identificador válido."
        })

    return int(valor)


def validar_clase(clase):

    inicio = timezone.make_aware(
        datetime.combine(
            clase.fecha,
            clase.hora_inicio
        ),
        timezone.get_current_timezone()
    )

    ahora = timezone.now()
    fin = timezone.make_aware(
        datetime.combine(clase.fecha, clase.hora_fin),
        timezone.get_current_timezone(),
    )
    if ahora >= fin:
        raise ValidationError("La clase ya finalizó y no admite nuevas reservas.")
    limite = inicio + timedelta(minutes=20)
    if not clase.activa or ahora > limite:
        raise ValidationError(
            "El plazo de reserva terminó: solo se puede reservar "
            "hasta 20 minutos después del inicio."
        )

    inscritos = Reserva.objects.filter(
        clase=clase,
        estado__in=[
            Reserva.Estado.CONFIRMADA,
            Reserva.Estado.PENDIENTE
        ]
    ).count()
    inscritos += AsistenteExterno.objects.filter(
        clase=clase,
        estado_registro=AsistenteExterno.EstadoRegistro.ACTIVO,
    ).count()

    if inscritos >= clase.cupos:

        raise ValidationError(
            "No quedan cupos disponibles."
        )


class PlanesView(APIView):

    permission_classes = [
        permissions.IsAuthenticated
    ]

    def get(self, request):

        planes = [
            {
                "codigo": plan.codigo,
                "nombre": plan.nombre,
                "clases": plan.clases,
                "duracion_meses": plan.duracion_meses,
                "clases_totales": plan.clases_totales,
                "precio_clp": plan.precio_clp,
                "categoria": plan.categoria,
            }
            for plan in
            PlanMembresia.objects.all().order_by("id")
        ]

        precio_particular = (
            obtener_configuracion_particular(
                CategoriaClase.DIRIGIDA
            )
        )

        planes.append({
            "codigo": "CLASE_PARTICULAR",
            "nombre": "Clase particular",
            "clases": 1,
            "duracion_meses": 1,
            "clases_totales": 1,
            "precio_clp": precio_particular.precio_clp,
            "categoria": CategoriaClase.DIRIGIDA,
        })

        return Response(planes)


class MembresiasView(generics.ListAPIView):

    permission_classes = [
        permissions.IsAuthenticated
    ]

    serializer_class = MembresiaSerializer

    def get_queryset(self):

        qs = Membresia.objects.select_related(
            "socio",
            "pago"
        ).order_by("-fecha_solicitud")

        if self.request.user.rol == "DUENA":
            return qs

        if self.request.user.rol == "SOCIO":
            return qs.filter(
                socio=self.request.user
            )

        return qs.none()


class ComprarPlanView(APIView):

    permission_classes = [
        permissions.IsAuthenticated
    ]

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser
    ]

    def post(self, request):

        verificar_socio(request.user)

        plan = request.data.get("plan")

        metodo = normalizar_metodo_pago_nuevo(
            request.data.get("metodo_pago")
        )

        comprobante = request.FILES.get(
            "comprobante"
        )

        if (
            not isinstance(plan, str)
            or not plan.strip()
            or len(plan) > 50
        ):
            raise ValidationError({
                "plan": "Plan inválido."
            })

        if metodo not in METODOS_PAGO_NUEVOS:
            raise ValidationError({
                "metodo_pago": "Método de pago inválido."
            })

        if metodo == Pago.MetodoPago.TRANSFERENCIA:

            if comprobante is None:
                raise ValidationError({
                    "comprobante": (
                        "Debes adjuntar una imagen del "
                        "comprobante de transferencia."
                    )
                })

            if comprobante.size > 10 * 1024 * 1024:
                raise ValidationError({
                    "comprobante": (
                        "La imagen no puede superar los 10 MB."
                    )
                })

            try:

                comprobante.seek(0)

                with Image.open(comprobante) as imagen:

                    formato = imagen.format

                    imagen.verify()

                if formato not in (
                    "JPEG",
                    "PNG",
                    "WEBP"
                ):
                    raise ValidationError({
                        "comprobante": (
                            "Solo se permiten imágenes JPG, PNG o WEBP."
                        )
                    })

                comprobante.seek(0)

            except (
                UnidentifiedImageError,
                OSError,
                ValueError
            ):
                raise ValidationError({
                    "comprobante": (
                        "El archivo no es una imagen válida."
                    )
                })

        elif comprobante is not None:

            raise ValidationError({
                "comprobante": (
                    "Solo debes adjuntar comprobante "
                    "si pagas por transferencia."
                )
            })

        with transaction.atomic():

            Usuario = get_user_model()

            Usuario.objects.select_for_update().get(
                pk=request.user.pk
            )

            try:

                plan_configurado = (
                    PlanMembresia.objects
                    .select_for_update()
                    .get(codigo=plan)
                )

            except PlanMembresia.DoesNotExist:

                raise ValidationError({
                    "plan": "Plan inválido."
                })

            categoria = plan_configurado.categoria

            if Membresia.objects.filter(
                socio=request.user,
                categoria=categoria,
                estado=Membresia.Estado.PENDIENTE
            ).exists():

                raise ValidationError({
                    "membresia": (
                        "Ya tienes una solicitud pendiente "
                        "para esta categoría."
                    )
                })

            if Membresia.objects.filter(
                socio=request.user,
                categoria=categoria,
                estado=Membresia.Estado.ACTIVA,
                fecha_vencimiento__gt=timezone.localdate()
            ).exists():

                raise ValidationError({
                    "membresia": (
                        "Ya tienes una membresía activa "
                        "para esta categoría."
                    )
                })

            validar_precio_esperado(
                request.data,
                plan_configurado.precio_clp,
                categoria
            )

            for campo, valor in (
                ("duracion_esperada", plan_configurado.duracion_meses),
                ("clases_por_mes_esperadas", plan_configurado.clases),
            ):
                informado = request.data.get(campo)
                if informado is None and plan_configurado.duracion_meses == 1:
                    continue
                if informado is None:
                    raise ValidationError("Actualiza la aplicación para contratar planes de varios meses.")
                if (
                    isinstance(informado, bool)
                    or str(informado) != str(valor)
                ):
                    raise ValidationError("El plan cambió. Vuelve al resumen y confirma las condiciones actualizadas.")

            pago = Pago.objects.create(
                socio=request.user,
                tipo_pago=Pago.TipoPago.MEMBRESIA,
                metodo_pago=metodo,
                monto=plan_configurado.precio_clp,
                estado=Pago.EstadoPago.PENDIENTE,
                comprobante=comprobante
            )

            membresia = Membresia.objects.create(
                socio=request.user,
                pago=pago,
                plan=plan_configurado.codigo,
                nombre_plan=plan_configurado.nombre,
                categoria=plan_configurado.categoria,
                clases_totales=plan_configurado.clases_totales,
                duracion_meses=plan_configurado.duracion_meses,
                clases_por_mes=plan_configurado.clases,
                clases_restantes=plan_configurado.clases
            )

            notificar_solicitud_membresia(
                membresia
            )

        return Response(
            MembresiaSerializer(membresia).data,
            status=status.HTTP_201_CREATED
        )


class ResolverMembresiaView(APIView):

    permission_classes = [
        SoloDuena
    ]

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser
    ]

    def post(self, request, pk):

        decision = request.data.get("decision")

        if decision not in (
            "APROBAR",
            "RECHAZAR"
        ):
            raise ValidationError({
                "decision": "Usa APROBAR o RECHAZAR."
            })

        with transaction.atomic():

            try:

                membresia = (
                    Membresia.objects
                    .select_for_update(of=("self",))
                    .select_related("pago")
                    .get(pk=pk)
                )

            except Membresia.DoesNotExist:

                raise NotFound(
                    "Membresía no encontrada."
                )

            if membresia.estado != Membresia.Estado.PENDIENTE:

                raise ValidationError(
                    "La membresía ya fue resuelta."
                )

            pago = (
                Pago.objects
                .select_for_update()
                .get(pk=membresia.pago_id)
            )

            if pago.estado != Pago.EstadoPago.PENDIENTE:

                raise ValidationError(
                    "El pago ya fue resuelto."
                )

            boleta, motivo = validar_resolucion_pago(
                pago,
                decision,
                request.data,
                request.FILES
            )

            if decision == "APROBAR":

                ahora = timezone.now()

                membresia.estado = (
                    Membresia.Estado.ACTIVA
                )

                membresia.fecha_aprobacion = ahora

                membresia.fecha_vencimiento = sumar_meses(
                    timezone.localdate(ahora),
                    membresia.duracion_meses,
                )

                pago.estado = (
                    Pago.EstadoPago.APROBADO
                )

                pago.motivo_rechazo = ""

                if boleta is not None:
                    pago.boleta = boleta

            else:

                membresia.estado = (
                    Membresia.Estado.RECHAZADA
                )

                pago.estado = (
                    Pago.EstadoPago.RECHAZADO
                )

                pago.motivo_rechazo = motivo

            pago.save(
                update_fields=[
                    "estado",
                    "boleta",
                    "motivo_rechazo"
                ]
            )

            membresia.save(
                update_fields=[
                    "estado",
                    "fecha_aprobacion",
                    "fecha_vencimiento"
                ]
            )

            notificar_resultado_membresia(
                membresia,
                aprobada=(decision == "APROBAR"),
                motivo=motivo
            )

        return Response(
            MembresiaSerializer(membresia).data
        )


class ReservasView(generics.ListAPIView):

    permission_classes = [
        permissions.IsAuthenticated
    ]

    serializer_class = ReservaSerializer

    def get_queryset(self):

        qs = Reserva.objects.select_related(
            "clase",
            "clase__coach",
            "socio",
            "membresia"
        ).order_by("-fecha_creacion")

        if self.request.user.rol == "DUENA":
            return qs

        if self.request.user.rol == "SOCIO":

            return qs.filter(
                socio=self.request.user
            )

        if self.request.user.rol == "COACH":

            return qs.filter(
                clase__coach=self.request.user
            )

        return qs.none()


class ReservarClaseView(APIView):

    permission_classes = [
        permissions.IsAuthenticated
    ]

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser
    ]

    def post(self, request):

        verificar_socio(request.user)

        clase_id = validar_identificador(
            request.data.get("clase_id"),
            "clase_id"
        )

        modalidad = request.data.get("modalidad")

        if modalidad not in (
            "MEMBRESIA",
            "PARTICULAR",
            "CREDITO",
        ):

            raise ValidationError({
                "modalidad": "Usa MEMBRESIA, PARTICULAR o CREDITO."
            })

        metodo = normalizar_metodo_pago_nuevo(
            request.data.get("metodo_pago")
        )
        comprobante = request.FILES.get("comprobante")
        lineas_bebidas = parsear_bebidas(
            request.data.get("bebidas", request.data.get("bebidas_json"))
        )

        requiere_pago = modalidad == "PARTICULAR" or bool(lineas_bebidas)
        if requiere_pago and metodo not in METODOS_PAGO_NUEVOS:
            raise ValidationError({"metodo_pago": "Método de pago inválido."})
        if not requiere_pago and comprobante is not None:
            raise ValidationError({
                "comprobante": "No corresponde adjuntar un comprobante en esta reserva."
            })

        if requiere_pago and metodo == Pago.MetodoPago.TRANSFERENCIA:
            if comprobante is None:
                raise ValidationError({
                    "comprobante": "Debes adjuntar el comprobante de transferencia."
                })
            if comprobante.size > 10 * 1024 * 1024:
                raise ValidationError({
                    "comprobante": "El comprobante no puede superar los 10 MB."
                })
            try:
                comprobante.seek(0)
                with Image.open(comprobante) as imagen:
                    formato = imagen.format
                    imagen.verify()
                if formato not in ("JPEG", "PNG", "WEBP"):
                    raise ValidationError({
                        "comprobante": "Solo se permiten imágenes JPG, PNG o WEBP."
                    })
                comprobante.seek(0)
            except (UnidentifiedImageError, OSError, ValueError):
                raise ValidationError({
                    "comprobante": "El archivo no es una imagen válida."
                })
        elif comprobante is not None:
            raise ValidationError({
                "comprobante": "Solo debes adjuntar comprobante si pagas por transferencia."
            })

        try:

            with transaction.atomic():

                try:

                    clase = (
                        Clase.objects
                        .select_for_update()
                        .get(pk=clase_id)
                    )

                except Clase.DoesNotExist:

                    raise NotFound(
                        "Clase no encontrada."
                    )

                validar_clase(clase)

                categoria_clase = clase.categoria

                if Reserva.objects.filter(
                    socio=request.user,
                    clase=clase,
                    estado__in=[
                        Reserva.Estado.CONFIRMADA,
                        Reserva.Estado.PENDIENTE
                    ]
                ).exists():

                    raise ValidationError(
                        "Ya tienes una reserva para esta clase."
                    )

                configuracion_precio = None
                if modalidad == "PARTICULAR":
                    configuracion_precio = obtener_configuracion_particular(
                        categoria_clase,
                        bloquear=True,
                    )

                validar_importes_compra(
                    lineas_bebidas,
                    request.data.get("total_esperado"),
                    precio_particular=(
                        configuracion_precio.precio_clp
                        if configuracion_precio is not None
                        else None
                    ),
                    precio_particular_esperado=request.data.get(
                        "precio_esperado"
                    ),
                    requerir_precio_particular=(
                        modalidad == "PARTICULAR"
                        and (
                            bool(lineas_bebidas)
                            or categoria_clase == "MUSCULACION"
                        )
                    ),
                )

                pago_bebidas = None
                if modalidad == "MEMBRESIA":

                    membresia_id = validar_identificador(
                        request.data.get("membresia_id"),
                        "membresia_id"
                    )

                    try:

                        membresia = (
                            Membresia.objects
                            .select_for_update()
                            .get(
                                pk=membresia_id,
                                socio=request.user
                            )
                        )

                    except Membresia.DoesNotExist:

                        raise NotFound(
                            "Membresía no encontrada."
                        )

                    if membresia.categoria != categoria_clase:

                        raise ValidationError({
                            "membresia": (
                                "Esta membresía no es compatible "
                                "con la clase seleccionada."
                            )
                        })

                    periodo = membresia.sincronizar_cupos()
                    if (
                        periodo is None
                        or membresia.clases_restantes == 0
                    ):

                        raise ValidationError(
                            "La membresía está vencida, pendiente "
                            "o sin clases disponibles."
                        )

                    if clase.fecha >= membresia.fecha_vencimiento:

                        raise ValidationError({
                            "membresia": (
                                "La fecha de la clase está fuera "
                                "de la vigencia de tu membresía."
                            )
                        })

                    if (
                        membresia.periodo_para_fecha(clase.fecha) != periodo
                    ):
                        raise ValidationError({
                            "membresia": "La clase corresponde a otro período mensual. Puedes reservar cuando se renueven tus cupos."
                        })

                    membresia.clases_restantes -= 1

                    membresia.save(
                        update_fields=[
                            "clases_restantes"
                        ]
                    )

                    reserva = Reserva.objects.create(
                        socio=request.user,
                        clase=clase,
                        membresia=membresia
                    )

                elif modalidad == "CREDITO":

                    credito_id = validar_identificador(
                        request.data.get("credito_id"),
                        "credito_id",
                    )

                    try:
                        credito = (
                            CreditoClaseParticular.objects
                            .select_for_update()
                            .get(
                                pk=credito_id,
                                pago__socio=request.user,
                                estado=CreditoClaseParticular.Estado.VIGENTE,
                            )
                        )
                    except CreditoClaseParticular.DoesNotExist:
                        raise NotFound("Crédito disponible no encontrado.")

                    if credito.categoria != categoria_clase:
                        raise ValidationError({
                            "credito": "El crédito no corresponde a esta categoría."
                        })

                    if Reserva.objects.filter(
                        credito_particular=credito,
                        estado=Reserva.Estado.CONFIRMADA,
                        asistencia__in=[
                            Reserva.Asistencia.PENDIENTE,
                            Reserva.Asistencia.ASISTIO,
                        ],
                    ).exists():
                        raise ValidationError(
                            "Este crédito ya está utilizado en otra reserva."
                        )

                    reserva = Reserva.objects.create(
                        socio=request.user,
                        clase=clase,
                        credito_particular=credito,
                    )

                else:
                    pago = Pago.objects.create(
                        socio=request.user,
                        tipo_pago=(
                            Pago.TipoPago.MIXTO
                            if lineas_bebidas
                            else Pago.TipoPago.CLASE_PARTICULAR
                        ),
                        metodo_pago=metodo,
                        monto=0,
                        estado=Pago.EstadoPago.PENDIENTE,
                        comprobante=comprobante
                    )

                    reserva = Reserva.objects.create(
                        socio=request.user,
                        clase=clase,
                        pago=pago,
                        estado=Reserva.Estado.PENDIENTE
                    )

                    PagoDetalle.objects.create(
                        pago=pago,
                        tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                        reserva=reserva,
                        cantidad=1,
                        precio_unitario=configuracion_precio.precio_clp,
                        subtotal=configuracion_precio.precio_clp,
                        estado_entrega="NO_APLICA",
                    )
                    pago.monto = configuracion_precio.precio_clp
                    pago.monto += agregar_bebidas_al_pago(
                        pago,
                        lineas_bebidas,
                    )
                    pago.save(update_fields=["monto"])

                    notificar_reserva_particular(
                        reserva
                    )

                if modalidad != "PARTICULAR" and lineas_bebidas:
                    pago_bebidas = Pago.objects.create(
                        socio=request.user,
                        tipo_pago=Pago.TipoPago.BEBIDAS,
                        metodo_pago=metodo,
                        monto=0,
                        estado=Pago.EstadoPago.PENDIENTE,
                        comprobante=comprobante,
                    )
                    pago_bebidas.monto = agregar_bebidas_al_pago(
                        pago_bebidas,
                        lineas_bebidas,
                    )
                    pago_bebidas.save(update_fields=["monto"])

        except IntegrityError:

            raise ValidationError(
                "Ya tienes una reserva para esta clase."
            )

        datos_reserva = ReservaSerializer(reserva).data
        if pago_bebidas is not None:
            datos_reserva["pago_bebidas"] = {
                "id": pago_bebidas.id,
                "monto": pago_bebidas.monto,
                "estado": pago_bebidas.estado,
            }
        return Response(datos_reserva, status=status.HTTP_201_CREATED)


class ResolverReservaParticularView(APIView):

    permission_classes = [
        SoloDuena
    ]

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser
    ]

    def post(self, request, pk):

        decision = request.data.get("decision")

        if decision not in (
            "APROBAR",
            "RECHAZAR"
        ):

            raise ValidationError({
                "decision": "Usa APROBAR o RECHAZAR."
            })

        with transaction.atomic():

            try:

                reserva = (
                    Reserva.objects
                    .select_for_update(of=("self",))
                    .select_related("pago")
                    .get(
                        pk=pk,
                        pago__isnull=False
                    )
                )

            except Reserva.DoesNotExist:

                raise NotFound(
                    "Reserva particular no encontrada."
                )

            if reserva.estado not in (
                Reserva.Estado.PENDIENTE,
                Reserva.Estado.CANCELADA,
            ):

                raise ValidationError(
                    "La reserva ya fue resuelta."
                )

            pago = (
                Pago.objects
                .select_for_update()
                .get(pk=reserva.pago_id)
            )

            if pago.estado != Pago.EstadoPago.PENDIENTE:

                raise ValidationError(
                    "El pago ya fue resuelto."
                )

            boleta, motivo = validar_resolucion_pago(
                pago,
                decision,
                request.data,
                request.FILES
            )

            if boleta is not None:
                pago.boleta = boleta
            cambiar_estado_pago_producto(pago, decision, motivo)

            if decision == "APROBAR":
                if reserva.estado != Reserva.Estado.CANCELADA:
                    reserva.estado = Reserva.Estado.CONFIRMADA
            else:
                reserva.estado = Reserva.Estado.CANCELADA

            reserva.save(
                update_fields=[
                    "estado"
                ]
            )

            notificar_resultado_reserva_particular(
                reserva,
                aprobada=(decision == "APROBAR"),
                motivo=motivo
            )

        return Response(
            ReservaSerializer(reserva).data
        )


class CancelarReservaView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        verificar_socio(request.user)

        with transaction.atomic():
            reserva = (
                Reserva.objects
                .select_for_update(of=("self",))
                .select_related("clase", "membresia", "pago", "credito_particular")
                .get(pk=pk)
            )

            if reserva.socio_id != request.user.pk:
                raise PermissionDenied("No puedes cancelar una reserva de otro socio.")
            if reserva.estado == Reserva.Estado.CANCELADA:
                raise ValidationError("Esta reserva ya fue cancelada.")
            if reserva.asistencia == Reserva.Asistencia.ASISTIO:
                raise ValidationError("No puedes cancelar una reserva con asistencia registrada.")
            if reserva.estado not in (
                Reserva.Estado.CONFIRMADA,
                Reserva.Estado.PENDIENTE,
            ):
                raise ValidationError("Esta reserva no puede cancelarse.")
            if not puede_cancelar_hasta(reserva.clase):
                raise ValidationError(
                    "Solo puedes cancelar hasta 10 minutos después del inicio."
                )

            reserva.estado = Reserva.Estado.CANCELADA
            reserva.fecha_cancelacion_socio = timezone.now()

            if reserva.membresia_id and not reserva.clase_devuelta:
                membresia = (
                    Membresia.objects.select_for_update().get(pk=reserva.membresia_id)
                )
                membresia.devolver_cupo(reserva)

            devolver_credito_por_reserva(reserva)

            if reserva.pago_id:
                pago = Pago.objects.select_for_update().get(pk=reserva.pago_id)
                if pago.estado == Pago.EstadoPago.APROBADO:
                    crear_credito_si_corresponde(pago, reserva)

            reserva.save(update_fields=[
                "estado",
                "fecha_cancelacion_socio",
                "clase_devuelta",
            ])

        return Response(
            {
                "codigo": "RESERVA_CANCELADA",
                "mensaje": "Reserva cancelada correctamente.",
                "reserva": ReservaSerializer(reserva).data,
            }
        )


class CreditosClaseParticularView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        verificar_socio(request.user)
        creditos = (
            CreditoClaseParticular.objects
            .select_related("pago")
            .filter(pago__socio=request.user)
            .order_by("-fecha_creacion")
        )
        return Response([
            {
                "id": credito.id,
                "categoria": credito.categoria,
                "estado": credito.estado,
                "disponible": credito.estado == CreditoClaseParticular.Estado.VIGENTE
                and not credito.reservas.filter(
                    estado=Reserva.Estado.CONFIRMADA,
                    asistencia__in=[
                        Reserva.Asistencia.PENDIENTE,
                        Reserva.Asistencia.ASISTIO,
                    ],
                ).exists(),
                "fecha_creacion": credito.fecha_creacion,
            }
            for credito in creditos
        ])


class RegistrarAsistenciaView(APIView):

    permission_classes = [
        permissions.IsAuthenticated
    ]

    def post(self, request, pk):

        if request.user.rol not in (
            "DUENA",
            "COACH"
        ):

            raise PermissionDenied(
                "Solo la dueña o el coach asignado "
                "pueden registrar asistencia."
            )

        asistencia = request.data.get("asistencia")

        if asistencia not in (
            Reserva.Asistencia.ASISTIO,
            Reserva.Asistencia.NO_ASISTIO
        ):

            raise ValidationError({
                "asistencia": "Usa ASISTIO o NO_ASISTIO."
            })

        with transaction.atomic():

            try:

                reserva = (
                    Reserva.objects
                    .select_for_update(of=("self",))
                    .select_related(
                        "clase",
                        "membresia"
                    )
                    .get(pk=pk)
                )

            except Reserva.DoesNotExist:

                raise NotFound(
                    "Reserva no encontrada."
                )

            if (
                request.user.rol == "COACH"
                and reserva.clase.coach_id != request.user.pk
            ):

                raise PermissionDenied(
                    "Solo puedes registrar asistencia "
                    "en tus propias clases."
                )

            if reserva.estado != Reserva.Estado.CONFIRMADA:

                raise ValidationError(
                    "Solo se registra asistencia "
                    "en reservas confirmadas."
                )

            if reserva.asistencia != Reserva.Asistencia.PENDIENTE:

                raise ValidationError(
                    "La asistencia ya fue registrada. "
                    "No se puede aplicar dos veces."
                )

            if not puede_registrar_asistencia(reserva.clase):

                raise ValidationError(
                    "El registro normal se permite desde una hora antes "
                    "hasta 20 minutos después del inicio."
                )

            if (
                asistencia == Reserva.Asistencia.NO_ASISTIO
                and reserva.membresia_id
            ):

                membresia = (
                    Membresia.objects
                    .select_for_update()
                    .get(pk=reserva.membresia_id)
                )

                membresia.devolver_cupo(reserva)

            reserva.asistencia = asistencia

            reserva.fecha_registro_asistencia = (
                timezone.now()
            )

            reserva.registrado_por = request.user

            reserva.save(
                update_fields=[
                    "asistencia",
                    "fecha_registro_asistencia",
                    "registrado_por",
                    "clase_devuelta"
                ]
            )

            if asistencia == Reserva.Asistencia.ASISTIO:
                consumir_credito_por_asistencia(reserva)
            else:
                devolver_credito_por_reserva(reserva)

        return Response(
            ReservaSerializer(reserva).data
        )