from datetime import time, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from clases.models import CategoriaClase, Clase
from membresias.models import CreditoClaseParticular, Membresia, Reserva
from pagos.models import (
    AsistenteExterno,
    Bebida,
    Pago,
    PagoDetalle,
    Reembolso,
)
from usuarios.models import Usuario


class EstadisticasDuenaTests(TestCase):
    def setUp(self):
        self.duena = Usuario.objects.create_user(
            username="duena_estadisticas",
            email="duena-estadisticas@example.com",
            password="test",
            rol="DUENA",
        )
        self.socio = Usuario.objects.create_user(
            username="socio_estadisticas",
            email="socio-estadisticas@example.com",
            password="test",
            rol="SOCIO",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.duena)

    def crear_pago(self, monto, tipo=Pago.TipoPago.MEMBRESIA):
        return Pago.objects.create(
            socio=self.socio,
            tipo_pago=tipo,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=monto,
            estado=Pago.EstadoPago.APROBADO,
        )

    def test_socios_se_cuentan_unica_vez_y_refundos_reducen_ingresos(self):
        hoy = timezone.localdate()
        for plan in (Membresia.Plan.PLAN_1, Membresia.Plan.PLAN_2):
            pago = self.crear_pago(1000)
            Membresia.objects.create(
                socio=self.socio,
                pago=pago,
                plan=plan,
                categoria=CategoriaClase.DIRIGIDA,
                estado=Membresia.Estado.ACTIVA,
                clases_totales=10,
                clases_restantes=10,
                fecha_aprobacion=timezone.now(),
                fecha_vencimiento=hoy + timedelta(days=30),
            )

        pago_bebidas = self.crear_pago(600, Pago.TipoPago.BEBIDAS)
        bebida = Bebida.objects.create(
            nombre="Agua estadísticas",
            precio_clp=300,
            stock=0,
        )
        detalle_bebida = PagoDetalle.objects.create(
            pago=pago_bebidas,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=bebida,
            cantidad=2,
            precio_unitario=300,
            subtotal=600,
            estado_entrega="PENDIENTE_ENTREGA",
        )

        Reembolso.objects.create(
            pago=pago_bebidas,
            detalle=detalle_bebida,
            monto=300,
            cantidad=1,
            motivo="Devolución de una bebida.",
            metodo=Reembolso.Metodo.EFECTIVO,
            duena=self.duena,
            estado=Reembolso.Estado.CONFIRMADO,
            fecha_resolucion=timezone.now(),
        )

        respuesta = self.client.get("/api/estadisticas/duena/?periodo=mes")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["socios_activos"], 1)
        self.assertEqual(
            respuesta.data["membresias_por_categoria"]["DIRIGIDA"][
                "socios_unicos_activos"
            ],
            1,
        )
        self.assertEqual(respuesta.data["ventas_bebidas"]["unidades"], 2)
        self.assertEqual(
            respuesta.data["productos_pendientes_entrega_unidades"],
            1,
        )
        self.assertEqual(respuesta.data["ingresos_brutos_clp"], 2600)
        self.assertEqual(respuesta.data["reembolsos_confirmados_clp"], 300)
        self.assertEqual(respuesta.data["ingresos_netos_clp"], 2300)

    def test_creditos_no_se_suman_como_ingresos_adicionales(self):
        pago = self.crear_pago(3500, Pago.TipoPago.CLASE_PARTICULAR)
        CreditoClaseParticular.objects.create(
            pago=pago,
            categoria=CategoriaClase.DIRIGIDA,
        )

        respuesta = self.client.get("/api/estadisticas/duena/?periodo=mes")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["ingresos_brutos_clp"], 3500)
        self.assertEqual(
            respuesta.data["creditos_clase_particular"]["VIGENTE"],
            1,
        )
        self.assertEqual(
            respuesta.data["creditos_clase_particular"]["disponibles"],
            1,
        )

    def test_externos_cuentan_en_asistencia_y_cancelaciones_no_son_ausencias(self):
        coach = Usuario.objects.create_user(
            username="coach_estadisticas",
            email="coach-estadisticas@example.com",
            password="test",
            rol="COACH",
        )
        clase = Clase.objects.create(
            tipo="STEP",
            fecha=timezone.localdate(),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=coach,
            cupos=3,
        )
        pago_externo = Pago.objects.create(
            socio=None,
            tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=2000,
            estado=Pago.EstadoPago.APROBADO,
        )
        AsistenteExterno.objects.create(
            nombre="Persona",
            apellido="Externa",
            telefono="123456",
            clase=clase,
            pago=pago_externo,
            responsable=self.duena,
            asistencia=AsistenteExterno.Asistencia.ASISTIO,
            fecha_registro_asistencia=timezone.now(),
        )
        pago_reserva = self.crear_pago(3500, Pago.TipoPago.CLASE_PARTICULAR)
        Reserva.objects.create(
            socio=self.socio,
            clase=clase,
            pago=pago_reserva,
            estado=Reserva.Estado.CANCELADA,
            asistencia=Reserva.Asistencia.NO_ASISTIO,
            fecha_cancelacion_socio=timezone.now(),
        )

        respuesta = self.client.get("/api/estadisticas/duena/?periodo=mes")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["asistentes_externos"], 1)
        self.assertEqual(respuesta.data["asistencias"], 1)
        self.assertEqual(respuesta.data["inasistencias"], 0)
        self.assertEqual(respuesta.data["cancelaciones"], 1)
