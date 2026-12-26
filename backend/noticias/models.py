from django.db import models


class Publicacion(models.Model):

    class Codigo(models.TextChoices):
        NOTICIA = "NOTICIA", "Noticia de la semana"
        HORARIO = "HORARIO", "Horario"
        HIDRATACION_1 = "HIDRATACION_1", "Hidratación 1"
        HIDRATACION_2 = "HIDRATACION_2", "Hidratación 2"
        HIDRATACION_3 = "HIDRATACION_3", "Hidratación 3"
        HIDRATACION_4 = "HIDRATACION_4", "Hidratación 4"
        HIDRATACION_5 = "HIDRATACION_5", "Hidratación 5"
        VALORES = "VALORES", "Valores"

    codigo = models.CharField(
        max_length=20,
        choices=Codigo.choices,
        primary_key=True
    )

    titulo = models.CharField(
        max_length=150
    )

    descripcion = models.TextField(
        max_length=1000,
        blank=True,
        default=""
    )

    imagen = models.ImageField(
        upload_to="noticias/",
        blank=True,
        default=""
    )

    orden = models.PositiveSmallIntegerField(
        unique=True
    )

    fecha_actualizacion = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["orden"]
        verbose_name = "Publicación"
        verbose_name_plural = "Publicaciones"

    def __str__(self):
        return self.titulo