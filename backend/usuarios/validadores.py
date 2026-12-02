import re

from rest_framework import serializers

from .models import Usuario


def validar_telefono(value):
    if not re.fullmatch(r"9[0-9]{8}", value):
        raise serializers.ValidationError(
            "El teléfono debe tener 9 dígitos y comenzar con 9."
        )

    return value


def validar_nombre(value):
    value = value.strip()

    if not value:
        raise serializers.ValidationError(
            "Este campo es obligatorio."
        )

    if not any(caracter.isalpha() for caracter in value):
        raise serializers.ValidationError(
            "Debes ingresar un nombre válido."
        )

    return value


def validar_correo(value, instancia=None):
    correo = value.strip().lower()

    usuarios = Usuario.objects.filter(
        email__iexact=correo
    )

    if instancia is not None:
        usuarios = usuarios.exclude(pk=instancia.pk)

    if usuarios.exists():
        raise serializers.ValidationError(
            "Este correo ya está registrado."
        )

    return correo


class ValidacionesUsuarioMixin:
    def validate_first_name(self, value):
        return validar_nombre(value)

    def validate_last_name(self, value):
        return validar_nombre(value)

    def validate_telefono(self, value):
        return validar_telefono(value)

    def validate_email(self, value):
        return validar_correo(value, self.instance)