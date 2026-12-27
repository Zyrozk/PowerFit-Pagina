from rest_framework import serializers
from .models import Pago
from membresias.models import Membresia, Reserva
from .serializers_productos import (
    PagoDetalleSerializer,
    ReembolsoSocioSerializer,
)


class PagoSerializer(serializers.ModelSerializer):
    socio_nombre = serializers.SerializerMethodField()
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
            externo = obj.asistentes_externos.first()
            if externo:
                return f"{externo.nombre} {externo.apellido}".strip()
            return "Asistente externo"
        nombre = obj.socio.get_full_name()
        return nombre if nombre else obj.socio.username

    def get_tiene_boleta(self, obj):
        return obj.estado == "APROBADO" and bool(obj.boleta)

    def get_monto_reembolsado_confirmado(self, obj):
        return sum(
            reembolso.monto
            for reembolso in obj.reembolsos.all()
            if reembolso.estado == "CONFIRMADO"
        )

    def get_estado_reembolso(self, obj):
        reembolsos = list(obj.reembolsos.all())
        monto_confirmado = sum(
            reembolso.monto
            for reembolso in reembolsos
            if reembolso.estado == "CONFIRMADO"
        )
        if monto_confirmado >= obj.monto and monto_confirmado:
            return "TOTAL"
        if monto_confirmado:
            return "PARCIAL"
        if any(reembolso.estado == "PENDIENTE" for reembolso in reembolsos):
            return "PENDIENTE"
        return "SIN_REEMBOLSO"


class PagoDuenaSerializer(serializers.ModelSerializer):
    nombre_socio = serializers.SerializerMethodField()
    concepto = serializers.SerializerMethodField()
    objeto_id = serializers.SerializerMethodField()
    tiene_comprobante = serializers.SerializerMethodField()
    tiene_boleta = serializers.SerializerMethodField()
    detalles = PagoDetalleSerializer(many=True, read_only=True)

    class Meta:
        model = Pago
        fields = [
            "id",
            "nombre_socio",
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
        ]
        read_only_fields = fields

    def get_nombre_socio(self, obj):
        if obj.socio_id is None:
            externo = obj.asistentes_externos.first()
            if externo:
                return f"{externo.nombre} {externo.apellido}".strip()
            return "Asistente externo"
        nombre = obj.socio.get_full_name().strip()
        return nombre or obj.socio.username

    def get_concepto(self, obj):
        if obj.tipo_pago == Pago.TipoPago.MEMBRESIA:
            membresia = Membresia.objects.filter(pago=obj).first()
            if membresia:
                return membresia.nombre_plan_mostrado
            return "Membresía"

        if obj.tipo_pago == Pago.TipoPago.ASISTENTE_EXTERNO:
            externo = obj.asistentes_externos.first()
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

        externo = obj.asistentes_externos.first()
        if externo:
            return externo.id
        reserva = Reserva.objects.filter(pago=obj).first()
        return reserva.id if reserva else None

    def get_tiene_comprobante(self, obj):
        return bool(obj.comprobante)
    
    def get_tiene_boleta(self, obj):
        return bool(obj.boleta)
