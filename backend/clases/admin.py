from django.contrib import admin
from .models import Clase, HorarioClase, TipoClase


@admin.register(Clase)
class ClaseAdmin(admin.ModelAdmin):
    list_display = ('tipo', 'fecha', 'hora_inicio', 'hora_fin', 'coach', 'cupos', 'activa')
    list_filter = ('tipo', 'fecha', 'activa')
    search_fields = ('coach__username', 'coach__first_name', 'coach__last_name')


@admin.register(TipoClase)
class TipoClaseAdmin(admin.ModelAdmin):
    list_display = ("nombre", "categoria", "cupos_predeterminados", "activa")
    list_filter = ("categoria", "activa")
    search_fields = ("nombre", "codigo")
    readonly_fields = ("codigo", "categoria")


@admin.register(HorarioClase)
class HorarioClaseAdmin(admin.ModelAdmin):
    list_display = ("hora_inicio", "hora_fin", "activo")
    list_filter = ("activo",)
