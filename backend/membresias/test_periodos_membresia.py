from datetime import date, datetime, time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from clases.models import Clase, TipoClase
from pagos.models import Pago
from membresias.models import Membresia, PlanMembresia, Reserva, sumar_meses
from membresias.serializers import MembresiaSerializer, PlanMembresiaSerializer


class PeriodosMembresiaTests(TestCase):
    def setUp(self):
        usuario = get_user_model()
        self.socio = usuario.objects.create_user(
            username="socio_periodos", email="socio_periodos@example.com",
            password="PruebaSegura123!", rol="SOCIO",
        )
        self.coach = usuario.objects.create_user(
            username="coach_periodos", email="coach_periodos@example.com",
            password="PruebaSegura123!", rol="COACH",
        )
        self.duena = usuario.objects.create_user(
            username="duena_periodos", email="duena_periodos@example.com",
            password="PruebaSegura123!", rol="DUENA",
        )
        self.plan = PlanMembresia.objects.create(
            nombre="Trimestral prueba", clases=10, precio_clp=95000,
            duracion_meses=3,
        )
        self.tipo = TipoClase.objects.create(nombre="Clase para períodos")
        self.api = APIClient()
        self.api.force_authenticate(self.socio)
        self.inicio = date(2027, 1, 31)
        self.fin = date(2027, 4, 30)

    def ahora(self, fecha):
        return timezone.make_aware(
            datetime.combine(fecha, time(8)), timezone.get_current_timezone()
        )

    def clase(self, fecha, hora=18):
        return Clase.objects.create(
            tipo=self.tipo.codigo, fecha=fecha, hora_inicio=time(hora),
            hora_fin=time(hora + 1), coach=self.coach, cupos=17,
        )

    def activa(self, saldo=2):
        pago = Pago.objects.create(
            socio=self.socio, tipo_pago=Pago.TipoPago.MEMBRESIA,
            metodo_pago=Pago.MetodoPago.EFECTIVO_TARJETA,
            estado=Pago.EstadoPago.APROBADO, monto=95000,
        )
        return Membresia.objects.create(
            socio=self.socio, pago=pago, plan=self.plan.codigo,
            nombre_plan=self.plan.nombre, estado=Membresia.Estado.ACTIVA,
            clases_totales=30, clases_por_mes=10, duracion_meses=3,
            clases_restantes=saldo, fecha_aprobacion=self.ahora(self.inicio),
            fecha_vencimiento=self.fin,
        )

    def reservar(self, membresia, clase):
        return self.api.post("/api/membresias/reservas/crear/", {
            "clase_id": clase.pk, "modalidad": "MEMBRESIA",
            "membresia_id": membresia.pk,
        }, format="json")

    def test_limites_calendario_no_derivan_por_febrero(self):
        self.assertEqual(sumar_meses(self.inicio, 1), date(2027, 2, 28))
        self.assertEqual(sumar_meses(self.inicio, 2), date(2027, 3, 31))
        self.assertEqual(sumar_meses(self.inicio, 3), self.fin)
        self.assertEqual(sumar_meses(date(2028, 1, 31), 1), date(2028, 2, 29))

    def test_creacion_plan_valida_duracion_y_total(self):
        for meses in (0, 121):
            serializer = PlanMembresiaSerializer(data={
                "nombre": "Plan inválido", "precio_clp": 50000,
                "clases": 10, "duracion_meses": meses,
            })
            self.assertFalse(serializer.is_valid())
        self.assertEqual(PlanMembresiaSerializer(self.plan).data["clases_totales"], 30)

    def test_compra_captura_condiciones_aprobacion_anclada(self):
        datos = {
            "plan": self.plan.codigo, "metodo_pago": "EFECTIVO_TARJETA",
            "precio_esperado": 95000, "duracion_esperada": 3,
            "clases_por_mes_esperadas": 10,
        }
        with patch("django.utils.timezone.now", return_value=self.ahora(self.inicio)):
            respuesta = self.api.post("/api/membresias/comprar/", datos, format="json")
            self.assertEqual(respuesta.status_code, 201, respuesta.data)
            id_membresia = respuesta.data["id"]
            self.plan.clases = 20
            self.plan.duracion_meses = 1
            self.plan.precio_clp = 12345
            self.plan.save()
            self.api.force_authenticate(self.duena)
            respuesta = self.api.post(f"/api/membresias/{id_membresia}/resolver/", {
                "decision": "APROBAR",
                "boleta": SimpleUploadedFile("boleta.pdf", b"%PDF-1.4\n", "application/pdf"),
            }, format="multipart")
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            self.assertEqual(respuesta.data["clases_restantes"], 10)
            self.assertEqual(respuesta.data["clases_totales"], 30)
            self.assertEqual(respuesta.data["fecha_vencimiento"], "2027-04-30")
            self.assertEqual(respuesta.data["proxima_renovacion"], "2027-02-28")
            self.assertEqual(Membresia.objects.get(pk=id_membresia).pago.monto, 95000)

    def test_plan_multiple_sin_confirmar_condiciones_rechazado(self):
        respuesta = self.api.post("/api/membresias/comprar/", {
            "plan": self.plan.codigo, "metodo_pago": "EFECTIVO_TARJETA",
            "precio_esperado": 95000,
        }, format="json")
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(Membresia.objects.filter(socio=self.socio).exists())

    def test_renovacion_sin_acumulacion_ni_tarea_programada(self):
        membresia = self.activa()
        with patch("django.utils.timezone.now", return_value=self.ahora(date(2027, 2, 28))):
            self.assertEqual(MembresiaSerializer(membresia).data["clases_restantes"], 10)
            self.assertEqual(self.reservar(membresia, self.clase(date(2027, 3, 1))).status_code, 201)
            membresia.refresh_from_db()
            self.assertEqual(membresia.clases_restantes, 9)
            self.assertEqual(membresia.saldos_periodos_anteriores["0"], 2)
            self.assertEqual(membresia.periodo_cupos, 1)
            membresia.sincronizar_cupos()
            self.assertEqual(membresia.clases_restantes, 9)

    def test_reserva_periodo_futuro_no_consume_cupos(self):
        membresia = self.activa()
        with patch("django.utils.timezone.now", return_value=self.ahora(date(2027, 2, 27))):
            respuesta = self.reservar(membresia, self.clase(date(2027, 2, 28)))
            self.assertEqual(respuesta.status_code, 400)
        membresia.refresh_from_db()
        self.assertEqual(membresia.clases_restantes, 2)

    def test_devolucion_no_pasa_de_periodo_y_reversa_historica(self):
        membresia = self.activa()
        clase = self.clase(date(2027, 2, 27))
        reserva = Reserva.objects.create(socio=self.socio, clase=clase, membresia=membresia)
        with patch("django.utils.timezone.now", return_value=self.ahora(date(2027, 2, 27))):
            self.assertTrue(membresia.devolver_cupo(reserva))
            self.assertEqual(membresia.clases_restantes, 3)
            self.assertFalse(membresia.devolver_cupo(reserva))
        with patch("django.utils.timezone.now", return_value=self.ahora(date(2027, 3, 1))):
            self.assertTrue(membresia.revertir_cupo_devuelto(reserva))
            self.assertEqual(membresia.clases_restantes, 10)
            self.assertEqual(membresia.saldos_periodos_anteriores["0"], 2)
            self.assertFalse(membresia.devolver_cupo(reserva))
            self.assertEqual(membresia.clases_restantes, 10)

    def test_vencimiento_final_no_renueva(self):
        membresia = self.activa()
        with patch("django.utils.timezone.now", return_value=self.ahora(self.fin)):
            self.assertFalse(membresia.vigente)
            self.assertIsNone(membresia.proxima_renovacion)
            self.assertEqual(self.reservar(membresia, self.clase(self.fin)).status_code, 400)

    def test_cancelacion_por_api_devuelve_en_el_periodo_actual(self):
        membresia = self.activa()
        with patch("django.utils.timezone.now", return_value=self.ahora(date(2027, 2, 10))):
            clase = self.clase(date(2027, 2, 11))
            respuesta = self.reservar(membresia, clase)
            self.assertEqual(respuesta.status_code, 201, respuesta.data)
            reserva = Reserva.objects.get(membresia=membresia, clase=clase)
            cancelacion = self.api.post(f"/api/membresias/reservas/{reserva.pk}/cancelar/", {}, format="json")
            self.assertEqual(cancelacion.status_code, 200, cancelacion.data)
        membresia.refresh_from_db()
        reserva.refresh_from_db()
        self.assertTrue(reserva.clase_devuelta)
        self.assertEqual(membresia.clases_restantes, 2)

    def test_inasistencia_procesada_tarde_no_suma_al_nuevo_mes(self):
        from django.core.management import call_command

        membresia = self.activa()
        clase = self.clase(date(2027, 2, 27))
        reserva = Reserva.objects.create(socio=self.socio, clase=clase, membresia=membresia)
        with patch("django.utils.timezone.now", return_value=self.ahora(date(2027, 3, 1))):
            call_command("procesar_inasistencias", verbosity=0)
        membresia.refresh_from_db()
        reserva.refresh_from_db()
        self.assertEqual(reserva.asistencia, Reserva.Asistencia.NO_ASISTIO)
        self.assertFalse(reserva.clase_devuelta)
        self.assertEqual(membresia.clases_restantes, 10)
