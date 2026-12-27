from django.contrib import admin
from .models import CreditoClaseParticular, Membresia, Reserva

@admin.register(Membresia)
class MembresiaAdmin(admin.ModelAdmin):
    list_display = ('id', 'socio', 'plan', 'estado', 'clases_restantes', 'fecha_aprobacion', 'fecha_vencimiento')
    list_filter = ('plan', 'estado')
    readonly_fields = [field.name for field in Membresia._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Reserva)
class ReservaAdmin(admin.ModelAdmin):
    list_display = ('id', 'socio', 'clase', 'estado', 'asistencia', 'clase_devuelta')
    list_filter = ('estado', 'asistencia')
    readonly_fields = [field.name for field in Reserva._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CreditoClaseParticular)
class CreditoClaseParticularAdmin(admin.ModelAdmin):
    list_display = ("id", "pago", "categoria", "estado", "fecha_creacion")
    list_filter = ("categoria", "estado")
    readonly_fields = [field.name for field in CreditoClaseParticular._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False
