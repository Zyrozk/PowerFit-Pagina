from rest_framework import serializers

from .models import AsistenteExterno, Bebida, PagoDetalle, Reembolso


class BebidaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bebida
        fields = ["id", "nombre", "precio_clp", "stock", "activa", "fecha_actualizacion"]


class PagoDetalleSerializer(serializers.ModelSerializer):
    bebida_nombre = serializers.CharField(source="bebida.nombre", read_only=True)

    class Meta:
        model = PagoDetalle
        fields = [
            "id",
            "tipo",
            "bebida",
            "bebida_nombre",
            "clase",
            "reserva",
            "asistente_externo",
            "cantidad",
            "cantidad_entregada",
            "precio_unitario",
            "subtotal",
            "estado_entrega",
        ]


class ReembolsoSocioSerializer(serializers.ModelSerializer):
    producto = serializers.SerializerMethodField()
    alcance = serializers.SerializerMethodField()
    fecha_solicitud = serializers.DateTimeField(
        source="fecha_creacion",
        read_only=True,
    )
    fecha_confirmacion = serializers.SerializerMethodField()

    class Meta:
        model = Reembolso
        fields = [
            "id",
            "producto",
            "cantidad",
            "monto",
            "alcance",
            "estado",
            "fecha_solicitud",
            "fecha_confirmacion",
            "metodo",
            "motivo",
        ]
        read_only_fields = fields

    def get_producto(self, obj):
        if obj.detalle_id:
            if obj.detalle.bebida_id:
                return obj.detalle.bebida.nombre
            if obj.detalle.asistente_externo_id:
                clase = obj.detalle.asistente_externo.clase
                return f"Clase particular - {clase.get_tipo_display()}"
            return obj.detalle.get_tipo_display()
        if obj.credito_id:
            return f"Crédito de clase particular - {obj.credito.get_categoria_display()}"
        return "Producto"

    def get_alcance(self, obj):
        if obj.detalle_id:
            monto_original = obj.detalle.subtotal
        elif obj.credito_id:
            detalle = obj.pago.detalles.filter(
                tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            ).first()
            monto_original = detalle.subtotal if detalle else obj.pago.monto
        else:
            monto_original = obj.pago.monto
        return "TOTAL" if obj.monto >= monto_original else "PARCIAL"

    def get_fecha_confirmacion(self, obj):
        if obj.estado != Reembolso.Estado.CONFIRMADO:
            return None
        return obj.fecha_resolucion


class ReembolsoSerializer(serializers.ModelSerializer):
    tiene_comprobante = serializers.SerializerMethodField()

    class Meta:
        model = Reembolso
        fields = [
            "id",
            "pago",
            "detalle",
            "credito",
            "cantidad",
            "monto",
            "motivo",
            "metodo",
            "tiene_comprobante",
            "duena",
            "resuelto_por",
            "estado",
            "fecha_creacion",
            "fecha_resolucion",
        ]
        read_only_fields = [
            "duena",
            "resuelto_por",
            "estado",
            "fecha_creacion",
            "fecha_resolucion",
        ]

    def get_tiene_comprobante(self, obj):
        return bool(obj.comprobante)


class AsistenteExternoSerializer(serializers.ModelSerializer):
    clase_nombre = serializers.CharField(source="clase.get_tipo_display", read_only=True)
    fecha = serializers.DateField(source="clase.fecha", read_only=True)
    hora_inicio = serializers.TimeField(source="clase.hora_inicio", format="%H:%M", read_only=True)
    hora_fin = serializers.TimeField(source="clase.hora_fin", format="%H:%M", read_only=True)
    estado_pago = serializers.CharField(source="pago.estado", read_only=True)
    monto = serializers.IntegerField(source="pago.monto", read_only=True)
    metodo_pago = serializers.CharField(source="pago.metodo_pago", read_only=True)
    responsable_nombre = serializers.SerializerMethodField()

    class Meta:
        model = AsistenteExterno
        fields = [
            "id",
            "nombre",
            "apellido",
            "telefono",
            "clase",
            "clase_nombre",
            "fecha",
            "hora_inicio",
            "hora_fin",
            "pago",
            "estado_pago",
            "monto",
            "metodo_pago",
            "responsable",
            "responsable_nombre",
            "asistencia",
            "estado_registro",
            "fecha_registro_asistencia",
            "fecha_registro",
        ]
        read_only_fields = fields

    def get_responsable_nombre(self, obj):
        return obj.responsable.get_full_name() or obj.responsable.username
