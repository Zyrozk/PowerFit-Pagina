
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Pago(models.Model):

    class TipoPago(models.TextChoices):
        MEMBRESIA = "MEMBRESIA", "Membresía"
        CLASE_PARTICULAR = "CLASE_PARTICULAR", "Clase particular"
        BEBIDAS = "BEBIDAS", "Bebidas"
        MIXTO = "MIXTO", "Productos mixtos"
        ASISTENTE_EXTERNO = "ASISTENTE_EXTERNO", "Asistente externo"


    class MetodoPago(models.TextChoices):
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia bancaria"
        EFECTIVO = "EFECTIVO", "Efectivo"
        TARJETA = "TARJETA", "Tarjeta"
        EFECTIVO_TARJETA = "EFECTIVO_TARJETA", "Efectivo/Tarjeta"


    class EstadoPago(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADO = "APROBADO", "Aprobado"
        RECHAZADO = "RECHAZADO", "Rechazado"
        CANCELADO = "CANCELADO", "Cancelado"

    socio = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pagos",
        null=True,
        blank=True
    )

    tipo_pago = models.CharField(
        max_length=20,
        choices=TipoPago.choices
    )

    metodo_pago = models.CharField(
        max_length=20,
        choices=MetodoPago.choices
    )

    monto = models.PositiveIntegerField()

    estado = models.CharField(
        max_length=10,
        choices=EstadoPago.choices,
        default=EstadoPago.PENDIENTE
    )

    comprobante = models.FileField(
        upload_to="comprobantes/",
        null=True,
        blank=True
    )

    fecha_pago = models.DateTimeField(
        auto_now_add=True
    )

    boleta = models.FileField(
            upload_to="boletas/",
            null=True,
            blank=True
    )

    motivo_rechazo = models.TextField(
            blank=True,
            default=""
    )

    def __str__(self):
        socio = self.socio.username if self.socio_id else "Asistente externo"
        return f"Pago #{self.id} - {socio} - ${self.monto}"

    def obtener_asistente_externo(self):
        if self.socio_id is not None:
            return None
        for detalle in self.detalles.all():
            if detalle.asistente_externo_id:
                return detalle.asistente_externo
        return self.asistentes_externos.order_by("pk").first()


class Bebida(models.Model):
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(max_length=500, blank=True, default="")
    imagen = models.ImageField(upload_to="bebidas/", blank=True, default="")
    precio_clp = models.PositiveIntegerField()
    stock = models.PositiveIntegerField(default=0)
    activa = models.BooleanField(default=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre", "id"]

    def clean(self):
        if self.precio_clp <= 0:
            raise ValidationError("El precio de la bebida debe ser mayor a cero.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombre} - ${self.precio_clp}"


class PagoDetalle(models.Model):
    class TipoConcepto(models.TextChoices):
        CLASE_PARTICULAR = "CLASE_PARTICULAR", "Clase particular"
        BEBIDA = "BEBIDA", "Bebida"
        OTRO = "OTRO", "Otro"

    pago = models.ForeignKey(Pago, on_delete=models.PROTECT, related_name="detalles")
    tipo = models.CharField(max_length=20, choices=TipoConcepto.choices)
    bebida = models.ForeignKey(
        Bebida,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="detalles",
    )
    clase = models.ForeignKey(
        "clases.Clase",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="detalles_pago",
    )
    reserva = models.OneToOneField(
        "membresias.Reserva",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="detalle_pago",
    )
    asistente_externo = models.ForeignKey(
        "pagos.AsistenteExterno",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="detalles_pago",
    )
    cantidad = models.PositiveIntegerField(default=1)
    cantidad_entregada = models.PositiveIntegerField(default=0)
    precio_unitario = models.PositiveIntegerField()
    subtotal = models.PositiveIntegerField()
    estado_entrega = models.CharField(
        max_length=20,
        choices=[
            ("NO_APLICA", "No aplica"),
            ("PENDIENTE_PAGO", "Pendiente de pago"),
            ("PENDIENTE_ENTREGA", "Pendiente de entrega"),
            ("ENTREGADA", "Entregada"),
            ("REEMBOLSADA", "Reembolsada"),
            ("REEMBOLSO_PENDIENTE", "Reembolso pendiente"),
            ("ANULADA", "Anulada"),
        ],
        default="PENDIENTE_PAGO",
    )


class AsistenteExterno(models.Model):
    class EstadoRegistro(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        CANCELADO = "CANCELADO", "Cancelado"

    class Asistencia(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ASISTIO = "ASISTIO", "Asistió"
        NO_ASISTIO = "NO_ASISTIO", "No asistió"

    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    telefono = models.CharField(max_length=30)
    clase = models.ForeignKey(
        "clases.Clase",
        on_delete=models.PROTECT,
        related_name="asistentes_externos",
    )
    pago = models.ForeignKey(
        Pago,
        on_delete=models.PROTECT,
        related_name="asistentes_externos",
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="asistentes_externos_registrados",
    )
    asistencia = models.CharField(
        max_length=12,
        choices=Asistencia.choices,
        default=Asistencia.PENDIENTE,
    )
    estado_registro = models.CharField(
        max_length=12,
        choices=EstadoRegistro.choices,
        default=EstadoRegistro.ACTIVO,
    )
    fecha_registro_asistencia = models.DateTimeField(null=True, blank=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["nombre", "apellido", "telefono", "clase", "pago"],
                name="asistente_externo_unico_por_registro",
            )
        ]


class Reembolso(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        CONFIRMADO = "CONFIRMADO", "Confirmado"
        RECHAZADO = "RECHAZADO", "Rechazado"

    class Metodo(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"
        TARJETA = "TARJETA", "Tarjeta"

    pago = models.ForeignKey(Pago, on_delete=models.PROTECT, related_name="reembolsos")
    detalle = models.ForeignKey(
        PagoDetalle,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reembolsos",
    )
    credito = models.ForeignKey(
        "membresias.CreditoClaseParticular",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reembolsos",
    )
    cantidad = models.PositiveIntegerField(default=1)
    monto = models.PositiveIntegerField()
    motivo = models.TextField()
    metodo = models.CharField(max_length=20, choices=Metodo.choices)
    comprobante = models.FileField(upload_to="reembolsos/", null=True, blank=True)
    duena = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reembolsos_emitidos",
    )
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reembolsos_resueltos",
        null=True,
        blank=True,
    )
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["credito"],
                condition=models.Q(
                    credito__isnull=False,
                    estado__in=["PENDIENTE", "CONFIRMADO"],
                ),
                name="reembolso_credito_unico_activo",
            )
        ]


class DatosBancarios(models.Model):

    class TipoCuenta(models.TextChoices):
        CORRIENTE = "CORRIENTE", "Cuenta corriente"
        VISTA = "VISTA", "Cuenta vista"
        AHORRO = "AHORRO", "Cuenta de ahorro"
        CUENTA_RUT = "CUENTA_RUT", "CuentaRUT"

    id = models.PositiveSmallIntegerField(
        primary_key=True,
        default=1,
        editable=False
    )

    banco = models.CharField(max_length=100)

    titular = models.CharField(max_length=150)

    rut = models.CharField(max_length=12)

    tipo_cuenta = models.CharField(
        max_length=20,
        choices=TipoCuenta.choices
    )

    numero_cuenta = models.CharField(max_length=30)

    correo = models.EmailField(
        blank=True,
        default=""
    )

    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actualizaciones_datos_bancarios"
    )

    actualizado_en = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Datos bancarios"
        verbose_name_plural = "Datos bancarios"

        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1),
                name="unica_configuracion_datos_bancarios"
            )
        ]

    def __str__(self):
        return f"{self.banco} - {self.titular}"