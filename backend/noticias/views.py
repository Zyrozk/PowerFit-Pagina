from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import permissions, status
from rest_framework.parsers import (
    JSONParser,
    MultiPartParser,
    FormParser,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Publicacion
from .serializers import PublicacionSerializer


class EsDuena(permissions.BasePermission):

    message = (
        "Solo la dueña puede modificar las publicaciones."
    )

    def has_permission(self, request, view):

        usuario = request.user

        return bool(
            usuario
            and usuario.is_authenticated
            and usuario.is_active
            and usuario.rol == "DUENA"
        )


class PublicacionesView(APIView):

    authentication_classes = []

    permission_classes = [
        permissions.AllowAny
    ]

    def get(self, request):

        publicaciones = (
            Publicacion.objects.all()
        )

        serializer = PublicacionSerializer(
            publicaciones,
            many=True,
            context={
                "request": request
            }
        )

        respuesta = Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

        respuesta["Cache-Control"] = "no-store"

        return respuesta


class ActualizarPublicacionView(APIView):

    permission_classes = [
        permissions.IsAuthenticated,
        EsDuena,
    ]

    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def patch(self, request, codigo):

        with transaction.atomic():

            publicacion = get_object_or_404(
                Publicacion.objects.select_for_update(),
                codigo=codigo
            )

            imagen_anterior = (
                publicacion.imagen.name
            )

            almacenamiento = (
                publicacion.imagen.storage
            )

            serializer = PublicacionSerializer(
                publicacion,
                data=request.data,
                partial=True,
                context={
                    "request": request
                }
            )

            serializer.is_valid(
                raise_exception=True
            )

            if not serializer.validated_data:
                return Response(
                    {
                        "error": (
                            "Debes proporcionar al menos "
                            "un campo para actualizar."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            publicacion = serializer.save()

            imagen_nueva = publicacion.imagen.name

            if (
                imagen_anterior
                and imagen_anterior != imagen_nueva
            ):
                transaction.on_commit(
                    lambda: almacenamiento.delete(
                        imagen_anterior
                    ),
                    robust=True
                )

        respuesta = Response(
            PublicacionSerializer(
                publicacion,
                context={
                    "request": request
                }
            ).data,
            status=status.HTTP_200_OK
        )

        respuesta["Cache-Control"] = "no-store"

        return respuesta