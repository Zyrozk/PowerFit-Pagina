from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

from rest_framework import status
from rest_framework.permissions import (
    BasePermission,
    IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .models import DatosBancarios
from .serializers_datos_bancarios import (
    DatosBancariosSerializer,
)


class PermisoDatosBancarios(BasePermission):

    def has_permission(self, request, view):
        usuario = request.user

        if not usuario.is_authenticated:
            return False

        if not usuario.is_active:
            return False

        if request.method in ("GET", "HEAD", "OPTIONS"):
            return usuario.rol in (
                "SOCIO",
                "COACH",
                "DUENA",
            )

        return usuario.rol == "DUENA"


class ModificarDatosBancariosThrottle(UserRateThrottle):
    scope = "modificar_datos_bancarios"
    rate = "5/min"


@method_decorator(never_cache, name="dispatch")
class DatosBancariosView(APIView):

    permission_classes = [
        IsAuthenticated,
        PermisoDatosBancarios,
    ]

    def get_throttles(self):
        if self.request.method == "PUT":
            return [
                ModificarDatosBancariosThrottle()
            ]

        return []

    def get(self, request):
        datos = DatosBancarios.objects.filter(
            pk=1
        ).first()

        if datos is None:
            return Response(
                {
                    "configurado": False,
                    "datos": None,
                },
                status=status.HTTP_200_OK
            )

        return Response(
            {
                "configurado": True,
                "datos": DatosBancariosSerializer(
                    datos
                ).data,
            },
            status=status.HTTP_200_OK
        )

    def put(self, request):
        serializer = DatosBancariosSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        datos_validados = dict(
            serializer.validated_data
        )

        contrasena = datos_validados.pop(
            "contrasena_actual"
        )

        if not request.user.check_password(contrasena):
            return Response(
                {
                    "error": "La contraseña actual es incorrecta."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        datos_validados.setdefault(
            "correo",
            ""
        )

        datos, _ = DatosBancarios.objects.update_or_create(
            pk=1,
            defaults={
                **datos_validados,
                "actualizado_por": request.user,
            }
        )

        return Response(
            {
                "mensaje": (
                    "Datos bancarios actualizados correctamente."
                ),
                "configurado": True,
                "datos": DatosBancariosSerializer(
                    datos
                ).data,
            },
            status=status.HTTP_200_OK
        )