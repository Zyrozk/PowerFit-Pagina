from decimal import Decimal

from rest_framework import serializers
from django.contrib.auth.password_validation import validate_password
from clases.models import TipoClase

from .models import Usuario, RegistroFacial, RegistroIMC, FichaSalud

from .validadores import (
    ValidacionesUsuarioMixin,
    validar_telefono,
    validar_nombre,
    validar_correo,
)


class UsuarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Usuario

        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "rol",
            "reconocimiento_facial_habilitado",
        ]

        read_only_fields = fields


class MiPerfilSerializer(
    ValidacionesUsuarioMixin,
    serializers.ModelSerializer
):
    foto_perfil = serializers.ImageField(
        required=False,
        allow_null=True
    )

    class Meta:
        model = Usuario

        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "telefono",
            "foto_perfil",
            "rol",
            "reconocimiento_facial_habilitado",
        ]

        read_only_fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "rol",
            "reconocimiento_facial_habilitado",
        ]

        extra_kwargs = {
            "email": {
                "allow_blank": False,
            },
            "telefono": {
                "allow_blank": False,
                "allow_null": False,
                "trim_whitespace": False,
            },
        }

    def validate_email(self, value):
        return validar_correo(value, self.instance)

    def validate_foto_perfil(self, value):
        if value is None:
            raise serializers.ValidationError(
                "Debes seleccionar una fotografía."
            )

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError(
                "La fotografía no puede superar los 10 MB."
            )

        from PIL import Image, UnidentifiedImageError

        try:
            value.seek(0)

            with Image.open(value) as imagen:
                formato = imagen.format
                imagen.verify()

            value.seek(0)

        except (
            UnidentifiedImageError,
            OSError,
            ValueError
        ):
            raise serializers.ValidationError(
                "El archivo no es una imagen válida."
            )

        if formato not in ("JPEG", "PNG", "WEBP"):
            raise serializers.ValidationError(
                "Solo se permiten imágenes JPG, PNG o WEBP."
            )

        return value


class RegistroSocioSerializer(
    ValidacionesUsuarioMixin,
    serializers.ModelSerializer
):
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=128
    )

    class Meta:
        model = Usuario

        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "telefono",
            "password",
        ]

        extra_kwargs = {
            "first_name": {
                "required": True,
                "allow_blank": False,
            },
            "last_name": {
                "required": True,
                "allow_blank": False,
            },
            "email": {
                "required": True,
                "allow_blank": False,
            },
            "telefono": {
                "required": True,
                "allow_blank": False,
                "allow_null": False,
                "trim_whitespace": False,
            },
        }

    def validate(self, attrs):
        attrs = super().validate(attrs)

        from .servicios_contrasena import validar_contrasena_registro

        errores = validar_contrasena_registro(attrs)

        if errores:
            raise serializers.ValidationError({
                "password": errores
            })

        return attrs

    def create(self, validated_data):
        return Usuario.objects.create_user(
            **validated_data,
            rol=Usuario.Rol.SOCIO,
            reconocimiento_facial_habilitado=False
        )


class RegistroFacialSerializer(serializers.ModelSerializer):
    class Meta:
        model = RegistroFacial

        fields = [
            "id",
            "socio",
            "activo",
            "consentimiento_otorgado",
            "fecha_consentimiento",
            "fecha_registro",
            "fecha_actualizacion",
        ]

        read_only_fields = fields


class GestionCoachSerializer(
    ValidacionesUsuarioMixin,
    serializers.ModelSerializer
):
    password = serializers.CharField(
        write_only=True,
        required=False,
        trim_whitespace=False,
        max_length=128,
        validators=[validate_password]
    )

    class Meta:
        model = Usuario

        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "telefono",
            "especialidades",
            "password",
            "is_active",
        ]

        read_only_fields = ["id"]

        extra_kwargs = {
            "first_name": {
                "required": True,
                "allow_blank": False,
            },
            "last_name": {
                "required": True,
                "allow_blank": False,
            },
            "email": {
                "required": True,
                "allow_blank": False,
            },
            "telefono": {
                "required": True,
                "allow_blank": False,
                "allow_null": False,
                "trim_whitespace": False,
            },
        }

    def validate_especialidades(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError(
                "Las especialidades deben ser una lista."
            )

        if not value:
            raise serializers.ValidationError(
                "Debes seleccionar al menos una especialidad."
            )

        if any(
            not isinstance(codigo, str) or not codigo.strip()
            for codigo in value
        ):
            raise serializers.ValidationError(
                "Todas las especialidades deben tener un código válido."
            )

        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "No se permiten especialidades repetidas."
            )

        tipos_activos = set(
            TipoClase.objects.filter(
                activa=True,
                codigo__in=value
            ).values_list("codigo", flat=True)
        )

        invalidas = [
            codigo
            for codigo in value
            if codigo not in tipos_activos
        ]

        if invalidas:
            raise serializers.ValidationError(
                "Una o más especialidades no existen o están desactivadas."
            )

        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get("especialidades"):
            raise serializers.ValidationError({
                "especialidades": (
                    "Debes seleccionar al menos una especialidad."
                )
            })

        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({
                "password": "La contraseña es obligatoria."
            })

        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")

        return Usuario.objects.create_user(
            password=password,
            rol=Usuario.Rol.COACH,
            **validated_data
        )

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)

        for campo, valor in validated_data.items():
            setattr(instance, campo, valor)

        if password:
            instance.set_password(password)

        instance.save()

        return instance


class GestionSocioSerializer(
    ValidacionesUsuarioMixin,
    serializers.ModelSerializer
):
    password = serializers.CharField(
        write_only=True,
        required=False,
        trim_whitespace=False,
        max_length=128,
        validators=[validate_password]
    )

    class Meta:
        model = Usuario

        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "telefono",
            "password",
            "is_active",
        ]

        read_only_fields = ["id"]

        extra_kwargs = {
            "first_name": {
                "required": True,
                "allow_blank": False,
            },
            "last_name": {
                "required": True,
                "allow_blank": False,
            },
            "email": {
                "required": True,
                "allow_blank": False,
            },
            "telefono": {
                "required": True,
                "allow_blank": False,
                "allow_null": False,
                "trim_whitespace": False,
            },
        }

    def validate(self, attrs):
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({
                "password": "La contraseña es obligatoria."
            })

        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        validated_data.pop("is_active", None)

        return Usuario.objects.create_user(
            password=password,
            rol=Usuario.Rol.SOCIO,
            is_active=True,
            reconocimiento_facial_habilitado=False,
            **validated_data
        )

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)

        for campo, valor in validated_data.items():
            setattr(instance, campo, valor)

        if password:
            instance.set_password(password)

        instance.save()

        return instance


class RegistroIMCSerializer(serializers.ModelSerializer):
    class Meta:
        model = RegistroIMC

        fields = [
            "id",
            "peso",
            "altura",
            "imc",
            "clasificacion",
            "fecha_registro"
        ]

        read_only_fields = [
            "id",
            "imc",
            "clasificacion",
            "fecha_registro"
        ]

    def validate_peso(self, value):
        if not 20 <= value <= 350:
            raise serializers.ValidationError(
                "El peso debe estar entre 20 y 350 kg."
            )

        return value

    def validate_altura(self, value):
        if not 80 <= value <= 250:
            raise serializers.ValidationError(
                "La altura debe estar entre 80 y 250 cm."
            )

        return value

    def validate(self, attrs):
        peso = attrs.get(
            "peso",
            getattr(self.instance, "peso", None)
        )

        altura = attrs.get(
            "altura",
            getattr(self.instance, "altura", None)
        )

        if peso is None or altura is None:
            raise serializers.ValidationError(
                "Debes ingresar el peso y la altura."
            )

        peso = Decimal(str(peso))
        altura_m = Decimal(str(altura)) / Decimal("100")

        imc = round(
            peso / (altura_m * altura_m),
            2
        )

        campo_imc = RegistroIMC._meta.get_field("imc")

        maximo_imc = (
            Decimal("10") ** (
                campo_imc.max_digits
                - campo_imc.decimal_places
            )
        ) - (
            Decimal("10") ** (-campo_imc.decimal_places)
        )

        if imc > maximo_imc:
            raise serializers.ValidationError({
                "peso": (
                    "La combinación de peso y altura genera "
                    "un IMC fuera del rango admitido. "
                    "Verifica los datos ingresados."
                )
            })

        return attrs

    def create(self, validated_data):
        peso = validated_data["peso"]
        altura_cm = validated_data["altura"]
        altura_m = altura_cm / 100

        imc = peso / (altura_m * altura_m)

        if imc < 18.5:
            clasificacion = "Bajo peso"
        elif imc < 25:
            clasificacion = "Peso normal"
        elif imc < 30:
            clasificacion = "Sobrepeso"
        else:
            clasificacion = "Obesidad"

        validated_data["imc"] = round(imc, 2)
        validated_data["clasificacion"] = clasificacion
        validated_data["socio"] = self.context["request"].user

        return super().create(validated_data)


class FichaSaludSerializer(serializers.ModelSerializer):
    class Meta:
        model = FichaSalud

        fields = [
            "id",
            "tiene_limitacion",
            "descripcion_limitacion",
            "informacion_adicional",
            "nombre_emergencia",
            "telefono_emergencia",
            "relacion_emergencia",
            "declaracion_aceptada",
            "fecha_creacion",
            "fecha_actualizacion"
        ]

        read_only_fields = [
            "id",
            "fecha_creacion",
            "fecha_actualizacion"
        ]

        extra_kwargs = {
            "telefono_emergencia": {
                "allow_blank": False,
                "allow_null": False,
                "trim_whitespace": False,
            },
        }

    def validate_telefono_emergencia(self, value):
        return validar_telefono(value)

    def validate_nombre_emergencia(self, value):
        return validar_nombre(value)

    def validate(self, attrs):
        tiene_limitacion = attrs.get(
            "tiene_limitacion",
            getattr(self.instance, "tiene_limitacion", None)
        )

        descripcion = attrs.get(
            "descripcion_limitacion",
            getattr(self.instance, "descripcion_limitacion", "")
        )

        if tiene_limitacion is None:
            raise serializers.ValidationError({
                "tiene_limitacion": (
                    "Debes indicar si tienes alguna limitación."
                )
            })

        if tiene_limitacion and not descripcion.strip():
            raise serializers.ValidationError({
                "descripcion_limitacion": (
                    "Debes describir la lesión o limitación."
                )
            })

        if not tiene_limitacion:
            attrs["descripcion_limitacion"] = ""

        for campo in [
            "nombre_emergencia",
            "telefono_emergencia",
            "relacion_emergencia"
        ]:
            valor = attrs.get(
                campo,
                getattr(self.instance, campo, "")
            )

            if not isinstance(valor, str) or not valor.strip():
                raise serializers.ValidationError({
                    campo: "Este campo es obligatorio."
                })

            try:
                if campo == "telefono_emergencia":
                    valor = validar_telefono(valor)

                elif campo == "nombre_emergencia":
                    valor = validar_nombre(valor)

                else:
                    valor = valor.strip()

                    if not any(c.isalpha() for c in valor):
                        raise serializers.ValidationError(
                            "Debes ingresar una relación válida."
                        )

            except serializers.ValidationError as error:
                raise serializers.ValidationError({
                    campo: error.detail
                })

            attrs[campo] = valor

        aceptada = attrs.get(
            "declaracion_aceptada",
            getattr(self.instance, "declaracion_aceptada", False)
        )

        if not aceptada:
            raise serializers.ValidationError({
                "declaracion_aceptada": (
                    "Debes aceptar la declaración."
                )
            })

        return attrs