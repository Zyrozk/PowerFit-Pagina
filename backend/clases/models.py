import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connections, models, router, transaction


class CategoriaClase(models.TextChoices):
    DIRIGIDA = "DIRIGIDA", "Clases dirigidas"
    MUSCULACION = "MUSCULACION", "Musculación"


class TipoClase(models.Model):

    nombre = models.CharField(
        max_length=100,
        unique=True
    )

    codigo = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    categoria = models.CharField(
        max_length=15,
        choices=CategoriaClase.choices,
        default=CategoriaClase.DIRIGIDA
    )

    cupos_predeterminados = models.PositiveSmallIntegerField(
        default=17,
        null=True,
        blank=True,
    )

    activa = models.BooleanField(
        default=True
    )

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Tipo de clase"
        verbose_name_plural = "Tipos de clases"

    def clean(self):

        self.nombre = (self.nombre or "").strip()

        if not self.nombre:
            raise ValidationError({
                "nombre": "El nombre de la clase es obligatorio."
            })

        if (
            self.cupos_predeterminados is not None
            and self.cupos_predeterminados < 1
        ):
            raise ValidationError({
                "cupos_predeterminados": (
                    "Debe haber al menos un cupo."
                )
            })

        duplicado = TipoClase.objects.filter(
            nombre__iexact=self.nombre
        ).exclude(
            pk=self.pk
        ).exists()

        if duplicado:
            raise ValidationError({
                "nombre": (
                    "Ya existe un tipo de clase con ese nombre."
                )
            })

    def save(self, *args, **kwargs):

        if not self.codigo:
            self.codigo = (
                f"TC_{uuid.uuid4().hex[:20].upper()}"
            )

        if self.pk:

            codigo_original = TipoClase.objects.filter(
                pk=self.pk
            ).values_list(
                "codigo",
                flat=True
            ).first()

            if codigo_original:
                self.codigo = codigo_original

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre


def obtener_categoria_tipo_clase(codigo):

    categoria = TipoClase.objects.filter(
        codigo=codigo
    ).values_list(
        "categoria",
        flat=True
    ).first()

    if categoria is not None:
        return categoria

    if codigo == "MUSCULACION":
        return CategoriaClase.MUSCULACION

    return CategoriaClase.DIRIGIDA


class HorarioClase(models.Model):

    hora_inicio = models.TimeField()

    hora_fin = models.TimeField()

    activo = models.BooleanField(
        default=True
    )

    class Meta:

        ordering = [
            "hora_inicio",
            "hora_fin"
        ]

        verbose_name = "Horario de clase"

        verbose_name_plural = "Horarios de clases"

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "hora_inicio",
                    "hora_fin"
                ],
                name="horario_clase_unico"
            )
        ]

    def clean(self):

        if self.hora_inicio and self.hora_fin:

            if self.hora_fin <= self.hora_inicio:

                raise ValidationError({
                    "hora_fin": (
                        "La hora de término debe ser posterior al inicio."
                    )
                })

    def save(self, *args, **kwargs):

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):

        return (
            f"{self.hora_inicio.strftime('%H:%M')} - "
            f"{self.hora_fin.strftime('%H:%M')}"
        )


class Clase(models.Model):

    class Tipo(models.TextChoices):
        BAILE_ENTRETENIDO = "BAILE_ENTRETENIDO", "Baile entretenido"
        LOCALIZADO = "LOCALIZADO", "Localizado"
        STEP = "STEP", "Step"
        SALSA_FIT = "SALSA_FIT", "Salsa fit"
        BACHATA = "BACHATA", "Bachata"
        SALSA = "SALSA", "Salsa"
        MUSCULACION = "MUSCULACION", "Musculación"

    tipo = models.CharField(
        max_length=50
    )

    fecha = models.DateField()

    hora_inicio = models.TimeField()

    hora_fin = models.TimeField()

    coach = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="clases_asignadas"
    )

    cupos = models.PositiveSmallIntegerField(
        default=None,
        null=True,
        blank=True,
    )

    descripcion = models.TextField(
        blank=True
    )

    activa = models.BooleanField(
        default=True
    )

    class Meta:

        ordering = [
            "fecha",
            "hora_inicio",
            "id"
        ]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "fecha",
                    "hora_inicio"
                ],
                name="clase_fecha_hora_unica"
            )
        ]

    @property
    def categoria(self):

        return obtener_categoria_tipo_clase(
            self.tipo
        )

    def get_tipo_display(self):

        tipo = TipoClase.objects.filter(
            codigo=self.tipo
        ).first()

        if tipo:
            return tipo.nombre

        return dict(
            self.Tipo.choices
        ).get(
            self.tipo,
            self.tipo
        )

    def clean(self):

        if self.pk:

            tipo_anterior = Clase.objects.filter(
                pk=self.pk
            ).values_list(
                "tipo",
                flat=True
            ).first()

            if (
                tipo_anterior is not None
                and tipo_anterior != self.tipo
                and obtener_categoria_tipo_clase(
                    tipo_anterior
                ) != self.categoria
                and self.reservas.exists()
            ):

                raise ValidationError({
                    "tipo": (
                        "No se puede cambiar la categoría "
                        "de una clase que ya tiene reservas."
                    )
                })

        if self.hora_inicio and self.hora_fin:

            if self.hora_fin <= self.hora_inicio:

                raise ValidationError({
                    "hora_fin": (
                        "La hora de término debe ser posterior al inicio."
                    )
                })

            superpuestas = Clase.objects.filter(
                fecha=self.fecha,
                activa=True,
                hora_inicio__lt=self.hora_fin,
                hora_fin__gt=self.hora_inicio
            ).exclude(
                pk=self.pk
            )

            if self.activa and superpuestas.exists():

                raise ValidationError({
                    "hora_inicio": (
                        "Ya existe una clase en este horario."
                    )
                })

        if self.coach_id and self.coach.rol != "COACH":

            raise ValidationError({
                "coach": (
                    "El usuario seleccionado debe tener rol COACH."
                )
            })

        if self.cupos is None and self.categoria == CategoriaClase.DIRIGIDA:
            self.cupos = 17

        if self.cupos is None:
            raise ValidationError({
                "cupos": "Debes configurar los cupos de esta clase."
            })

        if self.cupos < 1:
            raise ValidationError({
                "cupos": "Debe haber al menos un cupo."
            })

        if self.pk:
            reservas_activas = self.reservas.filter(
                estado__in=["CONFIRMADA", "PENDIENTE"]
            ).count()
            asistentes_externos_activos = self.asistentes_externos.filter(
                estado_registro="ACTIVO",
            ).count()
            if reservas_activas + asistentes_externos_activos > self.cupos:
                raise ValidationError({
                    "cupos": (
                        "Los cupos no pueden ser inferiores a las "
                        "reservas y asistentes externos activos."
                    )
                })

    def save(self, *args, **kwargs):
        alias = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=alias):
            if self.fecha and connections[alias].vendor == "postgresql":
                fecha = self.fecha
                if isinstance(fecha, str):
                    from datetime import date
                    fecha = date.fromisoformat(fecha)
                with connections[alias].cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s, %s)",
                        [913284, fecha.toordinal()],
                    )
            self.full_clean()
            return super().save(*args, **kwargs)

    def __str__(self):

        return (
            f"{self.get_tipo_display()} - "
            f"{self.fecha} {self.hora_inicio}"
        )


class HistorialEspecialidadCoach(models.Model):

    coach = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="historial_especialidades"
    )

    tipo_clase = models.ForeignKey(
        TipoClase,
        on_delete=models.PROTECT,
        related_name="historial_coaches"
    )

    codigo = models.CharField(
        max_length=50
    )

    nombre = models.CharField(
        max_length=100
    )

    fecha_desactivacion = models.DateTimeField(
        auto_now_add=True
    )

    desactivada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="desactivaciones_especialidades"
    )

    class Meta:

        ordering = [
            "-fecha_desactivacion",
            "-id"
        ]

    def __str__(self):

        return f"{self.coach_id} - {self.nombre}"