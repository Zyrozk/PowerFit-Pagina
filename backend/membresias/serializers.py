from rest_framework import serializers

from .models import (
    Membresia,
    Reserva,
    PlanMembresia,
    ConfiguracionPrecio
)
from clases.models import Clase, TipoClase


class PlanMembresiaSerializer(serializers.ModelSerializer):
    clases_totales = serializers.IntegerField(read_only=True)

    class Meta:
        model = PlanMembresia

        fields = [
            "id",
            "codigo",
            "nombre",
            "precio_clp",
            "clases",
            "duracion_meses",
            "clases_totales",
            "categoria",
            "fecha_creacion",
            "fecha_actualizacion"
        ]

        read_only_fields = [
            "id",
            "codigo",
            "fecha_creacion",
            "fecha_actualizacion"
        ]

    def validate_nombre(self, value):
        nombre = value.strip()

        if not any(c.isalpha() for c in nombre):
            raise serializers.ValidationError(
                "Debes ingresar un nombre de membresía válido."
            )

        if len(nombre) > 100:
            raise serializers.ValidationError(
                "El nombre no puede superar los 100 caracteres."
            )

        return nombre

    def validate_precio_clp(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "El precio debe ser mayor a $0."
            )

        return value

    def validate_clases(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "La membresía debe incluir al menos una clase."
            )

        return value

    def validate(self, attrs):
        duracion = attrs.get("duracion_meses", getattr(self.instance, "duracion_meses", 1))
        clases = attrs.get("clases", getattr(self.instance, "clases", 0))
        if not 1 <= duracion <= 120:
            raise serializers.ValidationError({"duracion_meses": "Indica entre 1 y 120 meses."})
        if clases * duracion > 32767:
            raise serializers.ValidationError({"clases": "El total del plan no puede superar 32767 clases."})
        categoria = attrs.get(
            "categoria",
            getattr(self.instance, "categoria", None)
        )

        if (
            self.instance is not None
            and categoria != self.instance.categoria
        ):
            raise serializers.ValidationError({
                "categoria": (
                    "No se puede modificar la categoría "
                    "de un plan existente."
                )
            })
        nombre = attrs.get(
            "nombre",
            getattr(self.instance, "nombre", None)
        )

        if nombre:
            planes = PlanMembresia.objects.filter(
                nombre__iexact=nombre
            )

            if self.instance:
                planes = planes.exclude(
                    pk=self.instance.pk
                )

            if planes.exists():
                raise serializers.ValidationError({
                    "nombre": (
                        "Ya existe una membresía con ese nombre."
                    )
                })

        return attrs


class ConfiguracionPrecioSerializer(serializers.ModelSerializer):

    class Meta:
        model = ConfiguracionPrecio

        fields = [
            "id",
            "clave",
            "precio_clp",
            "fecha_actualizacion"
        ]

        read_only_fields = [
            "id",
            "clave",
            "fecha_actualizacion"
        ]

    def validate_precio_clp(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "El precio debe ser mayor a $0."
            )

        return value


class MembresiaSerializer(serializers.ModelSerializer):
    clases_restantes = serializers.IntegerField(source="saldo_actual", read_only=True)
    clases_por_mes = serializers.IntegerField(source="cupo_mensual", read_only=True)
    fin_periodo_actual = serializers.DateField(read_only=True)
    proxima_renovacion = serializers.DateField(read_only=True)

    vigente = serializers.BooleanField(
        read_only=True
    )

    nombre_socio = serializers.SerializerMethodField()

    nombre_plan = serializers.CharField(
        source="nombre_plan_mostrado",
        read_only=True
    )

    class Meta:
        model = Membresia

        fields = [
            "id",
            "socio",
            "nombre_socio",
            "pago",
            "plan",
            "nombre_plan",
            "categoria",
            "estado",
            "clases_totales",
            "clases_restantes",
            "clases_por_mes",
            "duracion_meses",
            "fin_periodo_actual",
            "proxima_renovacion",
            "fecha_solicitud",
            "fecha_aprobacion",
            "fecha_vencimiento",
            "vigente"
        ]

        read_only_fields = fields

    def get_nombre_socio(self, obj):
        socio = obj.socio

        nombre = socio.get_full_name().strip()

        if nombre:
            return nombre

        return socio.username


class ReservaSerializer(serializers.ModelSerializer):

    nombre_socio = serializers.SerializerMethodField()

    nombre_clase = serializers.SerializerMethodField()

    categoria = serializers.CharField(
    source="clase.categoria",
    read_only=True
    )

    fecha_clase = serializers.DateField(
        source="clase.fecha",
        read_only=True
    )

    hora_inicio = serializers.TimeField(
        source="clase.hora_inicio",
        format="%H:%M",
        read_only=True
    )

    hora_fin = serializers.TimeField(
        source="clase.hora_fin",
        format="%H:%M",
        read_only=True
    )

    coach_id = serializers.IntegerField(
        source="clase.coach_id",
        read_only=True
    )

    coach_nombre = serializers.SerializerMethodField()

    clases_restantes = serializers.IntegerField(
        source="membresia.saldo_actual",
        read_only=True,
        allow_null=True
    )

    class Meta:
        model = Reserva

        fields = [
            "id",
            "socio",
            "nombre_socio",
            "clase",
            "membresia",
            "pago",
            "estado",
            "fecha_creacion",
            "asistencia",
            "fecha_registro_asistencia",
            "registrado_por",
            "clase_devuelta",
            "credito_particular",
            "fecha_cancelacion_socio",
            "nombre_clase",
            "categoria",
            "fecha_clase",
            "hora_inicio",
            "hora_fin",
            "coach_id",
            "coach_nombre",
            "clases_restantes"
        ]

        read_only_fields = fields

    def get_nombre_socio(self, obj):
        socio = obj.socio

        nombre = socio.get_full_name().strip()

        if nombre:
            return nombre

        return socio.username

    def get_nombre_clase(self, obj):
        if not hasattr(self, "_nombres_tipos"):
            self._nombres_tipos = dict(
                TipoClase.objects.values_list("codigo", "nombre")
            )

        codigo = obj.clase.tipo

        return self._nombres_tipos.get(
            codigo,
            dict(Clase.Tipo.choices).get(codigo, codigo)
        )

    def get_coach_nombre(self, obj):
        coach = obj.clase.coach

        nombre = coach.get_full_name().strip()

        if nombre:
            return nombre

        return coach.username