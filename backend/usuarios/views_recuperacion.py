import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.http import urlsafe_base64_decode

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .servicios_recuperacion import enviar_correo_recuperacion

from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator

Usuario = get_user_model()
logger = logging.getLogger(__name__)


class LimiteSolicitudRecuperacion(AnonRateThrottle):
    rate = "5/hour"
    scope = "solicitud_recuperacion"


class LimiteRestablecimiento(AnonRateThrottle):
    rate = "10/minute"
    scope = "restablecimiento_contrasena"


class SolicitarRecuperacionView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [LimiteSolicitudRecuperacion]

    def post(self, request):
        correo = request.data.get("email", "")

        if not isinstance(correo, str):
            return Response(
                {"detail": "Ingresa un correo válido."},
                status=status.HTTP_400_BAD_REQUEST
            )

        correo = correo.strip().lower()

        from django.core.validators import validate_email

        try:
            validate_email(correo)
        except ValidationError:
            return Response(
                {"detail": "Ingresa un correo válido."},
                status=status.HTTP_400_BAD_REQUEST
            )

        usuario = Usuario.objects.filter(
            email__iexact=correo,
            is_active=True
        ).first()

        if usuario and usuario.has_usable_password():
            try:
                enviar_correo_recuperacion(usuario)
            except Exception as error:
                logger.error(
                    "Error al enviar correo de recuperación. Tipo: %s. Código: %s. Error API: %s",
                    type(error).__name__,
                    getattr(error, "code", None),
                    getattr(error, "error_type", None)
                )

        return Response(
            {
                "detail": (
                    "Si el correo está registrado, recibirás "
                    "un enlace para restablecer tu contraseña."
                )
            },
            status=status.HTTP_200_OK
        )


@method_decorator(never_cache, name="dispatch")
class RestablecerContrasenaView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [LimiteRestablecimiento]

    def get(self, request):
        uid = request.query_params.get("uid", "")
        token = request.query_params.get("token", "")
        enlace_valido = False

        if uid and token:
            try:
                usuario_id = urlsafe_base64_decode(uid).decode()

                usuario = Usuario.objects.get(
                    pk=usuario_id,
                    is_active=True
                )

                enlace_valido = default_token_generator.check_token(
                    usuario,
                    token
                )

            except (
                Usuario.DoesNotExist,
                ValueError,
                TypeError,
                UnicodeError,
                OverflowError,
                ValidationError
            ):
                enlace_valido = False

        respuesta = render(
            request,
            "usuarios/restablecer_contrasena.html",
            {"enlace_valido": enlace_valido}
        )

        respuesta["Referrer-Policy"] = "no-referrer"
        respuesta["X-Robots-Tag"] = "noindex, nofollow"

        return respuesta

    def post(self, request):
        uid = request.data.get("uid", "")
        token = request.data.get("token", "")
        contrasena = request.data.get("contrasena", "")
        confirmacion = request.data.get("confirmacion", "")

        if not all(
            isinstance(valor, str) and valor
            for valor in (
                uid,
                token,
                contrasena,
                confirmacion
            )
        ):
            return Response(
                {"detail": "Completa todos los campos."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(contrasena) > 128:
            return Response(
                {
                    "detail": (
                        "La contraseña no puede superar "
                        "los 128 caracteres."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if contrasena != confirmacion:
            return Response(
                {"detail": "Las contraseñas no coinciden."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            usuario_id = urlsafe_base64_decode(uid).decode()
        except (ValueError, TypeError, UnicodeError, OverflowError):
            return Response(
                {"detail": "El enlace no es válido o ha expirado."},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            try:
                usuario = Usuario.objects.select_for_update().get(
                    pk=usuario_id,
                    is_active=True
                )
            except (
                Usuario.DoesNotExist,
                ValueError,
                TypeError,
                OverflowError,
                ValidationError
            ):
                return Response(
                    {
                        "detail": (
                            "El enlace no es válido o ha expirado."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if not default_token_generator.check_token(
                usuario,
                token
            ):
                return Response(
                    {
                        "detail": (
                            "El enlace no es válido o ha expirado."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if usuario.check_password(contrasena):
                return Response(
                    {
                        "detail": (
                            "La nueva contraseña debe ser "
                            "diferente de la anterior."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            try:
                validate_password(contrasena, usuario)
            except ValidationError as error:
                return Response(
                    {"detail": error.messages},
                    status=status.HTTP_400_BAD_REQUEST
                )

            usuario.set_password(contrasena)
            usuario.save(update_fields=["password"])

        return Response(
            {
                "detail": (
                    "Tu contraseña se ha restablecido correctamente."
                )
            },
            status=status.HTTP_200_OK
        )
