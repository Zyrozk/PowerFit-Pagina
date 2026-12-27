from datetime import timedelta, time

from datetime import time, timedelta

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections
from django.test import TestCase
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from clases.models import Clase
from membresias.models import CreditoClaseParticular, Reserva
from membresias.servicios_creditos import consumir_credito_por_asistencia
from pagos.models import AsistenteExterno, Bebida, Pago, PagoDetalle, Reembolso
from pagos.services import agregar_bebidas_al_pago, cambiar_estado_pago_producto
from usuarios.models import Usuario


class BebidasPagoTests(TestCase):
    def setUp(self):
        self.duena = Usuario.objects.create_user(
            username="duena_bebidas",
            email="duena-bebidas@example.com",
            password="test",
            rol="DUENA",
        )
        self.socio = Usuario.objects.create_user(
            username="socio_bebidas",
            email="socio-bebidas@example.com",
            password="test",
            rol="SOCIO",
        )
        self.bebida = Bebida.objects.create(
            nombre="Agua",
            precio_clp=1000,
            stock=3,
        )
        self.client = APIClient()

    def crear_pago(self):
        return Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.BEBIDAS,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=0,
        )

    def test_stock_se_reserva_una_vez_y_precio_historico_no_cambia(self):
        pago = self.crear_pago()
        self.assertEqual(
            agregar_bebidas_al_pago(
                pago,
                [{"bebida_id": self.bebida.pk, "cantidad": 2}],
            ),
            2000,
        )
        detalle = pago.detalles.get()
        self.assertEqual(
            Bebida.objects.get(pk=self.bebida.pk).stock,
            1,
        )
        self.client.force_authenticate(self.duena)
        cambio_precio = self.client.patch(
            f"/api/pagos/bebidas/administrar/{self.bebida.pk}/",
            {"precio_clp": 1500},
            format="json",
        )
        self.assertEqual(cambio_precio.status_code, 200)

        cambiar_estado_pago_producto(pago, "APROBAR")

        detalle.refresh_from_db()
        self.assertEqual(detalle.precio_unitario, 1000)
        self.assertEqual(detalle.subtotal, 2000)
        self.assertEqual(detalle.estado_entrega, "PENDIENTE_ENTREGA")
        self.assertEqual(Bebida.objects.get(pk=self.bebida.pk).stock, 1)

        self.client.force_authenticate(self.duena)
        entrega = f"/api/pagos/detalles/{detalle.pk}/entregar/"
        primera = self.client.post(entrega, {}, format="json")
        segunda = self.client.post(entrega, {}, format="json")

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(primera.data["cantidad_entregada"], 2)
        self.assertEqual(segunda.status_code, 400)

    def test_stock_insuficiente_no_deja_detalles_parciales(self):
        pago = self.crear_pago()

        with self.assertRaises(ValidationError):
            agregar_bebidas_al_pago(
                pago,
                [{"bebida_id": self.bebida.pk, "cantidad": 4}],
            )

        self.assertEqual(Bebida.objects.get(pk=self.bebida.pk).stock, 3)
        self.assertFalse(pago.detalles.exists())

    def test_socio_cancela_compra_pendiente_y_recupera_stock(self):
        pago = self.crear_pago()
        total = agregar_bebidas_al_pago(
            pago,
            [{"bebida_id": self.bebida.pk, "cantidad": 1}],
        )
        pago.monto = total
        pago.save(update_fields=["monto"])
        self.client.force_authenticate(self.socio)

        respuesta = self.client.post(
            f"/api/pagos/{pago.pk}/cancelar-compra/",
            {},
            format="json",
        )

        self.assertEqual(respuesta.status_code, 200)
        pago.refresh_from_db()
        self.bebida.refresh_from_db()
        detalle = pago.detalles.get()
        self.assertEqual(pago.estado, Pago.EstadoPago.CANCELADO)
        self.assertEqual(self.bebida.stock, 3)
        self.assertEqual(detalle.estado_entrega, "ANULADA")

    def test_compra_independiente_rechazada_devuelve_stock(self):
        self.client.force_authenticate(self.socio)
        compra = self.client.post(
            "/api/pagos/bebidas/comprar/",
            {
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

        self.assertEqual(compra.status_code, 201)
        self.assertEqual(compra.data["monto"], 1000)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 2)

        self.client.force_authenticate(self.duena)
        rechazo = self.client.post(
            f"/api/pagos/duena/{compra.data['id']}/resolver/",
            {
                "decision": "RECHAZAR",
                "motivo_rechazo": "Pago no recibido.",
            },
            format="json",
        )

        self.assertEqual(rechazo.status_code, 200)
        self.assertEqual(rechazo.data["estado"], Pago.EstadoPago.RECHAZADO)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 3)


    def test_pago_mixto_de_clase_debe_resolverse_desde_reserva(self):
        coach = Usuario.objects.create_user(
            username="coach_pago_mixto",
            email="coach-pago-mixto@example.com",
            password="test",
            rol="COACH",
        )
        clase = Clase.objects.create(
            tipo="STEP",
            fecha=timezone.localdate() + timedelta(days=1),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=coach,
            cupos=3,
        )
        pago = Pago.objects.create(
            socio=self.socio,
            tipo_pago=Pago.TipoPago.MIXTO,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=4500,
        )
        reserva = Reserva.objects.create(
            socio=self.socio,
            clase=clase,
            pago=pago,
            estado=Reserva.Estado.PENDIENTE,
        )
        PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            reserva=reserva,
            cantidad=1,
            precio_unitario=3500,
            subtotal=3500,
            estado_entrega="NO_APLICA",
        )
        self.client.force_authenticate(self.duena)

        respuesta = self.client.post(
            f"/api/pagos/duena/{pago.pk}/resolver/",
            {
                "decision": "RECHAZAR",
                "motivo_rechazo": "Resolver desde la reserva.",
            },
            format="json",
        )

        self.assertEqual(respuesta.status_code, 400)
        pago.refresh_from_db()
        self.assertEqual(pago.estado, Pago.EstadoPago.PENDIENTE)

    def test_socio_no_puede_registrar_externos_ni_administrar_reembolsos(self):
        self.client.force_authenticate(self.socio)

        registro = self.client.post(
            "/api/pagos/asistentes-externos/",
            {},
            format="json",
        )
        reembolsos = self.client.get("/api/pagos/reembolsos/")

        self.assertEqual(registro.status_code, 403)
        self.assertEqual(reembolsos.status_code, 403)

    def test_precio_bebida_desactualizado_rechaza_compra_sin_pago_ni_stock(self):
        self.client.force_authenticate(self.socio)
        respuesta = self.client.post(
            "/api/pagos/bebidas/comprar/",
            {
                "metodo_pago": Pago.MetodoPago.EFECTIVO,
                "total_esperado": 900,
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
        self.assertEqual(respuesta.data["precios_actualizados"]["total_esperado"], 1000)
        self.assertFalse(Pago.objects.filter(socio=self.socio).exists())
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 3)

    def test_reembolso_parcial_y_completo_no_permite_entrega_duplicada(self):
        pago = self.crear_pago()
        pago.monto = 2000
        pago.estado = Pago.EstadoPago.APROBADO
        pago.save(update_fields=["monto", "estado"])
        detalle = PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=self.bebida,
            cantidad=2,
            precio_unitario=1000,
            subtotal=2000,
            estado_entrega="PENDIENTE_ENTREGA",
        )
        self.bebida.stock = 1
        self.bebida.save(update_fields=["stock"])
        self.client.force_authenticate(self.duena)
        url_reembolsos = "/api/pagos/reembolsos/"
        url_entrega = f"/api/pagos/detalles/{detalle.pk}/entregar/"

        solicitud = self.client.post(
            url_reembolsos,
            {
                "pago_id": pago.pk,
                "detalle_id": detalle.pk,
                "cantidad": 1,
                "motivo": "Devolución parcial.",
                "metodo": Reembolso.Metodo.EFECTIVO,
            },
            format="json",
        )
        reembolso = solicitud.data
        entrega_bloqueada = self.client.post(url_entrega, {}, format="json")
        confirmacion = self.client.post(
            f"/api/pagos/reembolsos/{reembolso['id']}/resolver/",
            {"decision": "CONFIRMAR"},
            format="json",
        )

        self.assertEqual(solicitud.status_code, 201)
        self.assertEqual(entrega_bloqueada.status_code, 400)
        self.assertEqual(confirmacion.status_code, 200)
        self.assertEqual(confirmacion.data["resuelto_por"], self.duena.pk)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 2)

        self.client.force_authenticate(self.socio)
        historial_parcial = self.client.get("/api/pagos/historial/")
        pago_historial = next(
            item for item in historial_parcial.data if item["id"] == pago.pk
        )
        self.assertEqual(pago_historial["monto"], 2000)
        self.assertEqual(pago_historial["monto_reembolsado_confirmado"], 1000)
        self.assertEqual(pago_historial["estado_reembolso"], "PARCIAL")
        self.assertEqual(pago_historial["reembolsos"][0]["producto"], "Agua")
        self.assertEqual(pago_historial["reembolsos"][0]["alcance"], "PARCIAL")
        self.assertEqual(pago_historial["reembolsos"][0]["estado"], "CONFIRMADO")
        self.client.force_authenticate(self.duena)

        ultima_unidad = self.client.post(
            url_reembolsos,
            {
                "pago_id": pago.pk,
                "detalle_id": detalle.pk,
                "cantidad": 1,
                "motivo": "Devolución de la unidad restante.",
                "metodo": Reembolso.Metodo.EFECTIVO,
            },
            format="json",
        )
        segunda_confirmacion = self.client.post(
            f"/api/pagos/reembolsos/{ultima_unidad.data['id']}/resolver/",
            {"decision": "CONFIRMAR"},
            format="json",
        )
        entrega_duplicada = self.client.post(url_entrega, {}, format="json")

        self.assertEqual(ultima_unidad.status_code, 201)
        self.assertEqual(segunda_confirmacion.status_code, 200)
        self.assertEqual(entrega_duplicada.status_code, 400)
        self.bebida.refresh_from_db()
        detalle.refresh_from_db()
        self.assertEqual(self.bebida.stock, 3)
        self.assertEqual(detalle.estado_entrega, "REEMBOLSADA")

        self.client.force_authenticate(self.socio)
        historial_total = self.client.get("/api/pagos/historial/")
        pago_historial = next(
            item for item in historial_total.data if item["id"] == pago.pk
        )
        self.assertEqual(pago_historial["monto"], 2000)
        self.assertEqual(pago_historial["monto_reembolsado_confirmado"], 2000)
        self.assertEqual(pago_historial["estado_reembolso"], "TOTAL")
        self.assertEqual(len(pago_historial["reembolsos"]), 2)
        self.assertTrue(all(
            item["fecha_confirmacion"] is not None
            for item in pago_historial["reembolsos"]
        ))

    def test_historial_de_reembolsos_solo_incluye_pagos_del_socio(self):
        pago_propio = self.crear_pago()
        otro_socio = Usuario.objects.create_user(
            username="otro_socio_historial",
            email="otro-socio-historial@example.com",
            password="test",
            rol="SOCIO",
        )
        pago_ajeno = Pago.objects.create(
            socio=otro_socio,
            tipo_pago=Pago.TipoPago.BEBIDAS,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=1000,
            estado=Pago.EstadoPago.APROBADO,
        )
        detalle_ajeno = PagoDetalle.objects.create(
            pago=pago_ajeno,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=self.bebida,
            cantidad=1,
            precio_unitario=1000,
            subtotal=1000,
            estado_entrega="REEMBOLSO_PENDIENTE",
        )
        reembolso_ajeno = Reembolso.objects.create(
            pago=pago_ajeno,
            detalle=detalle_ajeno,
            cantidad=1,
            monto=1000,
            motivo="Dato ajeno",
            metodo=Reembolso.Metodo.EFECTIVO,
            duena=self.duena,
        )
        self.client.force_authenticate(self.socio)

        historial = self.client.get("/api/pagos/historial/")
        detalle_ajeno_response = self.client.get(
            f"/api/pagos/{pago_ajeno.pk}/detalles/"
        )

        self.assertEqual(historial.status_code, 200)
        self.assertEqual([pago["id"] for pago in historial.data], [pago_propio.pk])
        self.assertEqual(historial.data[0]["reembolsos"], [])
        self.assertNotIn(reembolso_ajeno.pk, {
            item["id"]
            for pago in historial.data
            for item in pago["reembolsos"]
        })
        self.assertEqual(detalle_ajeno_response.status_code, 403)

    def test_credito_reembolsado_no_se_puede_consumir(self):
        pago = self.crear_pago()
        pago.tipo_pago = Pago.TipoPago.CLASE_PARTICULAR
        pago.monto = 3500
        pago.estado = Pago.EstadoPago.APROBADO
        pago.save(update_fields=["tipo_pago", "monto", "estado"])
        credito = CreditoClaseParticular.objects.create(
            pago=pago,
            categoria="DIRIGIDA",
        )
        PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            cantidad=1,
            precio_unitario=3500,
            subtotal=3500,
            estado_entrega="NO_APLICA",
        )
        self.client.force_authenticate(self.duena)

        solicitud = self.client.post(
            "/api/pagos/reembolsos/",
            {
                "pago_id": pago.pk,
                "credito_id": credito.pk,
                "motivo": "Crédito no utilizado.",
                "metodo": Reembolso.Metodo.EFECTIVO,
            },
            format="json",
        )
        confirmacion = self.client.post(
            f"/api/pagos/reembolsos/{solicitud.data['id']}/resolver/",
            {"decision": "CONFIRMAR"},
            format="json",
        )
        credito.refresh_from_db()
        self.assertEqual(confirmacion.status_code, 200)
        self.assertEqual(credito.estado, CreditoClaseParticular.Estado.REEMBOLSADO)

        coach = Usuario.objects.create_user(
            username="coach_credito",
            email="coach-credito@example.com",
            password="test",
            rol="COACH",
        )
        clase = Clase.objects.create(
            tipo="STEP",
            fecha="2030-01-01",
            hora_inicio="10:00",
            hora_fin="11:00",
            coach=coach,
            cupos=5,
        )
        reserva = Reserva.objects.create(
            socio=self.socio,
            clase=clase,
            credito_particular=credito,
        )

        with self.assertRaises(ValidationError):
            consumir_credito_por_asistencia(reserva)

    def test_asistente_externo_compra_bebida_y_ocupa_cupo_sin_cuenta(self):
        coach = Usuario.objects.create_user(
            username="coach_externo",
            email="coach-externo@example.com",
            password="test",
            rol="COACH",
        )
        clase = Clase.objects.create(
            tipo="STEP",
            fecha=timezone.localdate() + timedelta(days=1),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=coach,
            cupos=1,
        )
        usuario_count = Usuario.objects.count()
        self.client.force_authenticate(coach)

        solicitud = {
            "nombre": "Invitada",
            "apellido": "Externa",
            "telefono": "123456",
            "clase_id": clase.pk,
            "metodo_pago": Pago.MetodoPago.EFECTIVO,
            "precio_esperado": 3500,
            "total_esperado": 4500,
            "bebidas": [{
                "bebida_id": self.bebida.pk,
                "cantidad": 1,
                "precio_unitario_esperado": 1000,
            }],
        }
        respuesta = self.client.post(
            "/api/pagos/asistentes-externos/",
            solicitud,
            format="json",
        )
        segundo_asistente = self.client.post(
            "/api/pagos/asistentes-externos/",
            {
                **solicitud,
                "nombre": "Otra",
                "telefono": "654321",
                "bebidas": [],
                "total_esperado": 3500,
            },
            format="json",
        )

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.data["monto"], 4500)
        self.assertEqual(segundo_asistente.status_code, 400)
        externo = Pago.objects.get(
            asistentes_externos__nombre="Invitada"
        ).asistentes_externos.get()
        self.assertIsNone(externo.pago.socio_id)
        self.assertEqual(externo.pago.detalles.count(), 2)
        self.assertEqual(Usuario.objects.count(), usuario_count)

        self.client.force_authenticate(self.duena)
        rechazo = self.client.post(
            f"/api/pagos/duena/{externo.pago_id}/resolver/",
            {
                "decision": "RECHAZAR",
                "motivo_rechazo": "Pago no recibido.",
            },
            format="json",
        )
        externo.refresh_from_db()
        self.assertEqual(rechazo.status_code, 200)
        self.assertEqual(
            externo.estado_registro,
            AsistenteExterno.EstadoRegistro.CANCELADO,
        )

        self.client.force_authenticate(coach)
        cupo_liberado = self.client.post(
            "/api/pagos/asistentes-externos/",
            {
                **solicitud,
                "nombre": "Otra",
                "telefono": "654321",
                "bebidas": [],
                "total_esperado": 3500,
            },
            format="json",
        )
        self.assertEqual(cupo_liberado.status_code, 201)

    def test_precio_desactualizado_asistente_externo_no_crea_registro_ni_pago(self):
        coach = Usuario.objects.create_user(
            username="coach_externo_precio",
            email="coach-externo-precio@example.com",
            password="test",
            rol="COACH",
        )
        clase = Clase.objects.create(
            tipo="STEP",
            fecha=timezone.localdate() + timedelta(days=1),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=coach,
            cupos=2,
        )
        self.client.force_authenticate(coach)

        respuesta = self.client.post(
            "/api/pagos/asistentes-externos/",
            {
                "nombre": "Invitada",
                "apellido": "Externa",
                "telefono": "123456",
                "clase_id": clase.pk,
                "metodo_pago": Pago.MetodoPago.EFECTIVO,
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
        self.assertFalse(AsistenteExterno.objects.filter(clase=clase).exists())
        self.assertFalse(Pago.objects.filter(tipo_pago=Pago.TipoPago.ASISTENTE_EXTERNO).exists())
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 3)


class CompraBebidasConcurrenteTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_dos_compras_concurrentes_no_venden_la_ultima_unidad_dos_veces(self):
        socio = Usuario.objects.create_user(
            username="socio_concurrente",
            email="socio-concurrente@example.com",
            password="test",
            rol="SOCIO",
        )
        bebida = Bebida.objects.create(
            nombre="Ultima unidad",
            precio_clp=1000,
            stock=1,
        )
        barrera = Barrier(2)

        def comprar():
            close_old_connections()
            cliente = APIClient()
            cliente.force_authenticate(Usuario.objects.get(pk=socio.pk))
            barrera.wait()
            respuesta = cliente.post(
                "/api/pagos/bebidas/comprar/",
                {
                    "metodo_pago": Pago.MetodoPago.EFECTIVO,
                    "total_esperado": 1000,
                    "bebidas": [{
                        "bebida_id": bebida.pk,
                        "cantidad": 1,
                        "precio_unitario_esperado": 1000,
                    }],
                },
                format="json",
            )
            close_old_connections()
            return respuesta.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(lambda _: comprar(), range(2)))

        self.assertEqual(sorted(resultados), [201, 400])
        bebida.refresh_from_db()
        self.assertEqual(bebida.stock, 0)
        self.assertEqual(Pago.objects.filter(socio=socio).count(), 1)
