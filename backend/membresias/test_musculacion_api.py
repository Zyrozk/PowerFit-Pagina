from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient

from clases.models import (
    Clase,
    TipoClase,
    CategoriaClase,
)

from pagos.models import Pago

from .models import (
    Membresia,
    PlanMembresia,
    ConfiguracionPrecio,
)


Usuario = get_user_model()


class MusculacionAPITest(TestCase):

    def setUp(self):

        self.cliente = APIClient()

        self.socio = Usuario.objects.create_user(
            username="socio_musculacion",
            email="socio_musculacion@test.local",
            password="ClavePrueba123!",
            rol="SOCIO"
        )

        self.coach = Usuario.objects.create_user(
            username="coach_musculacion",
            email="coach_musculacion@test.local",
            password="ClavePrueba123!",
            rol="COACH"
        )

        self.duena = Usuario.objects.create_user(
            username="duena_musculacion",
            email="duena_musculacion@test.local",
            password="ClavePrueba123!",
            rol="DUENA"
        )

        self.plan_dirigida = PlanMembresia.objects.create(
            nombre="Plan dirigido de prueba",
            categoria=CategoriaClase.DIRIGIDA,
            precio_clp=30000,
            clases=10
        )

        self.plan_musculacion = PlanMembresia.objects.get(
            codigo="PLAN_MUSCULACION"
        )

        tipo_dirigida = TipoClase.objects.create(
            nombre="Clase dirigida prueba API"
        )

        tipo_musculacion = TipoClase.objects.get(
            codigo="MUSCULACION"
        )

        tipo_musculacion.activa = True
        tipo_musculacion.save()

        fecha = timezone.localdate() + timedelta(days=1)

        self.clase_dirigida = Clase.objects.create(
            tipo=tipo_dirigida.codigo,
            fecha=fecha,
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=self.coach,
            cupos=17
        )

        self.clase_musculacion = Clase.objects.create(
            tipo=tipo_musculacion.codigo,
            fecha=fecha,
            hora_inicio=time(12, 0),
            hora_fin=time(13, 0),
            coach=self.coach,
            cupos=17
        )

        self.cliente.force_authenticate(
            user=self.socio
        )

    def comprar(self, plan):

        return self.cliente.post(
            "/api/membresias/comprar/",
            {
                "plan": plan.codigo,
                "metodo_pago": "EFECTIVO",
                "precio_esperado": plan.precio_clp,
            },
            format="json"
        )

    def crear_membresia_activa(self, plan):

        pago = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.MEMBRESIA,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=plan.precio_clp,
            estado=Pago.EstadoPago.APROBADO
        )

        return Membresia.objects.create(
            socio=self.socio,
            pago=pago,
            plan=plan.codigo,
            nombre_plan=plan.nombre,
            categoria=plan.categoria,
            estado=Membresia.Estado.ACTIVA,
            clases_totales=plan.clases,
            clases_restantes=plan.clases,
            fecha_aprobacion=timezone.now(),
            fecha_vencimiento=(
                timezone.localdate()
                + timedelta(days=20)
            )
        )

    def reservar_membresia(self, clase, membresia):

        return self.cliente.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase.id,
                "modalidad": "MEMBRESIA",
                "membresia_id": membresia.id,
            },
            format="json"
        )

    def reservar_particular(self, clase, precio):

        return self.cliente.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase.id,
                "modalidad": "PARTICULAR",
                "metodo_pago": "EFECTIVO",
                "precio_esperado": precio,
            },
            format="json"
        )

    def test_puede_comprar_ambas_categorias(self):

        primera = self.comprar(
            self.plan_dirigida
        )

        segunda = self.comprar(
            self.plan_musculacion
        )

        self.assertEqual(
            primera.status_code,
            201,
            primera.data
        )

        self.assertEqual(
            segunda.status_code,
            201,
            segunda.data
        )

    def test_no_puede_comprar_dos_pendientes_misma_categoria(self):

        self.comprar(self.plan_musculacion)

        respuesta = self.comprar(
            self.plan_musculacion
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

    def test_activa_dirigida_no_bloquea_musculacion(self):

        self.crear_membresia_activa(
            self.plan_dirigida
        )

        respuesta = self.comprar(
            self.plan_musculacion
        )

        self.assertEqual(
            respuesta.status_code,
            201,
            respuesta.data
        )

    def test_dirigida_no_permite_musculacion(self):

        membresia = self.crear_membresia_activa(
            self.plan_dirigida
        )

        respuesta = self.reservar_membresia(
            self.clase_musculacion,
            membresia
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

        membresia.refresh_from_db()

        self.assertEqual(
            membresia.clases_restantes,
            10
        )

    def test_musculacion_no_permite_dirigida(self):

        membresia = self.crear_membresia_activa(
            self.plan_musculacion
        )

        respuesta = self.reservar_membresia(
            self.clase_dirigida,
            membresia
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

    def test_descuenta_solo_membresia_compatible(self):

        dirigida = self.crear_membresia_activa(
            self.plan_dirigida
        )

        musculacion = self.crear_membresia_activa(
            self.plan_musculacion
        )

        respuesta = self.reservar_membresia(
            self.clase_musculacion,
            musculacion
        )

        self.assertEqual(
            respuesta.status_code,
            201,
            respuesta.data
        )

        dirigida.refresh_from_db()
        musculacion.refresh_from_db()

        self.assertEqual(
            dirigida.clases_restantes,
            10
        )

        self.assertEqual(
            musculacion.clases_restantes,
            11
        )

    def test_precio_particular_musculacion(self):

        respuesta = self.reservar_particular(
            self.clase_musculacion,
            7000
        )

        self.assertEqual(
            respuesta.status_code,
            201,
            respuesta.data
        )

        pago = Pago.objects.get(
            pk=respuesta.data["pago"]
        )

        self.assertEqual(
            pago.monto,
            7000
        )

    def test_precio_particular_dirigida(self):

        respuesta = self.reservar_particular(
            self.clase_dirigida,
            3500
        )

        self.assertEqual(
            respuesta.status_code,
            201,
            respuesta.data
        )

        pago = Pago.objects.get(
            pk=respuesta.data["pago"]
        )

        self.assertEqual(
            pago.monto,
            3500
        )

    def test_precio_incorrecto_rechazado(self):

        respuesta = self.reservar_particular(
            self.clase_musculacion,
            3500
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )

        self.assertFalse(
            Pago.objects.filter(
                socio=self.socio
            ).exists()
        )

    def test_duena_actualiza_precio_independiente(self):

        self.cliente.force_authenticate(
            user=self.duena
        )

        respuesta = self.cliente.patch(
            "/api/membresias/precios/clase-particular/?categoria=MUSCULACION",
            {
                "precio_clp": 8000
            },
            format="json"
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

        precio_dirigida = ConfiguracionPrecio.objects.get(
            clave="CLASE_PARTICULAR"
        )

        precio_musculacion = ConfiguracionPrecio.objects.get(
            clave="CLASE_PARTICULAR_MUSCULACION"
        )

        self.assertEqual(
            precio_dirigida.precio_clp,
            3500
        )

        self.assertEqual(
            precio_musculacion.precio_clp,
            8000
        )

    def test_clase_informa_categoria_y_precio(self):

        respuesta = self.cliente.get(
            f"/api/clases/{self.clase_musculacion.id}/"
        )

        self.assertEqual(
            respuesta.status_code,
            200
        )

        self.assertEqual(
            respuesta.data["categoria"],
            "MUSCULACION"
        )

        self.assertEqual(
            respuesta.data["precio_particular"],
            7000
        )

    def test_clase_fuera_de_vigencia(self):

        membresia = self.crear_membresia_activa(
            self.plan_musculacion
        )

        membresia.fecha_vencimiento = (
            self.clase_musculacion.fecha
        )

        membresia.save(
            update_fields=["fecha_vencimiento"]
        )

        respuesta = self.reservar_membresia(
            self.clase_musculacion,
            membresia
        )

        self.assertEqual(
            respuesta.status_code,
            400
        )