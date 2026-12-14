import os
from pathlib import Path
from unittest.mock import patch

import numpy as np

from cryptography.fernet import Fernet

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APIClient

from .models import (
    RegistroFacial,
    DesafioEnrolamientoUtilizado,
)

from .servicios_faciales import (
    generar_vector_facial,
    obtener_vector_facial,
    verificar_imagen_facial,
)

from .servicios_secuencia_facial import DIRECCIONES_VALIDAS


Usuario = get_user_model()


@override_settings(
    POWERFIT_FERNET_KEY=Fernet.generate_key().decode("utf-8")
)

@override_settings(ENROLAMIENTO_PRUEBA_VIDA_OBLIGATORIA=True)

class PruebaEnrolamientoReal(TestCase):

    def setUp(self):
        self.cliente = APIClient()

        self.duena = Usuario.objects.create_user(
            username="duena_prueba_real",
            email="duena_real@test.local",
            password="ClavePrueba123!",
            rol="DUENA",
        )

        self.socio = Usuario.objects.create_user(
            username="socio_prueba_real",
            email="socio_real@test.local",
            password="ClavePrueba123!",
            rol="SOCIO",
        )

        ahora = timezone.now()

        self.registro = RegistroFacial.objects.create(
            socio=self.socio,
            consentimiento_otorgado=True,
            consentimiento_confirmado_por_socio=True,
            fecha_consentimiento=ahora,
            fecha_confirmacion_socio=ahora,
            version_consentimiento="1.0",
            activo=False,
        )

        self.ruta = reverse("enrolamiento-facial")

        self.cliente.force_authenticate(
            user=self.duena
        )

    def cargar_archivo(self, ruta):
        archivo = Path(ruta)

        self.assertTrue(
            archivo.is_file(),
            f"No se encontro el archivo: {archivo}",
        )

        extension = archivo.suffix.lower()

        self.assertIn(
            extension,
            [".jpg", ".jpeg", ".png"],
        )

        tipo = (
            "image/png"
            if extension == ".png"
            else "image/jpeg"
        )

        return SimpleUploadedFile(
            archivo.name,
            archivo.read_bytes(),
            content_type=tipo,
        )

    def cargar_imagen(self):
        ruta = os.environ.get(
            "POWERFIT_IMAGEN_PRUEBA"
        )

        if not ruta:
            self.skipTest(
                "POWERFIT_IMAGEN_PRUEBA no configurada."
            )

        return self.cargar_archivo(ruta)

    def cargar_fotogramas_reales(self):
        ruta = os.environ.get(
            "POWERFIT_FOTOGRAMAS_PRUEBA"
        )

        if not ruta:
            self.skipTest(
                "POWERFIT_FOTOGRAMAS_PRUEBA no configurada."
            )

        carpeta = Path(ruta)

        self.assertTrue(
            carpeta.is_dir(),
            "No se encontro la carpeta de fotogramas.",
        )

        archivos = sorted(
            archivo
            for archivo in carpeta.iterdir()
            if archivo.is_file()
            and archivo.suffix.lower()
            in [".jpg", ".jpeg", ".png"]
        )

        self.assertGreaterEqual(
            len(archivos),
            5,
        )

        self.assertLessEqual(
            len(archivos),
            30,
        )

        return [
            self.cargar_archivo(archivo)
            for archivo in archivos
        ]

    def generar_desafio(self):
        respuesta = self.cliente.post(
            self.ruta,
            {
                "accion": "generar_desafio",
                "socio_id": self.socio.id,
            },
            format="multipart",
        )

        self.assertEqual(
            respuesta.status_code,
            200,
            respuesta.data,
        )

        self.assertIn(
            "token_desafio",
            respuesta.data,
        )

        return respuesta.data

    def comprobar_registro_inactivo(self):
        self.registro.refresh_from_db()
        self.socio.refresh_from_db()

        self.assertFalse(
            self.registro.activo
        )

        self.assertFalse(
            self.socio.reconocimiento_facial_habilitado
        )

        self.assertIsNone(
            self.registro.datos_biometricos_cifrados
        )

        self.assertIsNone(
            self.registro.fecha_enrolamiento
        )

        self.assertEqual(
            DesafioEnrolamientoUtilizado.objects.count(),
            0,
        )

    def test_generacion_vector_fotografia_real(self):
        vector = generar_vector_facial(
            self.cargar_imagen()
        )

        self.assertEqual(
            np.asarray(vector).shape,
            (128,),
        )

        self.assertTrue(
            np.all(np.isfinite(vector))
        )

        print("\nVECTOR FACIAL REAL: OK")
        print("Dimensiones del vector:", len(vector))

    def test_fotografia_real_sin_desafio_rechazada(self):
        respuesta = self.cliente.post(
            self.ruta,
            {
                "socio_id": self.socio.id,
                "imagen": self.cargar_imagen(),
            },
            format="multipart",
        )

        self.assertEqual(
            respuesta.status_code,
            400,
            respuesta.data,
        )

        self.comprobar_registro_inactivo()

        print("\nFOTOGRAFIA SIN DESAFIO: RECHAZADA")
        print("Estado HTTP:", respuesta.status_code)

    def test_fotografia_estatica_repetida_rechazada(self):
        imagen = self.cargar_imagen()

        vector = generar_vector_facial(imagen)

        self.assertEqual(
            np.asarray(vector).shape,
            (128,),
        )

        imagen.seek(0)

        desafio = self.generar_desafio()

        fotogramas = [
            self.cargar_imagen()
            for _ in range(15)
        ]

        respuesta = self.cliente.post(
            self.ruta,
            {
                "socio_id": self.socio.id,
                "imagen": imagen,
                "token_desafio": desafio["token_desafio"],
                "fotogramas": fotogramas,
            },
            format="multipart",
        )

        self.assertEqual(
            respuesta.status_code,
            400,
            respuesta.data,
        )

        self.comprobar_registro_inactivo()

        print("\nFOTOGRAFIA ESTATICA: RECHAZADA")
        print("Estado HTTP:", respuesta.status_code)
        print("Respuesta:", respuesta.data)

    def test_enrolamiento_con_secuencia_real(self):
        fotogramas = self.cargar_fotogramas_reales()

        direccion = os.environ.get(
            "POWERFIT_DIRECCION_PRUEBA"
        )

        self.assertIn(
            direccion,
            DIRECCIONES_VALIDAS,
            "Debe configurar una direccion valida.",
        )

        imagen = self.cargar_imagen()

        with patch(
            "usuarios.servicios_enrolamiento_facial.secrets.choice",
            return_value=direccion,
        ):
            desafio = self.generar_desafio()

        self.assertEqual(
            desafio["direccion"],
            direccion,
        )

        respuesta = self.cliente.post(
            self.ruta,
            {
                "socio_id": self.socio.id,
                "imagen": imagen,
                "token_desafio": desafio["token_desafio"],
                "fotogramas": fotogramas,
            },
            format="multipart",
        )

        self.assertEqual(
            respuesta.status_code,
            201,
            respuesta.data,
        )

        self.registro.refresh_from_db()
        self.socio.refresh_from_db()

        self.assertTrue(
            self.registro.activo
        )

        self.assertTrue(
            self.socio.reconocimiento_facial_habilitado
        )

        self.assertIsNotNone(
            self.registro.datos_biometricos_cifrados
        )

        self.assertIsNotNone(
            self.registro.fecha_enrolamiento
        )

        self.assertEqual(
            self.registro.registrado_por_id,
            self.duena.id,
        )

        self.assertEqual(
            DesafioEnrolamientoUtilizado.objects.count(),
            1,
        )

        vector = obtener_vector_facial(
            self.registro
        )

        self.assertEqual(
            vector.shape,
            (128,),
        )

        self.assertTrue(
            np.all(np.isfinite(vector))
        )

        resultado = verificar_imagen_facial(
            self.registro,
            self.cargar_imagen(),
        )

        self.assertTrue(
            resultado["coincidencia"]
        )

        self.assertNotIn(
            "datos_biometricos_cifrados",
            respuesta.data,
        )

        print("\nENROLAMIENTO FACIAL REAL: OK")
        print("Estado HTTP:", respuesta.status_code)
        print("Registro activo:", self.registro.activo)

        print(
            "Reconocimiento habilitado:",
            self.socio.reconocimiento_facial_habilitado,
        )

        print(
            "Dimensiones del vector:",
            len(vector),
        )

        print(
            "Datos cifrados:",
            bool(self.registro.datos_biometricos_cifrados),
        )

        print(
            "Coincidencia facial:",
            resultado["coincidencia"],
        )

        print(
            "Distancia facial:",
            resultado["distancia"],
        )

        print(
            "Tolerancia:",
            resultado["tolerancia"],
        )