from io import BytesIO

from PIL import Image

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import (
    SimpleUploadedFile,
)
from django.test import TestCase
from django.urls import reverse

from rest_framework.test import APIClient

from .models import Publicacion


Usuario = get_user_model()


class NoticiasTest(TestCase):

    def setUp(self):

        self.cliente = APIClient()

        self.duena = Usuario.objects.create_user(
            username="duena_noticias",
            email="duena_noticias@test.local",
            password="ClavePrueba123!",
            rol="DUENA"
        )

        self.coach = Usuario.objects.create_user(
            username="coach_noticias",
            email="coach_noticias@test.local",
            password="ClavePrueba123!",
            rol="COACH"
        )

        self.socio = Usuario.objects.create_user(
            username="socio_noticias",
            email="socio_noticias@test.local",
            password="ClavePrueba123!",
            rol="SOCIO"
        )

        self.url_listado = reverse(
            "noticias-listado"
        )

        self.url_actualizar = reverse(
            "noticias-actualizar",
            kwargs={
                "codigo": "NOTICIA"
            }
        )

    def crear_imagen(self):

        contenido = BytesIO()

        Image.new(
            "RGB",
            (500, 500),
            "green"
        ).save(
            contenido,
            format="JPEG"
        )

        return SimpleUploadedFile(
            "noticia.jpg",
            contenido.getvalue(),
            content_type="image/jpeg"
        )

    def test_publicaciones_iniciales(self):

        self.assertEqual(
            Publicacion.objects.count(),
            8
        )

    def test_listado_publico(self):

        respuesta = self.cliente.get(
            self.url_listado
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

        self.assertEqual(
            len(respuesta.data),
            8
        )

    def test_listado_ordenado(self):

        respuesta = self.cliente.get(
            self.url_listado
        )

        self.assertEqual(
            respuesta.data[0]["codigo"],
            "NOTICIA"
        )

        self.assertEqual(
            respuesta.data[-1]["codigo"],
            "VALORES"
        )

    def test_duena_actualiza_titulo(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "titulo": "Nueva noticia"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

        self.assertEqual(
            Publicacion.objects.get(
                codigo="NOTICIA"
            ).titulo,
            "Nueva noticia"
        )

    def test_duena_actualiza_descripcion(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "descripcion": "Nuevo contenido"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

    def test_duena_actualiza_imagen(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "imagen": self.crear_imagen()
            },
            format="multipart"
        )

        self.assertEqual(
            respuesta.status_code,
            200,
            respuesta.data
        )

        publicacion = Publicacion.objects.get(
            codigo="NOTICIA"
        )

        self.assertTrue(
            bool(publicacion.imagen)
        )

        self.assertIsNotNone(
            respuesta.data["imagen_url"]
        )

    def test_coach_no_puede_actualizar(self):

        self.cliente.force_authenticate(
            user=self.coach
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "titulo": "Cambio no autorizado"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            403
        )

    def test_socio_no_puede_actualizar(self):

        self.cliente.force_authenticate(
            user=self.socio
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "titulo": "Cambio no autorizado"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            403
        )

    def test_usuario_no_autenticado(self):

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "titulo": "Cambio no autorizado"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            401
        )

    def test_titulo_vacio(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "titulo": ""
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

    def test_archivo_invalido(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        archivo = SimpleUploadedFile(
            "archivo.txt",
            b"Contenido no valido",
            content_type="text/plain"
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "imagen": archivo
            },
            format="multipart"
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

    def test_imagen_demasiado_grande(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        archivo = SimpleUploadedFile(
            "imagen.jpg",
            b"a" * (10 * 1024 * 1024 + 1),
            content_type="image/jpeg"
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "imagen": archivo
            },
            format="multipart"
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

    def test_publicacion_inexistente(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            "/api/noticias/INEXISTENTE/",
            {
                "titulo": "Nueva publicación"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            404
        )

    def test_conservar_imagen_al_actualizar_titulo(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "imagen": self.crear_imagen()
            },
            format="multipart"
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

        imagen_anterior = Publicacion.objects.get(
            codigo="NOTICIA"
        ).imagen.name

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {
                "titulo": "Título actualizado"
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

        self.assertEqual(
            Publicacion.objects.get(
                codigo="NOTICIA"
            ).imagen.name,
            imagen_anterior
        )

    def test_actualizacion_sin_datos(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            self.url_actualizar,
            {},
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )