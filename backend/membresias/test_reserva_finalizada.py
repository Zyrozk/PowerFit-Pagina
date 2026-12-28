from datetime import date, time, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from membresias.servicios_horarios import inicio_clase, fin_clase, puede_reservar_hasta
from membresias.views import validar_clase


class ReservaClaseFinalizadaTests(SimpleTestCase):
    def test_clase_corta_no_admite_reservas_desde_el_fin(self):
        clase = SimpleNamespace(fecha=date(2026, 12, 28), hora_inicio=time(10),
                               hora_fin=time(10, 15), activa=True)
        self.assertTrue(puede_reservar_hasta(clase, fin_clase(clase) - timedelta(seconds=1)))
        self.assertFalse(puede_reservar_hasta(clase, fin_clase(clase)))
        with patch("membresias.views.timezone.now", return_value=fin_clase(clase)):
            with self.assertRaisesMessage(ValidationError, "La clase ya finalizó"):
                validar_clase(clase)

    def test_clase_normal_conserva_veinte_minutos(self):
        clase = SimpleNamespace(fecha=date(2026, 12, 28), hora_inicio=time(10),
                               hora_fin=time(10, 50), activa=True)
        inicio = inicio_clase(clase)
        self.assertTrue(puede_reservar_hasta(clase, inicio + timedelta(minutes=20)))
        self.assertFalse(puede_reservar_hasta(clase, inicio + timedelta(minutes=20, seconds=1)))
