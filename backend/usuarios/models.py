
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.conf import settings


class Usuario(AbstractUser):

    email = models.EmailField(
        "correo electrónico",
        unique=True,
        blank=False
    )

    class Rol(models.TextChoices):
        SOCIO = "SOCIO", "Socio"
        COACH = "COACH", "Coach"
        DUENA = "DUENA", "Dueña"

    rol = models.CharField(
        max_length=10,
        choices=Rol.choices,
        default=Rol.SOCIO
    )

    reconocimiento_facial_habilitado = models.BooleanField(
        default=False
    )

    telefono = models.CharField(
        max_length=15,
        blank=True,
        default=""
    )

    foto_perfil = models.ImageField(
        upload_to="perfiles/",
        null=True,
        blank=True
    )

    especialidades = models.JSONField(
        default=list,
        blank=True
    )

    def __str__(self):
        return f"{self.username} - {self.get_rol_display()}"


class RegistroFacial(models.Model):

    socio = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="registro_facial"
    )

    fecha_registro = models.DateTimeField(
        auto_now_add=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    activo = models.BooleanField(
        default=False
    )

    consentimiento_otorgado = models.BooleanField(
        default=False
    )

    fecha_consentimiento = models.DateTimeField(
        null=True,
        blank=True
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enrolamientos_realizados"
    )

    version_consentimiento = models.CharField(
        max_length=20,
        blank=True,
        default=""
    )

    consentimiento_confirmado_por_socio = models.BooleanField(
        default=False
    )

    fecha_confirmacion_socio = models.DateTimeField(
        null=True,
        blank=True
    )

    fecha_revocacion = models.DateTimeField(
        null=True,
        blank=True
    )

    datos_biometricos_cifrados = models.BinaryField(
        null=True,
        blank=True
    )

    fecha_enrolamiento = models.DateTimeField(
        null=True,
        blank=True
    )

    def __str__(self):
        return f"Registro facial de {self.socio.username}"


class RegistroIMC(models.Model):
    socio = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="registros_imc"
    )

    peso = models.DecimalField(
        max_digits=6,
        decimal_places=2
    )

    altura = models.DecimalField(
        max_digits=5,
        decimal_places=2
    )

    imc = models.DecimalField(
        max_digits=5,
        decimal_places=2
    )

    clasificacion = models.CharField(
        max_length=30
    )

    fecha_registro = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-fecha_registro", "-id"]

    def __str__(self):
        return f"IMC de {self.socio.username} - {self.fecha_registro}"


class FichaSalud(models.Model):
    socio = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ficha_salud"
    )

    tiene_limitacion = models.BooleanField()

    descripcion_limitacion = models.TextField(
        blank=True,
        default=""
    )

    informacion_adicional = models.TextField(
        blank=True,
        default=""
    )

    nombre_emergencia = models.CharField(
        max_length=150
    )

    telefono_emergencia = models.CharField(
        max_length=20
    )

    relacion_emergencia = models.CharField(
        max_length=100
    )

    declaracion_aceptada = models.BooleanField(
        default=False
    )

    fecha_creacion = models.DateTimeField(
        auto_now_add=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return f"Ficha de salud de {self.socio.username}"


class DesafioEnrolamientoUtilizado(models.Model):
    nonce = models.CharField(
        max_length=64,
        unique=True,
        editable=False
    )

    fecha_utilizacion = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        verbose_name = "Desafío de enrolamiento utilizado"
        verbose_name_plural = "Desafíos de enrolamiento utilizados"

    def __str__(self):
        return f"Desafío utilizado: {self.id}"
