from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework import status

from .serializers import RegistroSocioSerializer
from .servicios_contrasena import validar_contrasena_registro


class ValidacionRegistroThrottle(AnonRateThrottle):
    rate = "60/min"


class ValidacionRegistroView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ValidacionRegistroThrottle]

    def post(self, request):
        serializer = RegistroSocioSerializer(
            data=request.data
        )

        if not serializer.is_valid():
            return Response(
                {
                    "valido": False,
                    "errores": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        errores = validar_contrasena_registro(
            serializer.validated_data
        )

        if errores:
            return Response(
                {
                    "valido": False,
                    "errores": {
                        "password": errores
                    },
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        return Response(
            {
                "valido": True,
                "mensaje": "Los datos del registro son válidos."
            },
            status=status.HTTP_200_OK
        )