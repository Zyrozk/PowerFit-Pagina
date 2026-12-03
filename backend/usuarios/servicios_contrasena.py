import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import Usuario


class ContrasenaPowerFitValidator:

    def validate(self, password, user=None):
        errores = []

        if len(password) < 9:
            errores.append(
                "La contraseña debe tener al menos 9 caracteres."
            )

        if len(password) > 128:
            errores.append(
                "La contraseña no puede superar los 128 caracteres."
            )

        if not any(c.isupper() for c in password):
            errores.append(
                "La contraseña debe contener una letra mayúscula."
            )

        if not any(c.islower() for c in password):
            errores.append(
                "La contraseña debe contener una letra minúscula."
            )

        if not re.search(r"[0-9]", password):
            errores.append(
                "La contraseña debe contener un número."
            )

        if not any(
            not c.isalnum() and not c.isspace()
            for c in password
        ):
            errores.append(
                "La contraseña debe contener un carácter especial."
            )

        if errores:
            raise ValidationError(errores)

    def get_help_text(self):
        return (
            "La contraseña debe tener entre 9 y 128 caracteres, "
            "una mayúscula, una minúscula, un número "
            "y un carácter especial."
        )


def validar_contrasena_registro(datos):
    usuario = Usuario(
        username=datos.get("username", ""),
        first_name=datos.get("first_name", ""),
        last_name=datos.get("last_name", ""),
        email=datos.get("email", ""),
    )

    password = datos.get("password", "")

    try:
        validate_password(password, user=usuario)
    except ValidationError as error:
        return error.messages

    return []