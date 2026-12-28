from rest_framework import serializers
from .models import Pago
from .resumen_reembolsos import resumen_reembolsos
from membresias.models import Membresia, Reserva
from .serializers_productos import (
    PagoDetalleSerializer,
    ReembolsoSocioSerializer,
)


class PagoSerializer(serializers.ModelSerializer):
    socio_nombre = serializers.SerializerMethodField()
    asistente_externo = serializers.SerializerMethodField()
    tiene_boleta = serializers.SerializerMethodField()
    tipo_pago_nombre = serializers.CharField(
        source="get_tipo_pago_display",
        read_only=True
    )
    metodo_pago_nombre = serializers.CharField(
        source="get_metodo_pago_display",
        read_only=True
    )
    estado_nombre = serializers.CharField(
        source="get_estado_display",
        read_only=True
    )
    detalles = PagoDetalleSerializer(many=True, read_only=True)
    reembolsos = ReembolsoSocioSerializer(many=True, read_only=True)
    monto_reembolsado_confirmado = serializers.SerializerMethodField()
    estado_reembolso = serializers.SerializerMethodField()

    class Meta:
        model = Pago
        fields = [
            "id",
            "socio",
            "socio_nombre",
            "asistente_externo",
            "detalles",
            "reembolsos",
            "monto_reembolsado_confirmado",
            "estado_reembolso",
            "tipo_pago",
            "tipo_pago_nombre",
            "metodo_pago",
            "metodo_pago_nombre",
            "monto",
            "estado",
            "estado_nombre",
            "motivo_rechazo",
            "fecha_pago",
            "tiene_boleta",
        ]
        read_only_fields = fields

    def get_socio_nombre(self, obj):
        if obj.socio_id is None:
            externo = obj.obtener_asistente_externo()
            if externo:
                return f"{externo.nombre} {externo.apellido}".strip()
            return "Asistente externo"
        nombre = obj.socio.get_full_name()
        return nombre if nombre else obj.socio.username

    def get_asistente_externo(self, obj):
        externo = obj.obtener_asistente_externo()
        if externo is None:
            return None
        return {
            "id": externo.pk,
            "nombre": externo.nombre,
            "apellido": externo.apellido,
            "telefono": externo.telefono,
            "clase": externo.clase_id,
        }

    def get_tiene_boleta(self, obj):
        return obj.estado == "APROBADO" and bool(obj.boleta)

    def get_monto_reembolsado_confirmado(self, obj):
        return resumen_reembolsos(obj)[0]

    def get_estado_reembolso(self, obj):
        return resumen_reembolsos(obj)[2]


class PagoDuenaSerializer(serializers.ModelSerializer):
    nombre_socio = serializers.SerializerMethodField()
    asistente_externo = serializers.SerializerMethodField()
    concepto = serializers.SerializerMethodField()
    objeto_id = serializers.SerializerMethodField()
    tiene_comprobante = serializers.SerializerMethodField()
    tiene_boleta = serializers.SerializerMethodField()
    detalles = PagoDetalleSerializer(many=True, read_only=True)
    monto_reembolsado_confirmado = serializers.SerializerMethodField()
    estado_reembolso = serializers.SerializerMethodField()

    class Meta:
        model = Pago
        fields = [
            "id",
            "nombre_socio",
            "asistente_externo",
            "tipo_pago",
            "concepto",
            "objeto_id",
            "metodo_pago",
            "monto",
            "estado",
            "fecha_pago",
            "tiene_comprobante",
            "tiene_boleta",
            "motivo_rechazo",
            "detalles",
            "monto_reembolsado_confirmado",
            "estado_reembolso",
        ]
        read_only_fields = fields

    def get_monto_reembolsado_confirmado(self, obj):
        return resumen_reembolsos(obj)[0]

    def get_estado_reembolso(self, obj):
        return resumen_reembolsos(obj)[2]

    def get_nombre_socio(self, obj):
        if obj.socio_id is None:
            externo = obj.obtener_asistente_externo()
            if externo:
                return f"{externo.nombre} {externo.apellido}".strip()
            return "Asistente externo"
        nombre = obj.socio.get_full_name().strip()
        return nombre or obj.socio.username

    def get_asistente_externo(self, obj):
        externo = obj.obtener_asistente_externo()
        if externo is None:
            return None
        return {
            "id": externo.pk,
            "nombre": externo.nombre,
            "apellido": externo.apellido,
            "telefono": externo.telefono,
            "clase": externo.clase_id,
        }

    def get_concepto(self, obj):
        if obj.tipo_pago == Pago.TipoPago.MEMBRESIA:
            membresia = Membresia.objects.filter(pago=obj).first()
            if membresia:
                return membresia.nombre_plan_mostrado
            return "Membresía"

        if obj.tipo_pago == Pago.TipoPago.ASISTENTE_EXTERNO:
            externo = obj.obtener_asistente_externo()
            if externo:
                return f"Clase particular - {externo.nombre} {externo.apellido}"
            return "Clase particular - Asistente externo"
        if obj.detalles.exists():
            return ", ".join(
                f"{detalle.cantidad} x {detalle.bebida.nombre}"
                if detalle.bebida_id
                else detalle.get_tipo_display()
                for detalle in obj.detalles.select_related("bebida")
            )
        return "Clase particular"

    def get_objeto_id(self, obj):
        if obj.tipo_pago == Pago.TipoPago.MEMBRESIA:
            membresia = Membresia.objects.filter(pago=obj).first()
            return membresia.id if membresia else None

        externo = obj.obtener_asistente_externo()
        if externo:
            return externo.id
        reserva = Reserva.objects.filter(pago=obj).first()
        return reserva.id if reserva else None

    def get_tiene_comprobante(self, obj):
        return bool(obj.comprobante)
    
    def get_tiene_boleta(self, obj):
        return bool(obj.boleta)
