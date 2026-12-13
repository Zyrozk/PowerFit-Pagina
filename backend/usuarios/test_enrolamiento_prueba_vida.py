from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .models import DesafioEnrolamientoUtilizado

from .servicios_enrolamiento_facial import (
    generar_desafio_enrolamiento,
    validar_desafio_enrolamiento,
    consumir_desafio_enrolamiento,
    VIGENCIA_DESAFIO,
)

from .servicios_secuencia_facial import DIRECCIONES_VALIDAS


class PruebasDesafioEnrolamiento(TestCase):

    def setUp(self):
        self.socio_id = 100
        self.duena_id = 200
        self.fecha_consentimiento = timezone.now()

    def generar_desafio(self):
        return generar_desafio_enrolamiento(
            socio_id=self.socio_id,
            duena_id=self.duena_id,
            fecha_consentimiento=self.fecha_consentimiento,
        )

    def validar_desafio(self, token):
        return validar_desafio_enrolamiento(
            token=token,
            socio_id=self.socio_id,
            duena_id=self.duena_id,
            fecha_consentimiento=self.fecha_consentimiento,
        )

    def test_generacion_desafio_correcta(self):
        desafio = self.generar_desafio()

        self.assertIn("token_desafio", desafio)
        self.assertIn("direccion", desafio)
        self.assertIn("secuencia", desafio)
        self.assertIn("instrucciones", desafio)

        self.assertIn(
            desafio["direccion"],
            DIRECCIONES_VALIDAS,
        )

        self.assertEqual(
            desafio["vigencia_segundos"],
            VIGENCIA_DESAFIO,
        )

        self.assertEqual(
            len(desafio["instrucciones"]),
            5,
        )

        self.assertEqual(
            len(desafio["secuencia"]),
            5,
        )

    def test_desafio_valido(self):
        desafio = self.generar_desafio()

        datos = self.validar_desafio(
            desafio["token_desafio"]
        )

        self.assertEqual(
            datos["socio_id"],
            self.socio_id,
        )

        self.assertEqual(
            datos["duena_id"],
            self.duena_id,
        )

        self.assertEqual(
            datos["direccion"],
            desafio["direccion"],
        )

        self.assertEqual(
            datos["fecha_consentimiento"],
            self.fecha_consentimiento.isoformat(),
        )

        self.assertTrue(datos["nonce"])

    def test_desafios_tienen_identificadores_diferentes(self):
        primero = self.generar_desafio()
        segundo = self.generar_desafio()

        datos_primero = self.validar_desafio(
            primero["token_desafio"]
        )

        datos_segundo = self.validar_desafio(
            segundo["token_desafio"]
        )

        self.assertNotEqual(
            datos_primero["nonce"],
            datos_segundo["nonce"],
        )

    def test_generacion_sin_consentimiento(self):
        with self.assertRaises(ValueError):
            generar_desafio_enrolamiento(
                socio_id=self.socio_id,
                duena_id=self.duena_id,
                fecha_consentimiento=None,
            )

    def test_desafio_vacio(self):
        with self.assertRaises(ValueError):
            self.validar_desafio("")

    def test_desafio_nulo(self):
        with self.assertRaises(ValueError):
            self.validar_desafio(None)

    def test_desafio_tipo_invalido(self):
        with self.assertRaises(ValueError):
            self.validar_desafio(123456)

    def test_desafio_alterado(self):
        desafio = self.generar_desafio()

        token_alterado = (
            desafio["token_desafio"] + "alterado"
        )

        with self.assertRaises(ValueError):
            self.validar_desafio(token_alterado)

    def test_desafio_firma_invalida(self):
        with self.assertRaises(ValueError):
            self.validar_desafio(
                "token.falso.invalido"
            )

    def test_desafio_expirado(self):
        with patch(
            "django.core.signing.time.time",
            return_value=1000000,
        ):
            desafio = self.generar_desafio()

        with patch(
            "django.core.signing.time.time",
            return_value=1000000 + VIGENCIA_DESAFIO + 1,
        ):
            with self.assertRaisesRegex(
                ValueError,
                "expirado",
            ):
                self.validar_desafio(
                    desafio["token_desafio"]
                )

    def test_desafio_otro_socio(self):
        desafio = self.generar_desafio()

        with self.assertRaisesRegex(
            ValueError,
            "socio seleccionado",
        ):
            validar_desafio_enrolamiento(
                token=desafio["token_desafio"],
                socio_id=self.socio_id + 1,
                duena_id=self.duena_id,
                fecha_consentimiento=self.fecha_consentimiento,
            )

    def test_desafio_otra_duena(self):
        desafio = self.generar_desafio()

        with self.assertRaisesRegex(
            ValueError,
            "cuenta autorizada",
        ):
            validar_desafio_enrolamiento(
                token=desafio["token_desafio"],
                socio_id=self.socio_id,
                duena_id=self.duena_id + 1,
                fecha_consentimiento=self.fecha_consentimiento,
            )

    def test_desafio_consentimiento_modificado(self):
        desafio = self.generar_desafio()

        nueva_fecha = (
            self.fecha_consentimiento
            + timedelta(seconds=10)
        )

        with self.assertRaisesRegex(
            ValueError,
            "consentimiento facial ha cambiado",
        ):
            validar_desafio_enrolamiento(
                token=desafio["token_desafio"],
                socio_id=self.socio_id,
                duena_id=self.duena_id,
                fecha_consentimiento=nueva_fecha,
            )

    def test_desafio_consentimiento_eliminado(self):
        desafio = self.generar_desafio()

        with self.assertRaises(ValueError):
            validar_desafio_enrolamiento(
                token=desafio["token_desafio"],
                socio_id=self.socio_id,
                duena_id=self.duena_id,
                fecha_consentimiento=None,
            )

    def test_consumir_desafio_correctamente(self):
        desafio = self.generar_desafio()

        datos = consumir_desafio_enrolamiento(
            token=desafio["token_desafio"],
            socio_id=self.socio_id,
            duena_id=self.duena_id,
            fecha_consentimiento=self.fecha_consentimiento,
        )

        self.assertTrue(
            DesafioEnrolamientoUtilizado.objects.filter(
                nonce=datos["nonce"]
            ).exists()
        )

        self.assertEqual(
            DesafioEnrolamientoUtilizado.objects.count(),
            1,
        )

    def test_desafio_consumido_no_puede_validarse(self):
        desafio = self.generar_desafio()

        consumir_desafio_enrolamiento(
            token=desafio["token_desafio"],
            socio_id=self.socio_id,
            duena_id=self.duena_id,
            fecha_consentimiento=self.fecha_consentimiento,
        )

        with self.assertRaisesRegex(
            ValueError,
            "ya fue utilizada",
        ):
            self.validar_desafio(
                desafio["token_desafio"]
            )

    def test_desafio_no_puede_consumirse_dos_veces(self):
        desafio = self.generar_desafio()

        argumentos = {
            "token": desafio["token_desafio"],
            "socio_id": self.socio_id,
            "duena_id": self.duena_id,
            "fecha_consentimiento": self.fecha_consentimiento,
        }

        consumir_desafio_enrolamiento(
            **argumentos
        )

        with self.assertRaises(ValueError):
            consumir_desafio_enrolamiento(
                **argumentos
            )

        self.assertEqual(
            DesafioEnrolamientoUtilizado.objects.count(),
            1,
        )

    def test_nuevo_desafio_despues_de_consumir_otro(self):
        primero = self.generar_desafio()

        consumir_desafio_enrolamiento(
            token=primero["token_desafio"],
            socio_id=self.socio_id,
            duena_id=self.duena_id,
            fecha_consentimiento=self.fecha_consentimiento,
        )

        segundo = self.generar_desafio()

        datos = self.validar_desafio(
            segundo["token_desafio"]
        )

        self.assertTrue(datos["nonce"])

        self.assertFalse(
            DesafioEnrolamientoUtilizado.objects.filter(
                nonce=datos["nonce"]
            ).exists()
        )

    def test_validar_no_consume_desafio(self):
        desafio = self.generar_desafio()

        self.validar_desafio(
            desafio["token_desafio"]
        )

        self.validar_desafio(
            desafio["token_desafio"]
        )

        self.assertEqual(
            DesafioEnrolamientoUtilizado.objects.count(),
            0,
        )