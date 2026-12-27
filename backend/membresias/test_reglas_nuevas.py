import json
from io import BytesIO
from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from clases.models import CategoriaClase, Clase
from membresias.models import (
    CreditoClaseParticular,
    ConfiguracionPrecio,
    Membresia,
    Reserva,
)
from membresias.servicios_horarios import (
    puede_cancelar_hasta,
    puede_registrar_asistencia,
    puede_reservar_hasta,
)
from pagos.models import Bebida, Pago
from usuarios.models import Usuario


class ReglasHorariasTest(TestCase):
    def setUp(self):
        self.coach = Usuario.objects.create_user(
            username="coach",
            email="coach@example.com",
            password="test",
            rol="COACH",
        )
        inicio = timezone.localtime().replace(second=0, microsecond=0)
        self.clase = Clase(
            tipo="MUSCULACION",
            fecha=inicio.date(),
            hora_inicio=inicio.time(),
            hora_fin=(inicio + timedelta(hours=1)).time(),
            coach=self.coach,
            cupos=5,
        )

    def test_limite_exacto_20_minutos_inclusivo(self):
        inicio = timezone.make_aware(
            datetime.combine(self.clase.fecha, self.clase.hora_inicio),
            timezone.get_current_timezone(),
        )
        self.assertTrue(puede_reservar_hasta(self.clase, inicio + timedelta(minutes=20)))
        self.assertFalse(puede_reservar_hasta(self.clase, inicio + timedelta(minutes=20, seconds=1)))
        self.assertTrue(puede_registrar_asistencia(self.clase, inicio + timedelta(minutes=20)))

    def test_limite_exacto_cancelacion_10_minutos_inclusivo(self):
        inicio = timezone.make_aware(
            datetime.combine(self.clase.fecha, self.clase.hora_inicio),
            timezone.get_current_timezone(),
        )
        self.assertTrue(puede_cancelar_hasta(self.clase, inicio + timedelta(minutes=10)))
        self.assertFalse(puede_cancelar_hasta(self.clase, inicio + timedelta(minutes=10, seconds=1)))


class BebidasTest(TestCase):
    def test_precio_y_stock_validos(self):
        bebida = Bebida.objects.create(nombre="Agua", precio_clp=1000, stock=3)
        self.assertEqual(bebida.stock, 3)
        with self.assertRaises(DjangoValidationError):
            Bebida.objects.create(nombre="Invalida", precio_clp=0, stock=1)


class ReservasConBebidasTest(TestCase):
    def setUp(self):
        self.duena = Usuario.objects.create_user(
            username="duena_reserva_bebidas",
            email="duena-reserva-bebidas@example.com",
            password="test",
            rol="DUENA",
        )
        self.coach = Usuario.objects.create_user(
            username="coach_reserva_bebidas",
            email="coach-reserva-bebidas@example.com",
            password="test",
            rol="COACH",
        )
        self.socio = Usuario.objects.create_user(
            username="socio_reserva_bebidas",
            email="socio-reserva-bebidas@example.com",
            password="test",
            rol="SOCIO",
        )
        self.bebida = Bebida.objects.create(
            nombre="Agua reserva",
            precio_clp=1000,
            stock=5,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.socio)

    def crear_clase(self, hora_inicio=time(10, 0)):
        fecha = timezone.localdate() + timedelta(days=1)
        hora_fin = (
            datetime.combine(fecha, hora_inicio) + timedelta(hours=1)
        ).time()
        return Clase.objects.create(
            tipo="STEP",
            fecha=fecha,
            hora_inicio=hora_inicio,
            hora_fin=hora_fin,
            coach=self.coach,
            cupos=2,
        )

    def comprobante_transferencia(self):
        contenido = BytesIO()
        Image.new("RGB", (1, 1), color="white").save(contenido, format="PNG")
        return SimpleUploadedFile(
            "comprobante.png",
            contenido.getvalue(),
            content_type="image/png",
        )

    def test_transferencia_con_bebidas_en_las_tres_modalidades_multipart(self):
        fecha = timezone.localdate()
        pago_membresia = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.MEMBRESIA,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=30000,
            estado=Pago.EstadoPago.APROBADO,
        )
        membresia = Membresia.objects.create(
            socio=self.socio,
            pago=pago_membresia,
            plan="PLAN_1",
            categoria=CategoriaClase.DIRIGIDA,
            estado=Membresia.Estado.ACTIVA,
            clases_totales=10,
            clases_restantes=10,
            fecha_aprobacion=timezone.now(),
            fecha_vencimiento=fecha + timedelta(days=10),
        )
        pago_credito = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=3500,
            estado=Pago.EstadoPago.APROBADO,
        )
        credito = CreditoClaseParticular.objects.create(
            pago=pago_credito,
            categoria=CategoriaClase.DIRIGIDA,
        )

        particular = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": self.crear_clase().pk,
                "modalidad": "PARTICULAR",
                "metodo_pago": "TRANSFERENCIA",
                "precio_esperado": "3500",
                "total_esperado": "4500",
                "bebidas_json": json.dumps([{
                    "bebida_id": self.bebida.pk,
                    "cantidad": 1,
                    "precio_unitario_esperado": 1000,
                }]),
                "comprobante": self.comprobante_transferencia(),
            },
            format="multipart",
        )
        membresia_response = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": self.crear_clase(time(12, 0)).pk,
                "modalidad": "MEMBRESIA",
                "membresia_id": membresia.pk,
                "metodo_pago": "TRANSFERENCIA",
                "total_esperado": "1000",
                "bebidas_json": json.dumps([{
                    "bebida_id": self.bebida.pk,
                    "cantidad": 1,
                    "precio_unitario_esperado": 1000,
                }]),
                "comprobante": self.comprobante_transferencia(),
            },
            format="multipart",
        )
        credito_response = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": self.crear_clase(time(14, 0)).pk,
                "modalidad": "CREDITO",
                "credito_id": credito.pk,
                "metodo_pago": "TRANSFERENCIA",
                "total_esperado": "1000",
                "bebidas_json": json.dumps([{
                    "bebida_id": self.bebida.pk,
                    "cantidad": 1,
                    "precio_unitario_esperado": 1000,
                }]),
                "comprobante": self.comprobante_transferencia(),
            },
            format="multipart",
        )

        self.assertEqual(particular.status_code, 201, particular.data)
        self.assertEqual(membresia_response.status_code, 201, membresia_response.data)
        self.assertEqual(credito_response.status_code, 201, credito_response.data)

        pago_particular = Pago.objects.get(pk=particular.data["pago"])
        self.assertEqual(pago_particular.monto, 4500)
        self.assertTrue(pago_particular.comprobante)
        self.assertEqual(pago_particular.detalles.count(), 2)

        for response in (membresia_response, credito_response):
            pago_bebidas = Pago.objects.get(pk=response.data["pago_bebidas"]["id"])
            self.assertEqual(pago_bebidas.monto, 1000)
            self.assertEqual(pago_bebidas.tipo_pago, Pago.TipoPago.BEBIDAS)
            self.assertTrue(pago_bebidas.comprobante)
            self.assertEqual(pago_bebidas.detalles.count(), 1)

        membresia.refresh_from_db()
        credito.refresh_from_db()
        self.assertEqual(membresia.clases_restantes, 9)
        self.assertEqual(credito.estado, CreditoClaseParticular.Estado.VIGENTE)

    def test_precio_bebida_actualizado_rechaza_sin_crear_pago_ni_reserva(self):
        clase = self.crear_clase()
        self.client.force_authenticate(self.socio)
        respuesta = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase.pk,
                "modalidad": "PARTICULAR",
                "metodo_pago": "EFECTIVO",
                "precio_esperado": 3500,
                "total_esperado": 4400,
                "bebidas": [{
                    "bebida_id": self.bebida.pk,
                    "cantidad": 1,
                    "precio_unitario_esperado": 900,
                }],
            },
            format="json",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.data["codigo"], "PRECIOS_ACTUALIZADOS")
        self.assertEqual(
            respuesta.data["precios_actualizados"]["bebidas"][0]["precio_unitario"],
            1000,
        )
        self.assertEqual(respuesta.data["precios_actualizados"]["total_esperado"], 4500)
        self.assertFalse(Reserva.objects.filter(clase=clase).exists())
        self.assertFalse(Pago.objects.filter(socio=self.socio).exists())
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 5)

    def test_cambio_de_precio_particular_no_consumo_credito_ni_stock(self):
        clase = self.crear_clase()
        pago_credito = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=3500,
            estado=Pago.EstadoPago.APROBADO,
        )
        credito = CreditoClaseParticular.objects.create(
            pago=pago_credito,
            categoria=CategoriaClase.DIRIGIDA,
        )
        ConfiguracionPrecio.objects.update_or_create(
            clave="CLASE_PARTICULAR",
            defaults={"precio_clp": 4000},
        )

        respuesta = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase.pk,
                "modalidad": "PARTICULAR",
                "metodo_pago": "EFECTIVO",
                "precio_esperado": 3500,
                "total_esperado": 4500,
                "bebidas": [{
                    "bebida_id": self.bebida.pk,
                    "cantidad": 1,
                    "precio_unitario_esperado": 1000,
                }],
            },
            format="json",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.data["codigo"], "PRECIOS_ACTUALIZADOS")
        self.assertEqual(
            respuesta.data["precios_actualizados"]["precio_particular"],
            4000,
        )
        self.assertFalse(Reserva.objects.filter(clase=clase).exists())
        self.assertEqual(Pago.objects.filter(socio=self.socio).count(), 1)
        credito.refresh_from_db()
        self.assertEqual(credito.estado, CreditoClaseParticular.Estado.VIGENTE)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 5)

    def test_total_desactualizado_no_reserva_membresia_ni_credito(self):
        pago_membresia = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.MEMBRESIA,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=30000,
            estado=Pago.EstadoPago.APROBADO,
        )
        membresia = Membresia.objects.create(
            socio=self.socio,
            pago=pago_membresia,
            plan="PLAN_1",
            categoria=CategoriaClase.DIRIGIDA,
            estado=Membresia.Estado.ACTIVA,
            clases_totales=10,
            clases_restantes=10,
            fecha_aprobacion=timezone.now(),
            fecha_vencimiento=timezone.localdate() + timedelta(days=10),
        )
        pago_credito = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=3500,
            estado=Pago.EstadoPago.APROBADO,
        )
        credito = CreditoClaseParticular.objects.create(
            pago=pago_credito,
            categoria=CategoriaClase.DIRIGIDA,
        )

        respuestas = []
        for modalidad, referencia, hora in (
            ("MEMBRESIA", {"membresia_id": membresia.pk}, time(10, 0)),
            ("CREDITO", {"credito_id": credito.pk}, time(12, 0)),
        ):
            respuestas.append(self.client.post(
                "/api/membresias/reservas/crear/",
                {
                    "clase_id": self.crear_clase(hora).pk,
                    "modalidad": modalidad,
                    **referencia,
                    "metodo_pago": Pago.MetodoPago.EFECTIVO,
                    "total_esperado": 999,
                    "bebidas": [{
                        "bebida_id": self.bebida.pk,
                        "cantidad": 1,
                        "precio_unitario_esperado": 1000,
                    }],
                },
                format="json",
            ))

        self.assertTrue(all(respuesta.status_code == 400 for respuesta in respuestas))
        self.assertTrue(all(
            respuesta.data["codigo"] == "PRECIOS_ACTUALIZADOS"
            for respuesta in respuestas
        ))
        membresia.refresh_from_db()
        credito.refresh_from_db()
        self.assertEqual(membresia.clases_restantes, 10)
        self.assertEqual(credito.estado, CreditoClaseParticular.Estado.VIGENTE)
        self.assertEqual(Pago.objects.filter(socio=self.socio).count(), 2)
        self.assertFalse(Reserva.objects.exists())
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 5)

    def test_bebidas_con_membresia_y_credito_son_pagos_independientes(self):
        hoy = timezone.localdate()
        pago_membresia = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.MEMBRESIA,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=30000,
            estado=Pago.EstadoPago.APROBADO,
        )
        membresia = Membresia.objects.create(
            socio=self.socio,
            pago=pago_membresia,
            plan="PLAN_1",
            categoria=CategoriaClase.DIRIGIDA,
            estado=Membresia.Estado.ACTIVA,
            clases_totales=10,
            clases_restantes=10,
            fecha_aprobacion=timezone.now(),
            fecha_vencimiento=hoy + timedelta(days=10),
        )
        clase_membresia = self.crear_clase()
        reserva_membresia = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase_membresia.pk,
                "modalidad": "MEMBRESIA",
                "membresia_id": membresia.pk,
                "metodo_pago": Pago.MetodoPago.EFECTIVO,
                "bebidas": [
                    {
                        "bebida_id": self.bebida.pk,
                        "cantidad": 1,
                        "precio_unitario_esperado": 1000,
                    }
                ],
                "total_esperado": 1000,
            },
            format="json",
        )

        self.assertEqual(reserva_membresia.status_code, 201)
        membresia.refresh_from_db()
        self.assertEqual(membresia.clases_restantes, 9)
        pago_bebidas_membresia = Pago.objects.get(
            pk=reserva_membresia.data["pago_bebidas"]["id"]
        )
        self.assertEqual(pago_bebidas_membresia.tipo_pago, Pago.TipoPago.BEBIDAS)
        self.assertEqual(pago_bebidas_membresia.detalles.count(), 1)

        pago_particular = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=3500,
            estado=Pago.EstadoPago.APROBADO,
        )
        credito = CreditoClaseParticular.objects.create(
            pago=pago_particular,
            categoria=CategoriaClase.DIRIGIDA,
        )
        clase_credito = self.crear_clase(time(12, 0))
        reserva_credito = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase_credito.pk,
                "modalidad": "CREDITO",
                "credito_id": credito.pk,
                "metodo_pago": Pago.MetodoPago.EFECTIVO,
                "bebidas": [
                    {
                        "bebida_id": self.bebida.pk,
                        "cantidad": 2,
                        "precio_unitario_esperado": 1000,
                    }
                ],
                "total_esperado": 2000,
            },
            format="json",
        )

        self.assertEqual(reserva_credito.status_code, 201)
        self.assertIsNone(reserva_credito.data["pago"])
        self.assertEqual(reserva_credito.data["credito_particular"], credito.pk)
        self.assertEqual(Pago.objects.filter(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.CLASE_PARTICULAR,
        ).count(), 1)
        credito.refresh_from_db()
        self.bebida.refresh_from_db()
        self.assertEqual(credito.estado, CreditoClaseParticular.Estado.VIGENTE)
        self.assertEqual(self.bebida.stock, 2)

        pago_bebidas_membresia.refresh_from_db()
        pago_bebidas_credito = Pago.objects.get(
            pk=reserva_credito.data["pago_bebidas"]["id"]
        )
        clase_reuso = self.crear_clase(time(14, 0))
        reserva_duplicada = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase_reuso.pk,
                "modalidad": "CREDITO",
                "credito_id": credito.pk,
            },
            format="json",
        )
        self.assertEqual(reserva_duplicada.status_code, 400)

        cancelacion_credito = self.client.post(
            f"/api/membresias/reservas/{reserva_credito.data['id']}/cancelar/",
            {},
            format="json",
        )
        reserva_reutilizada = self.client.post(
            "/api/membresias/reservas/crear/",
            {
                "clase_id": clase_reuso.pk,
                "modalidad": "CREDITO",
                "credito_id": credito.pk,
            },
            format="json",
        )
        self.assertEqual(cancelacion_credito.status_code, 200)
        self.assertEqual(reserva_reutilizada.status_code, 201)
        pago_bebidas_credito.refresh_from_db()
        self.assertEqual(pago_bebidas_credito.estado, Pago.EstadoPago.PENDIENTE)

        cancelacion = self.client.post(
            f"/api/membresias/reservas/{reserva_membresia.data['id']}/cancelar/",
            {},
            format="json",
        )
        self.assertEqual(cancelacion.status_code, 200)
        membresia.refresh_from_db()
        self.assertEqual(membresia.clases_restantes, 10)
        self.assertTrue(cancelacion.data["reserva"]["clase_devuelta"])
        pago_bebidas_membresia.refresh_from_db()
        self.bebida.refresh_from_db()
        self.assertEqual(pago_bebidas_membresia.estado, Pago.EstadoPago.PENDIENTE)
        self.assertEqual(self.bebida.stock, 2)

        self.client.force_authenticate(self.duena)
        rechazo = self.client.post(
            f"/api/pagos/duena/{pago_bebidas_membresia.pk}/resolver/",
            {
                "decision": "RECHAZAR",
                "motivo_rechazo": "Pago no recibido.",
            },
            format="json",
        )
        self.assertEqual(rechazo.status_code, 200)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 3)
