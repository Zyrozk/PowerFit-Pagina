from django.urls import path

from .views import (
    PublicacionesView,
    ActualizarPublicacionView,
)


urlpatterns = [
    path(
        "",
        PublicacionesView.as_view(),
        name="noticias-listado"
    ),
    path(
        "<str:codigo>/",
        ActualizarPublicacionView.as_view(),
        name="noticias-actualizar"
    ),
]