import json
from pathlib import Path

from django.db import transaction
from rest_framework.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from .models import Bebida, Pago, PagoDetalle


METODOS_PAGO_NUEVOS = frozenset(
    (
        Pago.MetodoPago.EFECTIVO_TARJETA,
        Pago.MetodoPago.TRANSFERENCIA,
        Pago.MetodoPago.EFECTIVO,
        Pago.MetodoPago.TARJETA,
    )
)


def normalizar_metodo_pago_nuevo(metodo):
    return metodo if isinstance(metodo, str) else None


class PreciosActualizadosError(ValidationError):
    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


def _parsear_precio_esperado(valor, campo):
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, str))
        or not str(valor).isascii()
        or not str(valor).isdigit()
        or len(str(valor)) > 10
        or int(valor) <= 0
    ):
        raise ValidationError({campo: "Debe ser un importe entero mayor a cero."})
    return int(valor)


def parsear_bebidas(valor):
    if isinstance(valor, str):
        try:
            valor = json.loads(valor)
        except json.JSONDecodeError:
            raise ValidationError({"bebidas": "Debe contener una lista JSON válida."})
    if valor in (None, ""):
        return []
    if not isinstance(valor, list):
        raise ValidationError({"bebidas": "Debe ser una lista de productos."})

    cantidades = {}
    for item in valor:
        if not isinstance(item, dict):
            raise ValidationError({"bebidas": "Cada producto debe ser un objeto."})
        bebida_id = item.get("bebida_id")
        cantidad = item.get("cantidad")
        if (
            isinstance(bebida_id, bool)
            or not isinstance(bebida_id, int)
            or bebida_id < 1
        ):
            raise ValidationError({"bebida_id": "Indica un identificador válido."})
        if (
            isinstance(cantidad, bool)
            or not isinstance(cantidad, int)
            or cantidad < 1
        ):
            raise ValidationError({"cantidad": "Debe ser un entero mayor a cero."})
        tiene_precio = (
            "precio_unitario_esperado" in item
            and item["precio_unitario_esperado"] not in (None, "")
        )
        precio_esperado = (
            _parsear_precio_esperado(
                item["precio_unitario_esperado"],
                "precio_unitario_esperado",
            )
            if tiene_precio
            else None
        )
        if bebida_id not in cantidades:
            cantidades[bebida_id] = {
                "cantidad": cantidad,
                "precio_esperado": precio_esperado,
                "precio_completo": tiene_precio,
            }
            continue

        existente = cantidades[bebida_id]
        if (
            tiene_precio
            and existente["precio_completo"]
            and precio_esperado != existente["precio_esperado"]
        ):
            raise ValidationError({
                "bebidas": "Una bebida no puede tener precios esperados distintos."
            })
        existente["cantidad"] += cantidad
        existente["precio_completo"] = (
            existente["precio_completo"] and tiene_precio
        )

    resultado = []
    for bebida_id, datos in sorted(cantidades.items()):
        linea = {"bebida_id": bebida_id, "cantidad": datos["cantidad"]}
        if datos["precio_completo"]:
            linea["precio_unitario_esperado"] = datos["precio_esperado"]
        resultado.append(linea)
    return resultado


@transaction.atomic
def validar_importes_compra(
    lineas,
    total_esperado=None,
    *,
    precio_particular=None,
    precio_particular_esperado=None,
    requerir_precio_particular=False,
):
    lineas = parsear_bebidas(lineas)
    bebidas = {
        bebida.pk: bebida
        for bebida in Bebida.objects.select_for_update()
        .filter(pk__in=[linea["bebida_id"] for linea in lineas])
        .order_by("pk")
    }
    if len(bebidas) != len(lineas):
        raise ValidationError({"bebida_id": "No se encontró una de las bebidas."})

    precios_bebidas = []
    precios_coinciden = True
    for linea in lineas:
        bebida = bebidas[linea["bebida_id"]]
        cantidad = linea["cantidad"]
        if not bebida.activa:
            raise ValidationError({"bebida": f"{bebida.nombre} está inactiva."})
        if cantidad > bebida.stock:
            raise ValidationError({"stock": f"Stock insuficiente para {bebida.nombre}."})
        if "precio_unitario_esperado" not in linea:
            raise ValidationError({
                "bebidas": (
                    "Cada bebida requiere precio_unitario_esperado para confirmar "
                    "el precio."
                )
            })
        precio_informado = linea["precio_unitario_esperado"]
        precios_coinciden = precios_coinciden and (
            precio_informado == bebida.precio_clp
        )
        precios_bebidas.append({
            "bebida_id": bebida.pk,
            "nombre": bebida.nombre,
            "cantidad": cantidad,
            "precio_unitario": bebida.precio_clp,
            "subtotal": cantidad * bebida.precio_clp,
        })

    precio_particular_informado = None
    if precio_particular is not None:
        if precio_particular_esperado in (None, ""):
            if requerir_precio_particular:
                raise ValidationError({
                    "precio_esperado": (
                        "Es obligatorio confirmar el precio vigente de la clase."
                    )
                })
        else:
            precio_particular_informado = _parsear_precio_esperado(
                precio_particular_esperado,
                "precio_esperado",
            )
            precios_coinciden = precios_coinciden and (
                precio_particular_informado == precio_particular
            )

    total_actual = sum(item["subtotal"] for item in precios_bebidas)
    if precio_particular is not None:
        total_actual += precio_particular

    total_informado = None
    if total_esperado not in (None, ""):
        total_informado = _parsear_precio_esperado(
            total_esperado,
            "total_esperado",
        )
    elif lineas:
        raise ValidationError({
            "total_esperado": "Es obligatorio confirmar el total de la compra."
        })

    if total_informado is not None:
        precios_coinciden = precios_coinciden and total_informado == total_actual

    if not precios_coinciden:
        raise PreciosActualizadosError({
            "codigo": "PRECIOS_ACTUALIZADOS",
            "mensaje": (
                "Uno o más precios cambiaron. Revisa los importes actualizados "
                "antes de confirmar."
            ),
            "precios_actualizados": {
                "precio_particular": precio_particular,
                "bebidas": precios_bebidas,
                "total_esperado": total_actual,
            },
        })

    return total_actual


def validar_comprobante_transferencia(archivo):
    if archivo is None:
        raise ValidationError({"comprobante": "Adjunta el comprobante de transferencia."})
    if archivo.size > 10 * 1024 * 1024:
        raise ValidationError({"comprobante": "El archivo no puede superar los 10 MB."})
    try:
        archivo.seek(0)
        with Image.open(archivo) as imagen:
            formato = imagen.format
            imagen.verify()
        if formato not in ("JPEG", "PNG", "WEBP"):
            raise ValidationError({"comprobante": "Solo se permiten imágenes JPG, PNG o WEBP."})
        archivo.seek(0)
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValidationError({"comprobante": "El archivo no es una imagen válida."})
    return archivo


def validar_comprobante_reembolso(archivo):
    if archivo.size > 10 * 1024 * 1024:
        raise ValidationError({"comprobante": "El archivo no puede superar los 10 MB."})
    extension = Path(archivo.name).suffix.lower()
    archivo.seek(0)
    if extension == ".pdf":
        if archivo.read(5) != b"%PDF-":
            raise ValidationError({"comprobante": "El archivo no parece ser un PDF válido."})
    elif extension in (".jpg", ".jpeg", ".png", ".webp"):
        try:
            with Image.open(archivo) as imagen:
                formato = imagen.format
                imagen.verify()
            if formato not in ("JPEG", "PNG", "WEBP"):
                raise ValidationError({"comprobante": "El formato de imagen no es válido."})
        except (UnidentifiedImageError, OSError, ValueError):
            raise ValidationError({"comprobante": "La imagen no es válida."})
    else:
        raise ValidationError({"comprobante": "Solo se permiten imágenes o PDF."})
    archivo.seek(0)
    return archivo


@transaction.atomic
def agregar_bebidas_al_pago(
    pago,
    lineas,
    asistente_externo=None,
    clase=None,
):
    lineas = parsear_bebidas(lineas)
    bebidas = {
        bebida.pk: bebida
        for bebida in Bebida.objects.select_for_update()
        .filter(pk__in=[linea["bebida_id"] for linea in lineas])
        .order_by("pk")
    }
    if len(bebidas) != len(lineas):
        raise ValidationError({"bebida_id": "No se encontró una de las bebidas."})

    total = 0
    for linea in lineas:
        bebida = bebidas[linea["bebida_id"]]
        cantidad = linea["cantidad"]
        if not bebida.activa:
            raise ValidationError({"bebida": f"{bebida.nombre} está inactiva."})
        if cantidad > bebida.stock:
            raise ValidationError({"stock": f"Stock insuficiente para {bebida.nombre}."})
        subtotal = cantidad * bebida.precio_clp
        PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=bebida,
            clase=clase,
            asistente_externo=asistente_externo,
            cantidad=cantidad,
            precio_unitario=bebida.precio_clp,
            subtotal=subtotal,
            estado_entrega="PENDIENTE_PAGO",
        )
        bebida.stock -= cantidad
        bebida.save(update_fields=["stock", "fecha_actualizacion"])
        total += subtotal
    return total


@transaction.atomic
def cambiar_estado_pago_producto(pago, decision, motivo=""):
    from membresias.models import Reserva
    from membresias.servicios_creditos import crear_credito_si_corresponde
    from .models import AsistenteExterno, Pago

    detalles = list(
        PagoDetalle.objects.select_for_update(of=("self",))
        .filter(pago=pago)
        .select_related("bebida", "reserva")
        .order_by("pk")
    )
    if decision == "APROBAR":
        pago.estado = Pago.EstadoPago.APROBADO
        pago.motivo_rechazo = ""
        for detalle in detalles:
            if detalle.tipo == PagoDetalle.TipoConcepto.BEBIDA:
                detalle.estado_entrega = "PENDIENTE_ENTREGA"
                detalle.save(update_fields=["estado_entrega"])
            if detalle.reserva_id and detalle.reserva.estado == Reserva.Estado.CANCELADA:
                crear_credito_si_corresponde(pago, detalle.reserva)
        if pago.tipo_pago == Pago.TipoPago.CLASE_PARTICULAR:
            reserva = Reserva.objects.filter(pago=pago).first()
            if reserva and (
                reserva.estado == Reserva.Estado.CANCELADA
                or reserva.asistencia == Reserva.Asistencia.NO_ASISTIO
            ):
                crear_credito_si_corresponde(pago, reserva)
    elif decision == "RECHAZAR":
        pago.estado = Pago.EstadoPago.RECHAZADO
        pago.motivo_rechazo = motivo
        for detalle in detalles:
            if (
                detalle.tipo == PagoDetalle.TipoConcepto.BEBIDA
                and detalle.estado_entrega == "PENDIENTE_PAGO"
            ):
                bebida = Bebida.objects.select_for_update().get(
                    pk=detalle.bebida_id,
                )
                bebida.stock += detalle.cantidad
                bebida.save(update_fields=["stock", "fecha_actualizacion"])
                detalle.estado_entrega = "ANULADA"
                detalle.save(update_fields=["estado_entrega"])
        if pago.tipo_pago == Pago.TipoPago.ASISTENTE_EXTERNO:
            AsistenteExterno.objects.filter(
                pago=pago,
            ).exclude(
                asistencia=AsistenteExterno.Asistencia.ASISTIO,
            ).update(
                estado_registro=AsistenteExterno.EstadoRegistro.CANCELADO,
            )
    pago.save(update_fields=["estado", "motivo_rechazo", "boleta"])
    return pago
