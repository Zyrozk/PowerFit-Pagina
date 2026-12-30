
import secrets
import uuid
from calendar import monthrange
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone
from clases.models import CategoriaClase

def sumar_meses(fecha, meses):
    absoluto = fecha.year * 12 + fecha.month - 1 + meses
    anio, mes = divmod(absoluto, 12)
    mes += 1
    return date(anio, mes, min(fecha.day, monthrange(anio, mes)[1]))


def sumar_mes(fecha):
    return sumar_meses(fecha, 1)


def generar_token_qr():
    return secrets.token_urlsafe(32)


def generar_codigo_plan():
    return f"PLAN_{uuid.uuid4().hex[:12].upper()}"


class PlanMembresia(models.Model):
    codigo = models.CharField(
        max_length=50,
        unique=True,
        editable=False,
        default=generar_codigo_plan
    )

    nombre = models.CharField(
        max_length=100
    )

    precio_clp = models.PositiveIntegerField()

    clases = models.PositiveSmallIntegerField()
    duracion_meses = models.PositiveSmallIntegerField(default=1)

    @property
    def clases_totales(self):
        return self.clases * self.duracion_meses
    categoria = models.CharField(
    max_length=15,
    choices=CategoriaClase.choices,
    default=CategoriaClase.DIRIGIDA
)

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "Plan de membresía"
        verbose_name_plural = "Planes de membresía"

    def __str__(self):
        return (
            f"{self.nombre} - "
            f"{self.clases} clases - "
            f"${self.precio_clp}"
        )


class ConfiguracionPrecio(models.Model):
    clave = models.CharField(
        max_length=50,
        unique=True
    )

    precio_clp = models.PositiveIntegerField()

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Configuración de precio"
        verbose_name_plural = "Configuraciones de precios"

    def __str__(self):
        return f"{self.clave}: ${self.precio_clp}"


class Membresia(models.Model):

    class Plan(models.TextChoices):
        PLAN_1 = "PLAN_1", "Plan 1"
        PLAN_2 = "PLAN_2", "Plan 2"
        PLAN_3 = "PLAN_3", "Plan 3"

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ACTIVA = "ACTIVA", "Activa"
        RECHAZADA = "RECHAZADA", "Rechazada"

    PRECIOS = {
        "PLAN_1": 30000,
        "PLAN_2": 45000,
        "PLAN_3": 65000
    }

    CUPOS = {
        "PLAN_1": 10,
        "PLAN_2": 15,
        "PLAN_3": 24
    }

    socio = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="membresias"
    )

    pago = models.OneToOneField(
        "pagos.Pago",
        on_delete=models.PROTECT,
        related_name="membresia"
    )

    plan = models.CharField(
        max_length=50
    )

    categoria = models.CharField(
    max_length=15,
    choices=CategoriaClase.choices,
    default=CategoriaClase.DIRIGIDA
    )

    nombre_plan = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.PENDIENTE
    )

    clases_totales = models.PositiveSmallIntegerField()

    clases_restantes = models.PositiveSmallIntegerField()
    duracion_meses = models.PositiveSmallIntegerField(default=1)
    clases_por_mes = models.PositiveSmallIntegerField(null=True, blank=True)
    periodo_cupos = models.PositiveSmallIntegerField(default=0)
    saldos_periodos_anteriores = models.JSONField(default=dict, blank=True)

    @property
    def cupo_mensual(self):
        return self.clases_por_mes if self.clases_por_mes is not None else self.clases_totales

    def periodo_para_fecha(self, fecha):
        if not self.fecha_vencimiento or fecha >= self.fecha_vencimiento:
            return None
        if self.duracion_meses == 1:
            return 0
        if self.fecha_aprobacion is None:
            return None
        inicio = timezone.localdate(self.fecha_aprobacion)
        if fecha < inicio:
            return None
        meses = (fecha.year - inicio.year) * 12 + fecha.month - inicio.month
        if fecha < sumar_meses(inicio, meses):
            meses -= 1
        return meses if 0 <= meses < self.duracion_meses else None

    def periodo_en_curso(self, hoy):
        if self.estado != self.Estado.ACTIVA:
            return None
        return self.periodo_para_fecha(hoy)

    @property
    def periodo_vigente(self):
        return self.periodo_en_curso(timezone.localdate())

    @property
    def saldo_actual(self):
        periodo = self.periodo_vigente
        if periodo is not None and periodo > self.periodo_cupos:
            return self.cupo_mensual
        return self.clases_restantes

    @property
    def fin_periodo_actual(self):
        periodo = self.periodo_vigente
        if periodo is None:
            return None
        if self.duracion_meses == 1 or self.fecha_aprobacion is None:
            return self.fecha_vencimiento
        return min(
            sumar_meses(timezone.localdate(self.fecha_aprobacion), periodo + 1),
            self.fecha_vencimiento,
        )

    @property
    def proxima_renovacion(self):
        fin = self.fin_periodo_actual
        return fin if fin is not None and fin < self.fecha_vencimiento else None

    def sincronizar_cupos(self):
        periodo = self.periodo_en_curso(timezone.localdate())
        if periodo is None or periodo <= self.periodo_cupos:
            return periodo
        saldos = dict(self.saldos_periodos_anteriores or {})
        saldos[str(self.periodo_cupos)] = self.clases_restantes
        self.saldos_periodos_anteriores = saldos
        self.periodo_cupos = periodo
        self.clases_restantes = self.cupo_mensual
        self.save(update_fields=[
            "saldos_periodos_anteriores", "periodo_cupos", "clases_restantes"
        ])
        return periodo

    def saldo_periodo_reserva(self, reserva):
        periodo = self.periodo_para_fecha(reserva.clase.fecha)
        if periodo is None:
            return self.clases_restantes if self.duracion_meses == 1 else 0
        if periodo == self.periodo_cupos:
            return self.clases_restantes
        return (self.saldos_periodos_anteriores or {}).get(str(periodo), self.cupo_mensual)

    def devolver_cupo(self, reserva):
        periodo = self.sincronizar_cupos()
        if (
            reserva.clase_devuelta
            or periodo is None
            or self.periodo_para_fecha(reserva.clase.fecha) != periodo
            or self.clases_restantes >= self.cupo_mensual
        ):
            return False
        self.clases_restantes += 1
        self.save(update_fields=["clases_restantes"])
        reserva.clase_devuelta = True
        return True

    def revertir_cupo_devuelto(self, reserva):
        self.sincronizar_cupos()
        periodo = self.periodo_para_fecha(reserva.clase.fecha)
        if periodo is None and self.duracion_meses == 1:
            periodo = 0
        if periodo is None or self.saldo_periodo_reserva(reserva) < 1:
            return False
        if periodo == self.periodo_cupos:
            self.clases_restantes -= 1
            self.save(update_fields=["clases_restantes"])
        else:
            saldos = dict(self.saldos_periodos_anteriores or {})
            saldos[str(periodo)] = self.saldo_periodo_reserva(reserva) - 1
            self.saldos_periodos_anteriores = saldos
            self.save(update_fields=["saldos_periodos_anteriores"])
        reserva.clase_devuelta = False
        return True

    fecha_solicitud = models.DateTimeField(
        auto_now_add=True
    )

    fecha_aprobacion = models.DateTimeField(
        null=True,
        blank=True
    )

    fecha_vencimiento = models.DateField(
        null=True,
        blank=True
    )

    @property
    def vigente(self):
        return (
            self.estado == self.Estado.ACTIVA
            and self.fecha_vencimiento is not None
            and timezone.localdate() < self.fecha_vencimiento
        )

    @property
    def nombre_plan_mostrado(self):
        if self.nombre_plan:
            return self.nombre_plan

        nombres_originales = {
            "PLAN_1": "Plan 1",
            "PLAN_2": "Plan 2",
            "PLAN_3": "Plan 3"
        }

        return nombres_originales.get(
            self.plan,
            self.plan
        )

class CreditoClaseParticular(models.Model):

    class Estado(models.TextChoices):
        VIGENTE = "VIGENTE", "Vigente"
        CONSUMIDO = "CONSUMIDO", "Consumido"
        BLOQUEADO = "BLOQUEADO", "Bloqueado"
        REEMBOLSADO = "REEMBOLSADO", "Reembolsado"

    pago = models.OneToOneField(
        "pagos.Pago",
        on_delete=models.PROTECT,
        related_name="credito_clase_particular"
    )

    categoria = models.CharField(
        max_length=20,
        choices=CategoriaClase.choices
    )

    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.VIGENTE
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["fecha_creacion", "id"]
        verbose_name = "Crédito de clase particular"
        verbose_name_plural = "Créditos de clases particulares"

    def __str__(self):
        return (
            f"Crédito #{self.id} - "
            f"{self.pago.socio.username} - "
            f"{self.get_categoria_display()}"
        )

class Reserva(models.Model):

    class Estado(models.TextChoices):
        CONFIRMADA = "CONFIRMADA", "Confirmada"
        CANCELADA = "CANCELADA", "Cancelada"
        PENDIENTE = "PENDIENTE", "Pendiente de pago"

    class Asistencia(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ASISTIO = "ASISTIO", "Asistió"
        NO_ASISTIO = "NO_ASISTIO", "No asistió"

    asistencia = models.CharField(
        max_length=12,
        choices=Asistencia.choices,
        default=Asistencia.PENDIENTE
    )

    fecha_registro_asistencia = models.DateTimeField(
        null=True,
        blank=True
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="asistencias_registradas"
    )

    clase_devuelta = models.BooleanField(
        default=False
    )

    socio = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reservas"
    )

    clase = models.ForeignKey(
        "clases.Clase",
        on_delete=models.PROTECT,
        related_name="reservas"
    )

    membresia = models.ForeignKey(
        Membresia,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reservas"
    )

    pago = models.OneToOneField(
        "pagos.Pago",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reserva"
    )

    credito_particular = models.ForeignKey(
        CreditoClaseParticular,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reservas"
    )

    fecha_cancelacion_socio = models.DateTimeField(
        null=True,
        blank=True
    )

    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.CONFIRMADA
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["socio", "clase"],
                condition=models.Q(
                    estado__in=[
                        "CONFIRMADA",
                        "PENDIENTE"
                    ]
                ),
                name="reserva_unica_socio_clase_activa"
            ),
            models.UniqueConstraint(
                fields=["credito_particular"],
                condition=models.Q(
                    estado="CONFIRMADA",
                    asistencia__in=[
                        "PENDIENTE",
                        "ASISTIO"
                    ]
                ),
                name="reserva_unica_credito_vigente"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(credito_particular__isnull=True)
                    | models.Q(membresia__isnull=True)
                ),
                name="reserva_credito_sin_membresia"
            )
        ]


class SesionQRAsistencia(models.Model):

    clase = models.OneToOneField(
        "clases.Clase",
        on_delete=models.CASCADE,
        related_name="sesion_qr_asistencia"
    )

    token = models.CharField(
        max_length=64,
        unique=True,
        default=generar_token_qr,
        editable=False
    )

    habilitada = models.BooleanField(
        default=True
    )

    generada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sesiones_qr_generadas"
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    @property
    def inicio_validez(self):
        inicio = datetime.combine(
            self.clase.fecha,
            self.clase.hora_inicio
        )

        inicio = timezone.make_aware(
            inicio,
            timezone.get_current_timezone()
        )

        return inicio - timedelta(hours=1)

    @property
    def fin_validez(self):
        inicio = timezone.make_aware(
            datetime.combine(
                self.clase.fecha,
                self.clase.hora_inicio
            ),
            timezone.get_current_timezone()
        )
        return inicio + timedelta(minutes=20)

    @property
    def vigente(self):
        ahora = timezone.now()

        return (
            self.habilitada
            and self.clase.activa
            and self.inicio_validez <= ahora <= self.fin_validez
        )

    def __str__(self):
        return f"QR de clase {self.clase_id}"


class CambioExcepcionalAsistencia(models.Model):

    reserva = models.ForeignKey(
        Reserva,
        on_delete=models.PROTECT,
        related_name="cambios_excepcionales"
    )

    asistencia_anterior = models.CharField(
        max_length=12,
        choices=Reserva.Asistencia.choices
    )

    asistencia_nueva = models.CharField(
        max_length=12,
        choices=Reserva.Asistencia.choices
    )

    motivo = models.TextField()

    realizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cambios_excepcionales_realizados"
    )

    fecha_cambio = models.DateTimeField(
        auto_now_add=True
    )

    clases_restantes_antes = models.PositiveSmallIntegerField(
        null=True,
        blank=True
    )

    clases_restantes_despues = models.PositiveSmallIntegerField(
        null=True,
        blank=True
    )

    class Meta:
        ordering = ["-fecha_cambio"]

    def __str__(self):
        return (
            f"Cambio excepcional de reserva "
            f"{self.reserva_id}"
        )

class SesionAsistenciaFacial(models.Model):

    clase = models.OneToOneField(
        "clases.Clase",
        on_delete=models.CASCADE,
        related_name="sesion_asistencia_facial"
    )

    habilitada = models.BooleanField(
        default=False
    )

    habilitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sesiones_faciales_habilitadas",
        null=True,
        blank=True
    )

    fecha_habilitacion = models.DateTimeField(
        null=True,
        blank=True
    )

    fecha_desactivacion = models.DateTimeField(
        null=True,
        blank=True
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    @property
    def inicio_validez(self):
        inicio = datetime.combine(
            self.clase.fecha,
            self.clase.hora_inicio
        )

        inicio = timezone.make_aware(
            inicio,
            timezone.get_current_timezone()
        )

        return inicio - timedelta(hours=1)

    @property
    def fin_validez(self):
        inicio = timezone.make_aware(
            datetime.combine(
                self.clase.fecha,
                self.clase.hora_inicio
            ),
            timezone.get_current_timezone()
        )
        return inicio + timedelta(minutes=20)

    @property
    def vigente(self):
        ahora = timezone.now()

        return (
            self.habilitada
            and self.clase.activa
            and self.inicio_validez <= ahora <= self.fin_validez
        )

    def __str__(self):
        return f"Asistencia facial de clase {self.clase_id}"

class DesafioPruebaVida(models.Model):

    class Direccion(models.TextChoices):

        IZQUIERDA = (
            "IZQUIERDA_IMAGEN",
            "Izquierda de la imagen"
        )

        DERECHA = (
            "DERECHA_IMAGEN",
            "Derecha de la imagen"
        )

    class Estado(models.TextChoices):

        PENDIENTE = "PENDIENTE", "Pendiente"
        VALIDANDO = "VALIDANDO", "Validando"
        SUPERADO = "SUPERADO", "Superado"
        FALLIDO = "FALLIDO", "Fallido"
        EXPIRADO = "EXPIRADO", "Expirado"
        CANCELADO = "CANCELADO", "Cancelado"

    reserva = models.ForeignKey(
        Reserva,
        on_delete=models.CASCADE,
        related_name="desafios_prueba_vida"
    )

    sesion = models.ForeignKey(
        SesionAsistenciaFacial,
        on_delete=models.CASCADE,
        related_name="desafios_prueba_vida"
    )

    generado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="desafios_faciales_generados",
        null=True,
        blank=True
    )

    token = models.CharField(
        max_length=64,
        unique=True,
        editable=False
    )

    direccion = models.CharField(
        max_length=25,
        choices=Direccion.choices
    )

    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.PENDIENTE
    )

    fecha_habilitacion_sesion = models.DateTimeField()

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    fecha_expiracion = models.DateTimeField()

    fecha_resolucion = models.DateTimeField(
        null=True,
        blank=True
    )

    @property
    def vigente(self):

        return (
            self.estado == self.Estado.PENDIENTE
            and timezone.now() < self.fecha_expiracion
            and self.sesion.vigente
            and self.sesion.fecha_habilitacion
            == self.fecha_habilitacion_sesion
        )

    def __str__(self):

        return (
            f"Desafío de reserva {self.reserva_id} "
            f"- {self.estado}"
        )