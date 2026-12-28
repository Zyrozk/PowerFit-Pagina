from datetime import time, timedelta
from io import BytesIO

from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from clases.models import Clase
from membresias.models import CreditoClaseParticular, Membresia
from pagos.models import AsistenteExterno, Bebida, Pago, PagoDetalle, Reembolso
from usuarios.models import Usuario


class ExportacionHistorialTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.duena = Usuario.objects.create_user(
            username="duena_excel", email="duena-excel@example.com",
            password="test", rol="DUENA",
        )
        cls.socio = Usuario.objects.create_user(
            username="socio_excel", email="socio-excel@example.com",
            password="test", rol="SOCIO",
        )
        cls.coach = Usuario.objects.create_user(
            username="coach_excel", email="coach-excel@example.com",
            password="test", rol="COACH",
        )
        cls.bebida = Bebida.objects.create(nombre="Agua", precio_clp=2200, stock=5)
        cls.pago = Pago.objects.create(
            socio=cls.socio, tipo_pago=Pago.TipoPago.BEBIDAS,
            metodo_pago=Pago.MetodoPago.EFECTIVO_TARJETA,
            monto=4000, estado=Pago.EstadoPago.APROBADO,
        )
        cls.detalle = PagoDetalle.objects.create(
            pago=cls.pago, tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=cls.bebida, cantidad=4, precio_unitario=1000, subtotal=4000,
            estado_entrega="PENDIENTE_ENTREGA",
        )
        cls.confirmado = Reembolso.objects.create(
            pago=cls.pago, detalle=cls.detalle, cantidad=1, monto=1000,
            motivo="=1+1", metodo=Reembolso.Metodo.EFECTIVO,
            duena=cls.duena, estado=Reembolso.Estado.CONFIRMADO,
            resuelto_por=cls.duena, fecha_resolucion=timezone.now(),
        )
        cls.pendiente = Reembolso.objects.create(
            pago=cls.pago, detalle=cls.detalle, cantidad=1, monto=1000,
            motivo="Pendiente", metodo=Reembolso.Metodo.TRANSFERENCIA,
            duena=cls.duena, estado=Reembolso.Estado.PENDIENTE,
        )
        cls.rechazado = Reembolso.objects.create(
            pago=cls.pago, detalle=cls.detalle, cantidad=1, monto=1000,
            motivo="Rechazado", metodo=Reembolso.Metodo.EFECTIVO,
            duena=cls.duena, estado=Reembolso.Estado.RECHAZADO,
            resuelto_por=cls.duena, fecha_resolucion=timezone.now(),
        )
        cls.pago_pendiente = Pago.objects.create(
            socio=cls.socio, tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.EFECTIVO_TARJETA,
            monto=3500, estado=Pago.EstadoPago.PENDIENTE,
        )
        cls.pago_membresia = Pago.objects.create(
            socio=cls.socio, tipo_pago=Pago.TipoPago.MEMBRESIA,
            metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
            monto=50000, estado=Pago.EstadoPago.APROBADO,
        )
        Membresia.objects.create(
            socio=cls.socio, pago=cls.pago_membresia,
            plan="PLAN_1", categoria="MUSCULACION", nombre_plan="Plan histórico",
            clases_totales=12, clases_restantes=12, estado=Membresia.Estado.ACTIVA,
        )
        cls.pago_credito = Pago.objects.create(
            socio=cls.socio, tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.EFECTIVO_TARJETA,
            monto=7000, estado=Pago.EstadoPago.APROBADO,
        )
        credito = CreditoClaseParticular.objects.create(
            pago=cls.pago_credito, categoria="MUSCULACION", estado="REEMBOLSADO",
        )
        cls.reembolso_credito = Reembolso.objects.create(
            pago=cls.pago_credito, credito=credito, cantidad=1, monto=7000,
            motivo="Crédito devuelto", metodo=Reembolso.Metodo.EFECTIVO,
            duena=cls.duena, estado=Reembolso.Estado.CONFIRMADO,
            resuelto_por=cls.duena, fecha_resolucion=timezone.now(),
        )
        cls.pago_antiguo = Pago.objects.create(
            socio=cls.socio, tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.TARJETA,
            monto=3500, estado=Pago.EstadoPago.RECHAZADO,
        )
        Pago.objects.filter(pk=cls.pago_antiguo.pk).update(
            fecha_pago=timezone.now() - timedelta(days=40),
        )

        clase = Clase.objects.create(
            tipo="STEP", fecha=timezone.localdate(),
            hora_inicio=time(10, 0), hora_fin=time(11, 0),
            coach=cls.coach, cupos=10,
        )
        cls.pago_externo = Pago.objects.create(
            tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
            metodo_pago=Pago.MetodoPago.EFECTIVO_TARJETA,
            monto=3500, estado=Pago.EstadoPago.APROBADO,
        )
        externo = AsistenteExterno.objects.create(
            nombre="Ana", apellido="Externa", telefono="12345678",
            clase=clase, pago=cls.pago_externo, responsable=cls.coach,
        )
        PagoDetalle.objects.create(
            pago=cls.pago_externo, tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            clase=clase, asistente_externo=externo, cantidad=1,
            precio_unitario=3500, subtotal=3500, estado_entrega="NO_APLICA",
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.duena)

    def _exportar(self, filtros=None):
        respuesta = self.client.get("/api/pagos/exportar-excel/", filtros or {})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(".xlsx", respuesta["Content-Disposition"])
        return load_workbook(BytesIO(respuesta.content), data_only=False)

    @staticmethod
    def _filas(hoja):
        return {fila[0]: fila for fila in hoja.iter_rows(min_row=2, values_only=True)}

    def test_exporta_tres_hojas_y_montos_sin_duplicar_ingresos(self):
        libro = self._exportar()
        self.assertEqual(libro.sheetnames, ["Historial de pagos", "Detalle de pagos", "Reembolsos"])
        historial = self._filas(libro["Historial de pagos"])
        self.assertEqual(historial[self.pago.pk][4], 4000)
        self.assertEqual(historial[self.pago.pk][8:12], (4000, 1000, 3000, 1000))
        self.assertEqual(historial[self.pago_pendiente.pk][8:12], (0, 0, 0, 0))
        self.assertEqual(historial[self.pago_antiguo.pk][8:12], (0, 0, 0, 0))
        self.assertEqual(historial[self.pago_credito.pk][8:12], (7000, 7000, 0, 0))
        self.assertEqual(historial[self.pago_externo.pk][1], "Ana Externa")
        self.assertEqual(historial[self.pago_externo.pk][10], 3500)
        self.assertEqual(len(historial), 6)

    def test_precios_historicos_y_responsables(self):
        libro = self._exportar()
        detalles = self._filas(libro["Detalle de pagos"])
        self.assertEqual(detalles[self.pago.pk][6:8], (1000, 4000))
        self.assertIn("Plan histórico", detalles[self.pago_membresia.pk][4])
        self.assertEqual(detalles[self.pago_membresia.pk][5:8], (1, 50000, 50000))
        self.assertIsNone(detalles[self.pago_antiguo.pk][6])
        reembolsos = self._filas(libro["Reembolsos"])
        self.assertEqual(set(reembolsos), {
            self.confirmado.pk, self.pendiente.pk, self.rechazado.pk, self.reembolso_credito.pk,
        })
        self.assertEqual(reembolsos[self.confirmado.pk][7], 1000)
        self.assertEqual(reembolsos[self.confirmado.pk][13:15], ("duena_excel", "duena_excel"))
        self.assertEqual(reembolsos[self.pendiente.pk][8], "Pendiente")
        self.assertEqual(reembolsos[self.rechazado.pk][8], "Rechazado")
        self.assertIn("Crédito de clase particular", reembolsos[self.reembolso_credito.pk][5])
        celda = next(celda for celda in libro["Reembolsos"]["K"] if celda.value == "=1+1")
        self.assertEqual(celda.data_type, "s")

    def test_filtro_se_aplica_a_todas_las_hojas_por_fecha_del_pago(self):
        fecha = timezone.localdate().isoformat()
        libro = self._exportar({"fecha_inicio": fecha, "fecha_fin": fecha})
        self.assertNotIn(self.pago_antiguo.pk, self._filas(libro["Historial de pagos"]))
        self.assertNotIn(self.pago_antiguo.pk, self._filas(libro["Detalle de pagos"]))
        self.assertEqual(len(self._filas(libro["Reembolsos"])), 4)
        futuro = (timezone.localdate() + timedelta(days=30)).isoformat()
        vacio = self._exportar({"fecha_inicio": futuro})
        self.assertTrue(all(hoja.max_row == 1 for hoja in vacio))

    def test_exportacion_solo_duena(self):
        for usuario in (self.socio, self.coach):
            self.client.force_authenticate(usuario)
            respuesta = self.client.get("/api/pagos/exportar-excel/")
            self.assertEqual(respuesta.status_code, 403)

    def test_listado_duena_incluye_resumen_real(self):
        respuesta = self.client.get("/api/pagos/duena/")
        self.assertEqual(respuesta.status_code, 200)
        por_id = {pago["id"]: pago for pago in respuesta.data}
        self.assertEqual(por_id[self.pago.pk]["monto_reembolsado_confirmado"], 1000)
        self.assertEqual(por_id[self.pago.pk]["estado_reembolso"], "PARCIAL")
        self.assertEqual(por_id[self.pago_credito.pk]["estado_reembolso"], "TOTAL")
        self.assertEqual(por_id[self.pago_pendiente.pk]["estado_reembolso"], "SIN_REEMBOLSO")
