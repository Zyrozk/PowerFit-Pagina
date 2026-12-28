from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from pagos.models import Bebida
from usuarios.models import Usuario


class CatalogoBebidasTests(TestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        configuracion = override_settings(
            MEDIA_ROOT=media.name,
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
        )
        configuracion.enable()
        self.addCleanup(configuracion.disable)
        self.duena = Usuario.objects.create_user(
            username="catalogo_duena", email="catalogo-duena@example.com", password="test", rol="DUENA"
        )
        self.socio = Usuario.objects.create_user(
            username="catalogo_socio", email="catalogo-socio@example.com", password="test", rol="SOCIO"
        )
        self.coach = Usuario.objects.create_user(
            username="catalogo_coach", email="catalogo-coach@example.com", password="test", rol="COACH"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.duena)

    def imagen(self, color="red"):
        salida = BytesIO()
        Image.new("RGB", (180, 120), color=color).save(salida, format="PNG")
        return SimpleUploadedFile("bebida.png", salida.getvalue(), content_type="image/png")

    def crear(self):
        respuesta = self.client.post(
            "/api/pagos/bebidas/administrar/",
            {"nombre": "Agua", "precio_clp": 1000, "stock": 5, "activa": True,
             "descripcion": "Agua sin gas", "imagen": self.imagen()},
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["descripcion"], "Agua sin gas")
        self.assertTrue(respuesta.data["imagen_url"])
        return Bebida.objects.get(pk=respuesta.data["id"])

    def test_creacion_catalogo_y_descarga_autorizada(self):
        bebida = self.crear()
        ruta = f"/api/pagos/bebidas/{bebida.pk}/imagen/"
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.get(ruta).status_code, (401, 403))
        for usuario in (self.socio, self.coach):
            self.client.force_authenticate(usuario)
            catalogo = self.client.get("/api/pagos/bebidas/")
            self.assertEqual(catalogo.status_code, 200)
            self.assertEqual(catalogo.data[0]["descripcion"], "Agua sin gas")
            respuesta = self.client.get(ruta)
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta["Content-Type"], "image/jpeg")
            with Image.open(BytesIO(b"".join(respuesta.streaming_content))) as foto:
                self.assertEqual(foto.format, "JPEG")
            respuesta.close()
            self.assertEqual(self.client.patch(
                f"/api/pagos/bebidas/administrar/{bebida.pk}/",
                {"descripcion": "No permitido"}, format="json",
            ).status_code, 403)
        bebida.activa = False
        bebida.save(update_fields=["activa"])
        self.assertEqual(self.client.get(ruta).status_code, 404)
        self.client.force_authenticate(self.duena)
        respuesta = self.client.get(ruta)
        self.assertEqual(respuesta.status_code, 200)
        respuesta.close()

    def test_edicion_conserva_imagen_y_stock_y_permite_reemplazar_o_quitar(self):
        bebida = self.crear()
        ruta = f"/api/pagos/bebidas/administrar/{bebida.pk}/"
        original = bebida.imagen.name
        respuesta = self.client.patch(ruta, {"descripcion": "Nueva descripción"}, format="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        bebida.refresh_from_db()
        self.assertEqual(bebida.imagen.name, original)
        self.assertEqual(bebida.stock, 5)
        with self.captureOnCommitCallbacks(execute=True):
            respuesta = self.client.patch(ruta, {"imagen": self.imagen("blue")}, format="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        bebida.refresh_from_db()
        self.assertNotEqual(bebida.imagen.name, original)
        self.assertFalse(bebida.imagen.storage.exists(original))
        nueva = bebida.imagen.name
        with self.captureOnCommitCallbacks(execute=True):
            respuesta = self.client.patch(ruta, {"eliminar_imagen": True}, format="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        bebida.refresh_from_db()
        self.assertFalse(bebida.imagen)
        self.assertFalse(bebida.imagen.storage.exists(nueva))

    def test_imagen_invalida_y_descripcion_larga_no_modifican_catalogo(self):
        bebida = self.crear()
        ruta = f"/api/pagos/bebidas/administrar/{bebida.pk}/"
        original = bebida.imagen.name
        for datos in (
            {"imagen": SimpleUploadedFile("falsa.png", b"no es imagen", content_type="image/png")},
            {"descripcion": "a" * 501},
            {"imagen": self.imagen(), "eliminar_imagen": True},
        ):
            respuesta = self.client.patch(ruta, datos, format="multipart")
            self.assertEqual(respuesta.status_code, 400, respuesta.data)
        bebida.refresh_from_db()
        self.assertEqual(bebida.imagen.name, original)
        self.assertEqual(bebida.descripcion, "Agua sin gas")

    def test_creacion_json_anterior_sigue_funcionando(self):
        respuesta = self.client.post(
            "/api/pagos/bebidas/administrar/",
            {"nombre": "Jugo", "precio_clp": 1500, "stock": 4, "activa": True},
            format="json",
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["descripcion"], "")
        self.assertIsNone(respuesta.data["imagen_url"])
