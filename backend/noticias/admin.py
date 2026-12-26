from django.contrib import admin

from .models import Publicacion


@admin.register(Publicacion)
class PublicacionAdmin(admin.ModelAdmin):

    list_display = (
        "codigo",
        "titulo",
        "orden",
        "fecha_actualizacion",
    )

    search_fields = (
        "titulo",
        "descripcion",
    )

    ordering = (
        "orden",
    )

    readonly_fields = (
        "codigo",
        "orden",
        "fecha_actualizacion",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return bool(
            request.user.is_active
            and request.user.is_staff
            and request.user.rol == "DUENA"
            and super().has_change_permission(request, obj)
        )