from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from rest_framework import serializers

from .models import Publicacion


class PublicacionSerializer(serializers.ModelSerializer):

    etiqueta = serializers.CharField(
        source="get_codigo_display",
        read_only=True
    )

    imagen_url = serializers.SerializerMethodField()

    imagen = serializers.FileField(
        write_only=True,
        required=False,
        allow_empty_file=False
    )

    class Meta:
        model = Publicacion

        fields = [
            "codigo",
            "etiqueta",
            "titulo",
            "descripcion",
            "imagen",
            "imagen_url",
            "orden",
            "fecha_actualizacion",
        ]

        read_only_fields = [
            "codigo",
            "etiqueta",
            "imagen_url",
            "orden",
            "fecha_actualizacion",
        ]

    def get_imagen_url(self, obj):
        if not obj.imagen:
            return None

        url = obj.imagen.url

        request = self.context.get("request")

        if request:
            return request.build_absolute_uri(url)

        return url

    def validate_titulo(self, valor):
        valor = valor.strip()

        if not valor:
            raise serializers.ValidationError(
                "Debes ingresar un título."
            )

        return valor

    def validate_descripcion(self, valor):
        return valor.strip()

    def validate_imagen(self, archivo):

        limite = 10 * 1024 * 1024

        if archivo.size > limite:
            raise serializers.ValidationError(
                "La imagen no puede superar los 10 MB."
            )

        try:
            archivo.seek(0)

            with Image.open(archivo) as original:

                if original.format not in (
                    "JPEG",
                    "PNG",
                    "WEBP",
                ):
                    raise serializers.ValidationError(
                        "Solo se permiten imágenes JPG, PNG o WEBP."
                    )

                ancho, alto = original.size

                if ancho < 100 or alto < 100:
                    raise serializers.ValidationError(
                        "La imagen debe tener al menos 100 x 100 píxeles."
                    )

                if ancho * alto > 25000000:
                    raise serializers.ValidationError(
                        "La resolución de la imagen es demasiado alta."
                    )

                imagen = ImageOps.exif_transpose(
                    original
                )

                imagen.thumbnail(
                    (3000, 3000),
                    Image.Resampling.LANCZOS
                )

                if (
                    imagen.mode in ("RGBA", "LA")
                    or "transparency" in imagen.info
                ):
                    imagen = imagen.convert("RGBA")

                    fondo = Image.new(
                        "RGB",
                        imagen.size,
                        "white"
                    )

                    fondo.paste(
                        imagen,
                        mask=imagen.getchannel("A")
                    )

                    imagen = fondo

                else:
                    imagen = imagen.convert("RGB")

                contenido = BytesIO()

                imagen.save(
                    contenido,
                    format="JPEG",
                    quality=92,
                    optimize=True
                )

                return ContentFile(
                    contenido.getvalue(),
                    name=f"{uuid4().hex}.jpg"
                )

        except serializers.ValidationError:
            raise

        except (
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
        ) as error:
            raise serializers.ValidationError(
                "El archivo seleccionado no es una imagen válida."
            ) from error