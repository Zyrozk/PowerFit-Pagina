from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse

from rest_framework.test import APITestCase

from .models import DatosBancarios


Usuario = get_user_model()


class DatosBancariosTest(APITestCase):

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

        self.duena = Usuario.objects.create_user(
            username="duena_banco",
            email="duena_banco@example.test",
            password="ClavePrueba123!",
            rol="DUENA"
        )

        self.socio = Usuario.objects.create_user(
            username="socio_banco",
            email="socio_banco@example.test",
            password="ClavePrueba123!",
            rol="SOCIO"
        )

        self.coach = Usuario.objects.create_user(
            username="coach_banco",
            email="coach_banco@example.test",
            password="ClavePrueba123!",
            rol="COACH"
        )

        self.url = reverse("datos-bancarios")

        self.datos = {
            "banco": "Banco de prueba",
            "titular": "Titular de prueba",
            "rut": "12.345.678-5",
            "tipo_cuenta": "CORRIENTE",
            "numero_cuenta": "0001234567",
            "correo": "pagos@example.test",
            "contrasena_actual": "ClavePrueba123!",
        }

        self.client.force_authenticate(
            user=self.duena
        )

    def guardar(self):
        return self.client.put(
            self.url,
            self.datos,
            format="json"
        )

    def test_sin_configuracion(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.data["configurado"])
        self.assertIsNone(respuesta.data["datos"])

    def test_duena_puede_configurar(self):
        respuesta = self.guardar()

        self.assertEqual(
            respuesta.status_code,
            200,
            respuesta.data
        )

        self.assertTrue(respuesta.data["configurado"])

        datos = DatosBancarios.objects.get(pk=1)

        self.assertEqual(
            datos.actualizado_por,
            self.duena
        )

        self.assertEqual(
            datos.numero_cuenta,
            "0001234567"
        )

        self.assertNotIn(
            "contrasena_actual",
            respuesta.data["datos"]
        )

    def test_duena_puede_actualizar(self):
        self.guardar()

        self.datos["banco"] = "Otro banco"

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 200)

        self.assertEqual(
            DatosBancarios.objects.count(),
            1
        )

        self.assertEqual(
            DatosBancarios.objects.get(pk=1).banco,
            "Otro banco"
        )

    def test_socio_puede_consultar(self):
        self.guardar()

        self.client.force_authenticate(
            user=self.socio
        )

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.data["configurado"])

    def test_coach_puede_consultar(self):
        self.guardar()

        self.client.force_authenticate(
            user=self.coach
        )

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.data["configurado"])

    def test_socio_no_puede_modificar(self):
        self.client.force_authenticate(
            user=self.socio
        )

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 403)

    def test_coach_no_puede_modificar(self):
        self.client.force_authenticate(
            user=self.coach
        )

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 403)

    def test_usuario_no_autenticado(self):
        self.client.force_authenticate(user=None)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 401)

    def test_contrasena_incorrecta(self):
        self.datos["contrasena_actual"] = "Incorrecta"

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 400)

        self.assertFalse(
            DatosBancarios.objects.exists()
        )

    def test_rut_invalido(self):
        self.datos["rut"] = "12.345.678-0"

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 400)

    def test_numero_cuenta_invalido(self):
        self.datos["numero_cuenta"] = "ABC123"

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 400)

    def test_correo_invalido(self):
        self.datos["correo"] = "correo_invalido"

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 400)

    def test_tipo_cuenta_invalido(self):
        self.datos["tipo_cuenta"] = "INVALIDO"

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 400)

    def test_campo_obligatorio(self):
        self.datos["titular"] = ""

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 400)

    def test_limite_de_intentos(self):
        self.datos["contrasena_actual"] = "Incorrecta"

        for _ in range(5):
            respuesta = self.guardar()
            self.assertEqual(respuesta.status_code, 400)

        respuesta = self.guardar()

        self.assertEqual(respuesta.status_code, 429)

    def test_datos_no_almacenados_en_cache_http(self):
        respuesta = self.client.get(self.url)

        self.assertIn(
            "no-store",
            respuesta["Cache-Control"]
        )