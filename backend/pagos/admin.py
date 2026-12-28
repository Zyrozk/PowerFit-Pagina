from django.contrib import admin
from django.db import transaction

from .models import (
    AsistenteExterno,
    Bebida,
    DatosBancarios,
    Pago,
    PagoDetalle,
    Reembolso,
)


class PagoDetalleInline(admin.TabularInline):
    model = PagoDetalle
    extra = 0
    can_delete = False
    readonly_fields = [field.name for field in PagoDetalle._meta.fields]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "socio",
        "tipo_pago",
        "metodo_pago",
        "monto",
        "estado",
        "fecha_pago",
    )

    list_filter = (
        "tipo_pago",
        "metodo_pago",
        "estado",
        "fecha_pago",
    )

    search_fields = (
        "socio__username",
        "socio__first_name",
        "socio__last_name",
    )

    readonly_fields = (
        "fecha_pago",
    )
    inlines = [PagoDetalleInline]
    fields = [field.name for field in Pago._meta.fields]
    readonly_fields = [field.name for field in Pago._meta.fields]

    ordering = (
        "-fecha_pago",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Bebida)
class BebidaAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "precio_clp", "stock", "activa", "fecha_actualizacion")
    list_filter = ("activa",)
    search_fields = ("nombre",)
    readonly_fields = ("fecha_actualizacion", "imagen")

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            if change:
                current = Bebida.objects.select_for_update().get(pk=obj.pk)
                if "stock" not in form.changed_data:
                    obj.stock = current.stock
            obj.full_clean()
            super().save_model(request, obj, form, change)


@admin.register(PagoDetalle)
class PagoDetalleAdmin(admin.ModelAdmin):
    list_display = ("id", "pago", "tipo", "bebida", "cantidad", "subtotal", "estado_entrega")
    list_filter = ("tipo", "estado_entrega")
    readonly_fields = [field.name for field in PagoDetalle._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Reembolso)
class ReembolsoAdmin(admin.ModelAdmin):
    list_display = ("id", "pago", "monto", "metodo", "estado", "duena", "fecha_creacion")
    list_filter = ("estado", "metodo", "fecha_creacion")
    readonly_fields = [field.name for field in Reembolso._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AsistenteExterno)
class AsistenteExternoAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "apellido", "telefono", "clase", "asistencia", "fecha_registro")
    list_filter = ("asistencia", "clase__fecha")
    search_fields = ("nombre", "apellido", "telefono")
    readonly_fields = [field.name for field in AsistenteExterno._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DatosBancarios)
class DatosBancariosAdmin(admin.ModelAdmin):
    list_display = ("banco", "titular", "rut", "tipo_cuenta", "numero_cuenta", "actualizado_en")
    readonly_fields = [field.name for field in DatosBancarios._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False