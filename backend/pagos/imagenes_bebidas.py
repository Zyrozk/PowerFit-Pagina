from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from rest_framework import serializers


def validar_imagen_bebida(archivo):
    if not archivo.size or archivo.size > 10 * 1024 * 1024:
        raise serializers.ValidationError("La imagen debe pesar hasta 10 MB.")
    try:
        archivo.seek(0)
        with Image.open(archivo) as original:
            if original.format not in ("JPEG", "PNG", "WEBP"):
                raise serializers.ValidationError("Usa una imagen JPG, PNG o WEBP.")
            ancho, alto = original.size
            if min(ancho, alto) < 100 or ancho * alto > 25_000_000:
                raise serializers.ValidationError(
                    "Usa una imagen de al menos 100 x 100 píxeles y de hasta 25 megapíxeles."
                )
            imagen = ImageOps.exif_transpose(original)
            imagen.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            imagen = imagen.convert("RGBA")
            fondo = Image.new("RGB", imagen.size, "white")
            fondo.paste(imagen, mask=imagen.getchannel("A"))
            salida = BytesIO()
            fondo.save(salida, format="JPEG", quality=88, optimize=True)
            return ContentFile(salida.getvalue(), name=f"{uuid4().hex}.jpg")
    except serializers.ValidationError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise serializers.ValidationError("El archivo no es una imagen válida.") from error
