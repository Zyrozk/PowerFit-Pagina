from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import (
    Clase,
    TipoClase,
    HorarioClase,
    CategoriaClase,
)

from membresias.servicios_precios import (
    obtener_precios_particulares,
)


class ClaseSerializer(serializers.ModelSerializer):
    tipo = serializers.CharField(max_length=50)
    coach_nombre = serializers.SerializerMethodField()
    cupos_ocupados = serializers.SerializerMethodField()
    cupos_disponibles = serializers.SerializerMethodField()
    tipo_nombre = serializers.SerializerMethodField()

    categoria = serializers.SerializerMethodField()

    precio_particular = serializers.SerializerMethodField()

    class Meta:
        model = Clase
        fields = [
            "id",
            "tipo",
            "tipo_nombre",
            "categoria",
            "precio_particular",
            "fecha",
            "hora_inicio",
            "hora_fin",
            "coach",
            "coach_nombre",
            "cupos",
            "cupos_ocupados",
            "cupos_disponibles",
            "descripcion",
            "activa"
        ]
        read_only_fields = [
            "id",
            "coach_nombre",
            "tipo_nombre",
            "categoria",
            "precio_particular",
            "cupos_ocupados",
            "cupos_disponibles"
        ]

    def get_categoria(self, obj):

        if not hasattr(self, "_categorias_tipos"):

            self._categorias_tipos = dict(
                TipoClase.objects.values_list(
                    "codigo",
                    "categoria"
                )
            )

        categoria = self._categorias_tipos.get(
            obj.tipo
        )

        if categoria is not None:
            return categoria

        if obj.tipo == "MUSCULACION":
            return CategoriaClase.MUSCULACION

        return CategoriaClase.DIRIGIDA


    def get_precio_particular(self, obj):

        if not hasattr(self, "_precios_particulares"):

            self._precios_particulares = (
                obtener_precios_particulares()
            )

        categoria = self.get_categoria(obj)

        return self._precios_particulares[categoria]
        
    def get_tipo_nombre(self, obj):
        if not hasattr(self, "_nombres_tipos"):
            self._nombres_tipos = dict(
                TipoClase.objects.values_list("codigo", "nombre")
            )

        return self._nombres_tipos.get(
            obj.tipo,
            dict(Clase.Tipo.choices).get(obj.tipo, obj.tipo)
        )

    def get_cupos_disponibles(self, obj):
        ocupados = self.get_cupos_ocupados(obj)

        if ocupados is None:
            ocupados = obj.reservas.filter(
                estado__in=["CONFIRMADA", "PENDIENTE"]
            ).count()

        return max(0, obj.cupos - ocupados)

    def get_cupos_ocupados(self, obj):
        reservas = getattr(obj, "reservas_ocupadas", None)
        externos = getattr(obj, "externos_ocupados", None)
        if reservas is not None and externos is not None:
            return reservas + externos
        from pagos.models import AsistenteExterno, Pago
        return (
            obj.reservas.filter(
                estado__in=["CONFIRMADA", "PENDIENTE"]
            ).count()
            + AsistenteExterno.objects.filter(
                clase=obj,
                pago__estado__in=[
                    Pago.EstadoPago.PENDIENTE,
                    Pago.EstadoPago.APROBADO,
                ],
                estado_registro=AsistenteExterno.EstadoRegistro.ACTIVO,
            ).count()
        )

    def get_coach_nombre(self, obj):
        return obj.coach.get_full_name() or obj.coach.username

    def validate_tipo(self, value):
        tipo = TipoClase.objects.filter(
            codigo=value
        ).first()

        if not tipo:
            raise serializers.ValidationError(
                "El tipo de clase seleccionado no existe."
            )

        if not tipo.activa:
            if not self.instance or self.instance.tipo != value:
                raise serializers.ValidationError(
                    "Este tipo de clase está desactivado."
                )

        return value

    def validate_cupos(self, value):
        if not 1 <= value <= 32767:
            raise serializers.ValidationError(
                "Los cupos deben estar entre 1 y 32767."
            )

        return value

    def validate(self, attrs):
        instancia = self.instance

        tipo_codigo = attrs.get(
            "tipo",
            getattr(instancia, "tipo", None)
        )

        fecha = attrs.get(
            "fecha",
            getattr(instancia, "fecha", None)
        )

        inicio = attrs.get(
            "hora_inicio",
            getattr(instancia, "hora_inicio", None)
        )

        fin = attrs.get(
            "hora_fin",
            getattr(instancia, "hora_fin", None)
        )

        coach = attrs.get(
            "coach",
            getattr(instancia, "coach", None)
        )

        activa = attrs.get(
            "activa",
            getattr(instancia, "activa", True)
        )

        if inicio and fin and fin <= inicio:
            raise serializers.ValidationError({
                "hora_fin": "La hora de término debe ser posterior al inicio."
            })

        if coach and coach.rol != "COACH":
            raise serializers.ValidationError({
                "coach": "Debe seleccionar un usuario COACH."
            })

        if coach and not coach.is_active:
            if instancia is None or activa or "coach" in attrs:
                raise serializers.ValidationError({
                    "coach": (
                        "El coach seleccionado está desactivado. "
                        "Debe seleccionar un coach activo."
                    )
                })

        tipo = TipoClase.objects.filter(
            codigo=tipo_codigo
        ).first()

        if not tipo:
            raise serializers.ValidationError({
                "tipo": "El tipo de clase seleccionado no existe."
            })

        cambio_tipo = (
            instancia is None
            or instancia.tipo != tipo_codigo
        )

        if cambio_tipo and not tipo.activa:
            raise serializers.ValidationError({
                "tipo": "Este tipo de clase está desactivado."
            })

        cambio_horario = (
            instancia is None
            or instancia.hora_inicio != inicio
            or instancia.hora_fin != fin
        )

        reactivacion = (
            instancia is not None
            and not instancia.activa
            and activa
        )

        if inicio and fin and (cambio_horario or reactivacion):
            horario = HorarioClase.objects.filter(
                hora_inicio=inicio,
                hora_fin=fin
            ).first()

            if not horario:
                raise serializers.ValidationError({
                    "hora_inicio": "El horario seleccionado no está registrado."
                })

            if not horario.activo:
                raise serializers.ValidationError({
                    "hora_inicio": "Este horario está desactivado."
                })

        if fecha and inicio and fin and activa:
            superpuestas = Clase.objects.filter(
                fecha=fecha,
                activa=True,
                hora_inicio__lt=fin,
                hora_fin__gt=inicio
            )

            if instancia:
                superpuestas = superpuestas.exclude(
                    pk=instancia.pk
                )

            if superpuestas.exists():
                raise serializers.ValidationError({
                    "hora_inicio": (
                        "Ya existe una clase programada en este horario."
                    )
                })

        if instancia is None and "cupos" not in attrs:
            if tipo.cupos_predeterminados is None:
                raise serializers.ValidationError({
                    "cupos": "Debes configurar los cupos de esta clase."
                })
            attrs["cupos"] = self.validate_cupos(tipo.cupos_predeterminados)

        return attrs

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict")
                else error.messages
            )

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict")
                else error.messages
            )


class TipoClaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoClase
        fields = [
            "id",
            "codigo",
            "nombre",
            "categoria",
            "cupos_predeterminados",
            "activa"
        ]

        read_only_fields = [
            "id",
            "codigo",
            "categoria"
        ]

    def validate_nombre(self, value):
        nombre = value.strip()

        if not any(c.isalpha() for c in nombre):
            raise serializers.ValidationError(
                "Debes ingresar un nombre de clase válido."
            )

        duplicado = TipoClase.objects.filter(
            nombre__iexact=nombre
        )

        if self.instance:
            duplicado = duplicado.exclude(
                pk=self.instance.pk
            )

        if duplicado.exists():
            raise serializers.ValidationError(
                "Ya existe un tipo de clase con ese nombre."
            )

        return nombre

    def validate_cupos_predeterminados(self, value):
        if value is not None and not 1 <= value <= 32767:
            raise serializers.ValidationError(
                "Los cupos deben estar entre 1 y 32767."
            )

        return value

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict")
                else error.messages
            )

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict")
                else error.messages
            )


class HorarioClaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = HorarioClase
        fields = [
            "id",
            "hora_inicio",
            "hora_fin",
            "activo"
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        inicio = attrs.get(
            "hora_inicio",
            getattr(self.instance, "hora_inicio", None)
        )

        fin = attrs.get(
            "hora_fin",
            getattr(self.instance, "hora_fin", None)
        )

        if inicio and fin:
            if fin <= inicio:
                raise serializers.ValidationError({
                    "hora_fin": (
                        "La hora de término debe ser posterior al inicio."
                    )
                })

            superpuestos = HorarioClase.objects.filter(
                hora_inicio__lt=fin,
                hora_fin__gt=inicio
            )

            if self.instance:
                superpuestos = superpuestos.exclude(
                    pk=self.instance.pk
                )

            if superpuestos.exists():
                raise serializers.ValidationError({
                    "hora_inicio": (
                        "Este horario se superpone con otro existente."
                    )
                })

        return attrs

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict")
                else error.messages
            )

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                error.message_dict if hasattr(error, "message_dict")
                else error.messages
            )