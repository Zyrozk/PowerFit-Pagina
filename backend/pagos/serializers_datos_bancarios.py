import re

from rest_framework import serializers

from .models import DatosBancarios


class DatosBancariosSerializer(serializers.ModelSerializer):

    contrasena_actual = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=256
    )

    class Meta:
        model = DatosBancarios

        fields = [
            "banco",
            "titular",
            "rut",
            "tipo_cuenta",
            "numero_cuenta",
            "correo",
            "actualizado_en",
            "contrasena_actual",
        ]

        read_only_fields = [
            "actualizado_en",
        ]

    def validate_rut(self, valor):
        rut = (
            valor.strip()
            .upper()
            .replace(".", "")
            .replace(" ", "")
            .replace("-", "")
        )

        if not re.fullmatch(r"[0-9]{1,8}[0-9K]", rut):
            raise serializers.ValidationError(
                "Ingresa un RUT válido."
            )

        cuerpo = rut[:-1]
        digito = rut[-1]

        if int(cuerpo) == 0:
            raise serializers.ValidationError(
                "Ingresa un RUT válido."
            )

        suma = 0
        multiplicador = 2

        for numero in reversed(cuerpo):
            suma += int(numero) * multiplicador

            multiplicador += 1

            if multiplicador > 7:
                multiplicador = 2

        resultado = 11 - (suma % 11)

        if resultado == 11:
            esperado = "0"
        elif resultado == 10:
            esperado = "K"
        else:
            esperado = str(resultado)

        if digito != esperado:
            raise serializers.ValidationError(
                "El dígito verificador del RUT no es válido."
            )

        return f"{cuerpo}-{digito}"

    def validate_numero_cuenta(self, valor):
        numero = (
            valor.strip()
            .replace(" ", "")
            .replace("-", "")
        )

        if not re.fullmatch(r"[0-9]{1,30}", numero):
            raise serializers.ValidationError(
                "El número de cuenta debe contener solo números."
            )

        return numero