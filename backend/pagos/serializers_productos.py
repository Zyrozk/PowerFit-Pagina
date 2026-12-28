from django.urls import reverse
from rest_framework import serializers

from .imagenes_bebidas import validar_imagen_bebida

from membresias.models import CreditoClaseParticular, Reserva

from .models import AsistenteExterno, Bebida, Pago, PagoDetalle, Reembolso


class BebidaSerializer(serializers.ModelSerializer):
    imagen_url = serializers.SerializerMethodField()
    imagen = serializers.FileField(write_only=True, required=False, allow_empty_file=False)
    eliminar_imagen = serializers.BooleanField(write_only=True, required=False)
    precio_clp = serializers.IntegerField(min_value=1, max_value=2147483647)

    class Meta:
        model = Bebida
        fields = [
            "id", "nombre", "descripcion", "imagen", "imagen_url", "eliminar_imagen",
            "precio_clp", "stock", "activa", "fecha_actualizacion",
        ]
        read_only_fields = ["id", "imagen_url", "fecha_actualizacion"]

    def get_imagen_url(self, obj):
        if not obj.imagen:
            return None
        url = reverse("bebida-imagen", kwargs={"pk": obj.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def validate_imagen(self, archivo):
        return validar_imagen_bebida(archivo)

    def validate(self, attrs):
        if attrs.get("eliminar_imagen") and "imagen" in attrs:
            raise serializers.ValidationError(
                {"imagen": "Debes elegir entre reemplazar o eliminar la imagen."}
            )
        return attrs

    def create(self, validated_data):
        validated_data.pop("eliminar_imagen", None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if validated_data.pop("eliminar_imagen", False):
            validated_data["imagen"] = ""
        return super().update(instance, validated_data)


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


def _reembolsos_activos(pago):
    return [
        reembolso
        for reembolso in pago.reembolsos.all()
        if reembolso.estado in (
            Reembolso.Estado.PENDIENTE,
            Reembolso.Estado.CONFIRMADO,
        )
    ]


def _monto_disponible_pago(pago):
    monto_reservado = sum(
        reembolso.monto for reembolso in _reembolsos_activos(pago)
    )
    return max(0, pago.monto - monto_reservado)


class CreditoReembolsoDuenaSerializer(serializers.ModelSerializer):
    categoria_nombre = serializers.CharField(
        source="get_categoria_display",
        read_only=True,
    )
    disponible_para_reembolso = serializers.SerializerMethodField()
    monto_maximo_reembolsable = serializers.SerializerMethodField()
    reembolsos_pendientes = serializers.SerializerMethodField()
    reembolsos_confirmados = serializers.SerializerMethodField()

    class Meta:
        model = CreditoClaseParticular
        fields = [
            "id",
            "categoria",
            "categoria_nombre",
            "estado",
            "disponible_para_reembolso",
            "monto_maximo_reembolsable",
            "reembolsos_pendientes",
            "reembolsos_confirmados",
        ]

    def _detalle_clase(self, obj):
        return next(
            (
                detalle
                for detalle in obj.pago.detalles.all()
                if detalle.tipo == PagoDetalle.TipoConcepto.CLASE_PARTICULAR
            ),
            None,
        )

    def _reembolso_valido(self, obj):
        detalle = self._detalle_clase(obj)
        reembolsos = list(obj.reembolsos.all())
        tiene_reembolso_activo = any(
            reembolso.estado in (
                Reembolso.Estado.PENDIENTE,
                Reembolso.Estado.CONFIRMADO,
            )
            for reembolso in reembolsos
        )
        tiene_reserva_activa = any(
            reserva.estado == Reserva.Estado.CONFIRMADA
            and reserva.asistencia in (
                Reserva.Asistencia.PENDIENTE,
                Reserva.Asistencia.ASISTIO,
            )
            for reserva in obj.reservas.all()
        )
        return (
            obj.pago.estado == Pago.EstadoPago.APROBADO
            and obj.estado == CreditoClaseParticular.Estado.VIGENTE
            and not tiene_reserva_activa
            and not tiene_reembolso_activo
            and detalle is not None
            and detalle.subtotal > 0
            and _monto_disponible_pago(obj.pago) >= detalle.subtotal
        )

    def get_disponible_para_reembolso(self, obj):
        return self._reembolso_valido(obj)

    def get_monto_maximo_reembolsable(self, obj):
        if not self._reembolso_valido(obj):
            return 0
        return self._detalle_clase(obj).subtotal

    def _serializar_reembolsos(self, obj, estado):
        reembolsos = [
            reembolso
            for reembolso in obj.reembolsos.all()
            if reembolso.estado == estado
        ]
        return ReembolsoSerializer(reembolsos, many=True).data

    def get_reembolsos_pendientes(self, obj):
        return self._serializar_reembolsos(obj, Reembolso.Estado.PENDIENTE)

    def get_reembolsos_confirmados(self, obj):
        return self._serializar_reembolsos(obj, Reembolso.Estado.CONFIRMADO)


class PagoDetalleDuenaSerializer(PagoDetalleSerializer):
    cantidad_comprada = serializers.IntegerField(source="cantidad", read_only=True)
    cantidad_reembolsada = serializers.SerializerMethodField()
    cantidad_reembolso_pendiente = serializers.SerializerMethodField()
    cantidad_reembolsable = serializers.SerializerMethodField()
    precio_unitario_historico = serializers.IntegerField(
        source="precio_unitario",
        read_only=True,
    )
    monto_maximo_reembolsable = serializers.SerializerMethodField()
    elegible_reembolso = serializers.SerializerMethodField()
    reembolsos_pendientes = serializers.SerializerMethodField()
    reembolsos_confirmados = serializers.SerializerMethodField()
    credito_clase_particular = serializers.SerializerMethodField()

    class Meta(PagoDetalleSerializer.Meta):
        fields = PagoDetalleSerializer.Meta.fields + [
            "cantidad_comprada",
            "cantidad_reembolsada",
            "cantidad_reembolso_pendiente",
            "cantidad_reembolsable",
            "precio_unitario_historico",
            "monto_maximo_reembolsable",
            "elegible_reembolso",
            "reembolsos_pendientes",
            "reembolsos_confirmados",
            "credito_clase_particular",
        ]

    def _reembolsos(self, obj, estado):
        return [
            reembolso
            for reembolso in obj.reembolsos.all()
            if reembolso.estado == estado
        ]

    def _elegibilidad_y_monto(self, obj):
        if obj.pago.estado != Pago.EstadoPago.APROBADO:
            return 0

        reembolsos_activos = _reembolsos_activos(obj.pago)
        if obj.tipo == PagoDetalle.TipoConcepto.BEBIDA:
            if (
                obj.estado_entrega != "PENDIENTE_ENTREGA"
                or self._reembolsos(obj, Reembolso.Estado.PENDIENTE)
            ):
                return 0
            cantidades_reservadas = sum(
                reembolso.cantidad
                for reembolso in self._reembolsos(obj, Reembolso.Estado.CONFIRMADO)
            )
            unidades_disponibles = max(
                0,
                obj.cantidad - obj.cantidad_entregada - cantidades_reservadas,
            )
            monto_candidato = unidades_disponibles * obj.precio_unitario
        elif (
            obj.tipo == PagoDetalle.TipoConcepto.CLASE_PARTICULAR
            and obj.asistente_externo_id
        ):
            if (
                obj.estado_entrega != "NO_APLICA"
                or any(
                    reembolso.detalle_id == obj.pk
                    for reembolso in reembolsos_activos
                )
                or obj.asistente_externo.asistencia
                == AsistenteExterno.Asistencia.ASISTIO
                or obj.asistente_externo.estado_registro
                != AsistenteExterno.EstadoRegistro.ACTIVO
            ):
                return 0
            monto_candidato = obj.subtotal
        else:
            return 0

        monto_disponible = _monto_disponible_pago(obj.pago)
        return min(monto_candidato, monto_disponible)

    def get_cantidad_reembolsada(self, obj):
        return sum(
            reembolso.cantidad
            for reembolso in self._reembolsos(obj, Reembolso.Estado.CONFIRMADO)
        )

    def get_cantidad_reembolso_pendiente(self, obj):
        return sum(
            reembolso.cantidad
            for reembolso in self._reembolsos(obj, Reembolso.Estado.PENDIENTE)
        )

    def get_cantidad_reembolsable(self, obj):
        if obj.precio_unitario <= 0:
            return 0
        return self._elegibilidad_y_monto(obj) // obj.precio_unitario

    def get_monto_maximo_reembolsable(self, obj):
        return self._elegibilidad_y_monto(obj)

    def get_elegible_reembolso(self, obj):
        return self._elegibilidad_y_monto(obj) > 0

    def get_reembolsos_pendientes(self, obj):
        return ReembolsoSerializer(
            self._reembolsos(obj, Reembolso.Estado.PENDIENTE),
            many=True,
        ).data

    def get_reembolsos_confirmados(self, obj):
        return ReembolsoSerializer(
            self._reembolsos(obj, Reembolso.Estado.CONFIRMADO),
            many=True,
        ).data

    def get_credito_clase_particular(self, obj):
        if obj.tipo != PagoDetalle.TipoConcepto.CLASE_PARTICULAR:
            return None
        try:
            credito = obj.pago.credito_clase_particular
        except CreditoClaseParticular.DoesNotExist:
            return None
        return CreditoReembolsoDuenaSerializer(credito).data


class BebidaPendienteEntregaSerializer(serializers.ModelSerializer):
    detalle_id = serializers.IntegerField(source="pk", read_only=True)
    producto = serializers.CharField(source="bebida.nombre", read_only=True)
    bebida_id = serializers.IntegerField(read_only=True)
    cantidad_pendiente = serializers.IntegerField(read_only=True)
    estado_pago = serializers.CharField(source="pago.estado", read_only=True)
    estado_entrega = serializers.CharField(read_only=True)
    cliente = serializers.SerializerMethodField()
    clase_id = serializers.SerializerMethodField()
    clase_nombre = serializers.SerializerMethodField()

    class Meta:
        model = PagoDetalle
        fields = [
            "detalle_id",
            "bebida_id",
            "producto",
            "cantidad_pendiente",
            "cliente",
            "clase_id",
            "clase_nombre",
            "estado_pago",
            "estado_entrega",
        ]

    def get_cliente(self, obj):
        if obj.asistente_externo_id:
            externo = obj.asistente_externo
            return {
                "tipo": "ASISTENTE_EXTERNO",
                "id": externo.pk,
                "nombre": f"{externo.nombre} {externo.apellido}".strip(),
                "telefono": externo.telefono,
            }
        socio = obj.pago.socio
        if socio is None:
            return None
        return {
            "tipo": "SOCIO",
            "id": socio.pk,
            "nombre": socio.get_full_name() or socio.username,
        }

    def _clase(self, obj):
        if obj.asistente_externo_id:
            return obj.asistente_externo.clase
        if obj.reserva_id:
            return obj.reserva.clase
        if obj.clase_id:
            return obj.clase
        return None

    def get_clase_id(self, obj):
        clase = self._clase(obj)
        return clase.pk if clase else None

    def get_clase_nombre(self, obj):
        clase = self._clase(obj)
        return clase.get_tipo_display() if clase else None


class AsistenteExternoSerializer(serializers.ModelSerializer):
    clase_nombre = serializers.CharField(source="clase.get_tipo_display", read_only=True)
    fecha = serializers.DateField(source="clase.fecha", read_only=True)
    hora_inicio = serializers.TimeField(source="clase.hora_inicio", format="%H:%M", read_only=True)
    hora_fin = serializers.TimeField(source="clase.hora_fin", format="%H:%M", read_only=True)
    estado_pago = serializers.CharField(source="pago.estado", read_only=True)
    monto = serializers.IntegerField(source="pago.monto", read_only=True)
    metodo_pago = serializers.CharField(source="pago.metodo_pago", read_only=True)
    responsable_nombre = serializers.SerializerMethodField()
    pendiente_regularizacion_administrativa = serializers.SerializerMethodField()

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
            "pendiente_regularizacion_administrativa",
            "fecha_registro_asistencia",
            "fecha_registro",
        ]
        read_only_fields = fields

    def get_responsable_nombre(self, obj):
        return obj.responsable.get_full_name() or obj.responsable.username

    def get_pendiente_regularizacion_administrativa(self, obj):
        return (
            obj.asistencia == AsistenteExterno.Asistencia.ASISTIO
            and obj.pago.estado == Pago.EstadoPago.RECHAZADO
            and not Pago.objects.filter(
                tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
                estado=Pago.EstadoPago.APROBADO,
                detalles__asistente_externo=obj,
                detalles__tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            ).exists()
        )
