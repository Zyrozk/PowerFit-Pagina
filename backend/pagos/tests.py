import json
from datetime import datetime, timedelta, time
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from datetime import time, timedelta

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from django.test import TestCase, override_settings
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from django.utils import timezone
from PIL import Image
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

    def test_aprobar_membresia_musculacion_transferencia(self):
        from membresias.models import Membresia, PlanMembresia, sumar_mes
        from notificaciones.models import Notificacion

        plan = PlanMembresia.objects.create(
            nombre="Musculacion prueba",
            categoria="MUSCULACION",
            precio_clp=50000,
            clases=12,
        )
        imagen = BytesIO()
        Image.new("RGB", (1, 1), color="white").save(imagen, format="PNG")

        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            self.client.force_authenticate(self.socio)
            compra = self.client.post(
                "/api/membresias/comprar/",
                {
                    "plan": plan.codigo,
                    "metodo_pago": "TRANSFERENCIA",
                    "precio_esperado": 50000,
                    "comprobante": SimpleUploadedFile(
                        "comprobante.png",
                        imagen.getvalue(),
                        content_type="image/png",
                    ),
                },
                format="multipart",
            )
            self.assertEqual(compra.status_code, 201, compra.data)
            membresia = Membresia.objects.get(pk=compra.data["id"])
            self.client.force_authenticate(self.duena)

            with self.captureOnCommitCallbacks(execute=True):
                respuesta = self.client.post(
                    f"/api/membresias/{membresia.pk}/resolver/",
                    {"decision": "APROBAR"},
                    format="json",
                )

            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            membresia.refresh_from_db()
            self.assertEqual(membresia.estado, Membresia.Estado.ACTIVA)
            self.assertEqual(membresia.pago.estado, Pago.EstadoPago.APROBADO)
            self.assertEqual(
                membresia.fecha_vencimiento,
                sumar_mes(timezone.localdate(membresia.fecha_aprobacion))
            )
            self.assertTrue(membresia.pago.comprobante)
            self.assertFalse(membresia.pago.boleta)
            self.assertTrue(
                Notificacion.objects.filter(
                    socio=self.socio,
                    tipo="MEMBRESIA_APROBADA",
                    membresia_id_referencia=membresia.pk,
                ).exists()
            )

    def test_duena_descarga_boleta_de_transferencia_sin_confundir_comprobante(self):
        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root,
        ):
            pago = Pago.objects.create(
                socio=self.socio,
                tipo_pago=Pago.TipoPago.MIXTO,
                metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
                monto=1000,
                comprobante=SimpleUploadedFile(
                    "transferencia.png",
                    b"contenido del comprobante",
                    content_type="image/png",
                ),
                boleta=SimpleUploadedFile(
                    "boleta.pdf",
                    b"%PDF-1.4\nboleta historica\n%%EOF",
                    content_type="application/pdf",
                ),
            )
            self.client.force_authenticate(self.duena)
            url = f"/api/pagos/duena/{pago.pk}/boleta/"

            respuesta = self.client.get(url)

            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta["Content-Type"], "application/pdf")
            self.assertIn(
                pago.boleta.name.rsplit("/", 1)[-1],
                respuesta["Content-Disposition"],
            )
            self.assertTrue(
                respuesta["Content-Disposition"].startswith("inline;")
            )
            contenido_boleta = b"".join(respuesta.streaming_content)
            respuesta.close()
            self.assertIn(b"boleta historica", contenido_boleta)

            documento = self.client.get(
                f"/api/pagos/duena/{pago.pk}/documento/"
            )
            self.assertEqual(documento.status_code, 200)
            self.assertIn(
                b"contenido del comprobante",
                b"".join(documento.streaming_content),
            )
            documento.close()

    def test_descarga_boleta_no_exige_tipo_de_pago_especifico(self):
        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root,
        ):
            pago = Pago.objects.create(
                socio=self.socio,
                tipo_pago=Pago.TipoPago.MEMBRESIA,
                metodo_pago=Pago.MetodoPago.EFECTIVO,
                monto=1000,
                boleta=SimpleUploadedFile(
                    "boleta-membresia.png",
                    b"contenido de boleta",
                    content_type="image/png",
                ),
            )
            self.client.force_authenticate(self.duena)

            respuesta = self.client.get(
                f"/api/pagos/duena/{pago.pk}/boleta/"
            )

            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta["Content-Type"], "image/png")
            self.assertIn(
                pago.boleta.name.rsplit("/", 1)[-1],
                respuesta["Content-Disposition"],
            )
            self.assertEqual(
                b"".join(respuesta.streaming_content),
                b"contenido de boleta",
            )
            respuesta.close()

    def test_boleta_inexistente_responde_404_aunque_haya_comprobante(self):
        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root,
        ):
            pago = Pago.objects.create(
                socio=self.socio,
                tipo_pago=Pago.TipoPago.BEBIDAS,
                metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
                monto=1000,
                comprobante=SimpleUploadedFile(
                    "transferencia.png",
                    b"comprobante sin boleta",
                    content_type="image/png",
                ),
            )
            self.client.force_authenticate(self.duena)

            respuesta = self.client.get(
                f"/api/pagos/duena/{pago.pk}/boleta/"
            )

            self.assertEqual(respuesta.status_code, 404)
            self.assertIn("boleta", respuesta.content.decode("utf-8"))

    def test_solo_la_duena_puede_descargar_boletas(self):
        pago = self.crear_pago()
        coach = Usuario.objects.create_user(
            username="coach_boleta",
            email="coach-boleta@example.com",
            password="test",
            rol="COACH",
        )
        url = f"/api/pagos/duena/{pago.pk}/boleta/"

        for usuario in (coach, self.socio):
            with self.subTest(rol=usuario.rol):
                self.client.force_authenticate(usuario)
                respuesta = self.client.get(url)
                self.assertEqual(respuesta.status_code, 403)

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

    def test_detalle_duena_expone_productos_y_reembolsos_disponibles(self):
        pago = self.crear_pago()
        pago.monto = 4000
        pago.estado = Pago.EstadoPago.APROBADO
        pago.save(update_fields=["monto", "estado"])
        producto_elegible = PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=self.bebida,
            cantidad=3,
            precio_unitario=1000,
            subtotal=3000,
            estado_entrega="PENDIENTE_ENTREGA",
        )
        producto_pendiente = PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=self.bebida,
            cantidad=1,
            precio_unitario=1000,
            subtotal=1000,
            estado_entrega="REEMBOLSO_PENDIENTE",
        )
        Reembolso.objects.create(
            pago=pago,
            detalle=producto_elegible,
            cantidad=1,
            monto=1000,
            motivo="Devolución confirmada.",
            metodo=Reembolso.Metodo.EFECTIVO,
            duena=self.duena,
            estado=Reembolso.Estado.CONFIRMADO,
        )
        Reembolso.objects.create(
            pago=pago,
            detalle=producto_pendiente,
            cantidad=1,
            monto=1000,
            motivo="Devolución pendiente.",
            metodo=Reembolso.Metodo.EFECTIVO,
            duena=self.duena,
            estado=Reembolso.Estado.PENDIENTE,
        )
        self.client.force_authenticate(self.duena)

        respuesta = self.client.get(f"/api/pagos/{pago.pk}/detalles/")

        self.assertEqual(respuesta.status_code, 200)
        por_id = {detalle["id"]: detalle for detalle in respuesta.data}
        detalle_disponible = por_id[producto_elegible.pk]
        self.assertTrue(detalle_disponible["elegible_reembolso"])
        self.assertEqual(detalle_disponible["cantidad_comprada"], 3)
        self.assertEqual(detalle_disponible["cantidad_entregada"], 0)
        self.assertEqual(detalle_disponible["cantidad_reembolsada"], 1)
        self.assertEqual(detalle_disponible["cantidad_reembolsable"], 2)
        self.assertEqual(detalle_disponible["precio_unitario_historico"], 1000)
        self.assertEqual(detalle_disponible["monto_maximo_reembolsable"], 2000)
        self.assertEqual(len(detalle_disponible["reembolsos_confirmados"]), 1)
        detalle_bloqueado = por_id[producto_pendiente.pk]
        self.assertFalse(detalle_bloqueado["elegible_reembolso"])
        self.assertEqual(detalle_bloqueado["cantidad_reembolso_pendiente"], 1)
        self.assertEqual(len(detalle_bloqueado["reembolsos_pendientes"]), 1)

    def test_detalle_duena_expone_disponibilidad_real_del_credito(self):
        pago = self.crear_pago()
        pago.tipo_pago = Pago.TipoPago.CLASE_PARTICULAR
        pago.monto = 3500
        pago.estado = Pago.EstadoPago.APROBADO
        pago.save(update_fields=["tipo_pago", "monto", "estado"])
        PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            cantidad=1,
            precio_unitario=3500,
            subtotal=3500,
            estado_entrega="NO_APLICA",
        )
        credito = CreditoClaseParticular.objects.create(
            pago=pago,
            categoria="DIRIGIDA",
        )
        self.client.force_authenticate(self.duena)

        disponible = self.client.get(f"/api/pagos/{pago.pk}/detalles/")
        credito_disponible = disponible.data[0]["credito_clase_particular"]
        self.assertEqual(credito_disponible["id"], credito.pk)
        self.assertEqual(credito_disponible["categoria"], "DIRIGIDA")
        self.assertEqual(credito_disponible["estado"], "VIGENTE")
        self.assertTrue(credito_disponible["disponible_para_reembolso"])
        self.assertEqual(credito_disponible["monto_maximo_reembolsable"], 3500)

        coach = Usuario.objects.create_user(
            username="coach_reembolso_credito",
            email="coach-reembolso-credito@example.com",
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
        Reserva.objects.create(
            socio=self.socio,
            clase=clase,
            credito_particular=credito,
            estado=Reserva.Estado.CONFIRMADA,
            asistencia=Reserva.Asistencia.PENDIENTE,
        )

        con_reserva = self.client.get(f"/api/pagos/{pago.pk}/detalles/")
        credito_reservado = con_reserva.data[0]["credito_clase_particular"]
        self.assertFalse(credito_reservado["disponible_para_reembolso"])
        self.assertEqual(credito_reservado["monto_maximo_reembolsable"], 0)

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


class BebidasPendientesEntregaTests(TestCase):
    def setUp(self):
        self.duena = Usuario.objects.create_user(
            username="duena_entregas",
            email="duena-entregas@example.com",
            password="test",
            rol="DUENA",
        )
        self.coach = Usuario.objects.create_user(
            username="coach_entregas",
            email="coach-entregas@example.com",
            password="test",
            rol="COACH",
        )
        self.otro_coach = Usuario.objects.create_user(
            username="otro_coach_entregas",
            email="otro-coach-entregas@example.com",
            password="test",
            rol="COACH",
        )
        self.socio = Usuario.objects.create_user(
            username="socio_entregas",
            email="socio-entregas@example.com",
            password="test",
            rol="SOCIO",
        )
        self.clase = Clase.objects.create(
            tipo="STEP",
            fecha=timezone.localdate() + timedelta(days=1),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=self.coach,
            cupos=4,
        )
        self.clase_ajena = Clase.objects.create(
            tipo="STEP",
            fecha=timezone.localdate() + timedelta(days=2),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=self.otro_coach,
            cupos=4,
        )
        self.bebida = Bebida.objects.create(
            nombre="Agua lista entrega",
            precio_clp=1000,
            stock=0,
        )
        self.client = APIClient()

    def crear_pago(self, tipo, socio=None):
        return Pago.objects.create(
            socio=socio,
            tipo_pago=tipo,
            metodo_pago=Pago.MetodoPago.EFECTIVO,
            monto=1000,
            estado=Pago.EstadoPago.APROBADO,
        )

    def crear_detalle(self, pago, clase=None, externo=None):
        return PagoDetalle.objects.create(
            pago=pago,
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
            bebida=self.bebida,
            clase=clase,
            asistente_externo=externo,
            cantidad=1,
            precio_unitario=1000,
            subtotal=1000,
            estado_entrega="PENDIENTE_ENTREGA",
        )

    def test_duena_ve_independientes_y_coach_solo_sus_clases_y_entrega(self):
        independiente = self.crear_detalle(
            self.crear_pago(Pago.TipoPago.BEBIDAS, self.socio),
        )
        propio = self.crear_detalle(
            self.crear_pago(Pago.TipoPago.BEBIDAS, self.socio),
            clase=self.clase,
        )
        ajeno = self.crear_detalle(
            self.crear_pago(Pago.TipoPago.BEBIDAS, self.socio),
            clase=self.clase_ajena,
        )
        pago_externo = self.crear_pago(Pago.TipoPago.ASISTENTE_EXTERNO)
        externo = AsistenteExterno.objects.create(
            nombre="Invitada",
            apellido="Entrega",
            telefono="987654",
            clase=self.clase,
            pago=pago_externo,
            responsable=self.coach,
        )
        PagoDetalle.objects.create(
            pago=pago_externo,
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            asistente_externo=externo,
            clase=self.clase,
            cantidad=1,
            precio_unitario=3500,
            subtotal=3500,
            estado_entrega="NO_APLICA",
        )
        externo_bebida = self.crear_detalle(
            pago_externo,
            clase=self.clase,
            externo=externo,
        )
        url = "/api/pagos/entregas/pendientes/"
        self.client.force_authenticate(self.duena)

        todas = self.client.get(url)

        self.assertEqual(todas.status_code, 200)
        por_id = {detalle["detalle_id"]: detalle for detalle in todas.data}
        self.assertEqual(
            set(por_id),
            {independiente.pk, propio.pk, ajeno.pk, externo_bebida.pk},
        )
        self.assertIsNone(por_id[independiente.pk]["clase_id"])
        self.assertEqual(por_id[independiente.pk]["cliente"]["tipo"], "SOCIO")
        self.assertEqual(
            por_id[externo_bebida.pk]["cliente"]["tipo"],
            "ASISTENTE_EXTERNO",
        )
        self.assertEqual(
            por_id[externo_bebida.pk]["cliente"]["telefono"],
            externo.telefono,
        )
        self.assertEqual(
            por_id[externo_bebida.pk]["clase_id"],
            self.clase.pk,
        )
        self.assertEqual(
            por_id[externo_bebida.pk]["cantidad_pendiente"],
            1,
        )
        self.assertEqual(por_id[externo_bebida.pk]["producto"], self.bebida.nombre)
        self.assertEqual(
            por_id[externo_bebida.pk]["estado_pago"],
            Pago.EstadoPago.APROBADO,
        )
        self.assertEqual(
            por_id[externo_bebida.pk]["estado_entrega"],
            "PENDIENTE_ENTREGA",
        )
        self.assertNotIn("comprobante", por_id[externo_bebida.pk])
        self.assertNotIn("boleta", por_id[externo_bebida.pk])

        self.client.force_authenticate(self.coach)
        propias = self.client.get(url)
        self.assertEqual(
            {detalle["detalle_id"] for detalle in propias.data},
            {propio.pk, externo_bebida.pk},
        )
        self.assertEqual(
            self.client.get("/api/pagos/duena/").status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/api/pagos/{ajeno.pago_id}/detalles/"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/api/pagos/duena/{ajeno.pago_id}/documento/"
            ).status_code,
            403,
        )

        entrega_propia = self.client.post(
            f"/api/pagos/detalles/{propio.pk}/entregar/",
            {},
            format="json",
        )
        entrega_ajena = self.client.post(
            f"/api/pagos/detalles/{ajeno.pk}/entregar/",
            {},
            format="json",
        )
        entrega_independiente = self.client.post(
            f"/api/pagos/detalles/{independiente.pk}/entregar/",
            {},
            format="json",
        )
        self.assertEqual(entrega_propia.status_code, 200)
        self.assertEqual(entrega_ajena.status_code, 403)
        self.assertEqual(entrega_independiente.status_code, 403)


class AsistenciaAsistenteExternoTests(TestCase):
    def setUp(self):
        self.duena = Usuario.objects.create_user(
            username="duena_asistencia_externa",
            email="duena-asistencia-externa@example.com",
            password="test",
            rol="DUENA",
        )
        self.coach = Usuario.objects.create_user(
            username="coach_asistencia_externa",
            email="coach-asistencia-externa@example.com",
            password="test",
            rol="COACH",
        )
        self.otro_coach = Usuario.objects.create_user(
            username="otro_coach_asistencia_externa",
            email="otro-coach-asistencia-externa@example.com",
            password="test",
            rol="COACH",
        )
        self.ahora = timezone.make_aware(
            datetime.combine(timezone.localdate(), time(10, 5))
        )
        self.clase = Clase.objects.create(
            tipo="STEP",
            fecha=self.ahora.date(),
            hora_inicio=time(10, 0),
            hora_fin=time(11, 0),
            coach=self.coach,
            cupos=2,
        )
        self.bebida = Bebida.objects.create(
            nombre="Agua asistencia externa",
            precio_clp=1000,
            stock=2,
        )
        self.client = APIClient()

    def registrar_externo(self, usuario=None, **overrides):
        self.client.force_authenticate(usuario or self.coach)
        datos = {
            "nombre": "Ana",
            "apellido": "Externa",
            "telefono": "12345678",
            "clase_id": self.clase.pk,
            "metodo_pago": Pago.MetodoPago.EFECTIVO,
        }
        datos.update(overrides)
        formato = "multipart" if "comprobante" in datos else "json"
        with patch("django.utils.timezone.now", return_value=self.ahora):
            return self.client.post(
                "/api/pagos/asistentes-externos/",
                datos,
                format=formato,
            )

    def registrar_asistencia(self, externo_id, ahora=None):
        with patch(
            "django.utils.timezone.now",
            return_value=ahora or self.ahora,
        ):
            return self.client.post(
                f"/api/pagos/asistentes-externos/{externo_id}/asistencia/",
                {"asistencia": AsistenteExterno.Asistencia.ASISTIO},
                format="json",
            )

    def crear_externo_asistido(self, **overrides):
        registro = self.registrar_externo(**overrides)
        self.assertEqual(registro.status_code, 201, registro.data)
        externo = AsistenteExterno.objects.get(pk=registro.data["asistente"]["id"])
        asistencia = self.registrar_asistencia(externo.pk)
        self.assertEqual(asistencia.status_code, 200, asistencia.data)
        return externo

    def rechazar_pago(self, pago):
        self.client.force_authenticate(self.duena)
        respuesta = self.client.post(
            f"/api/pagos/duena/{pago.pk}/resolver/",
            {
                "decision": "RECHAZAR",
                "motivo_rechazo": "Pago no recibido.",
            },
            format="json",
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        pago.refresh_from_db()
        return respuesta

    def regularizar(
        self,
        externo,
        usuario=None,
        metodo_pago=Pago.MetodoPago.EFECTIVO,
        comprobante=None,
    ):
        self.client.force_authenticate(usuario or self.duena)
        datos = {"metodo_pago": metodo_pago}
        formato = "json"
        if comprobante is not None:
            datos["comprobante"] = comprobante
            formato = "multipart"
        return self.client.post(
            f"/api/pagos/asistentes-externos/{externo.pk}/regularizar/",
            datos,
            format=formato,
        )

    @staticmethod
    def crear_png():
        archivo = BytesIO()
        Image.new("RGB", (1, 1), color="white").save(archivo, format="PNG")
        return archivo.getvalue()

    def test_coach_registra_asistencia_con_pago_pendiente(self):
        registro = self.registrar_externo()
        externo_id = registro.data["asistente"]["id"]

        asistencia = self.registrar_asistencia(externo_id)

        self.assertEqual(registro.status_code, 201)
        self.assertEqual(registro.data["estado"], Pago.EstadoPago.PENDIENTE)
        self.assertEqual(asistencia.status_code, 200)
        self.assertEqual(
            asistencia.data["asistencia"],
            AsistenteExterno.Asistencia.ASISTIO,
        )
        self.assertEqual(asistencia.data["estado_pago"], Pago.EstadoPago.PENDIENTE)
        self.client.force_authenticate(self.duena)
        estadisticas = self.client.get(
            "/api/estadisticas/duena/?periodo=mes"
        )
        self.assertEqual(
            estadisticas.data["asistentes_externos_pagos_pendientes"],
            1,
        )
        self.assertEqual(estadisticas.data["asistentes_externos_asistieron"], 1)

    def test_duena_registra_asistencia_con_pago_pendiente(self):
        registro = self.registrar_externo(self.duena)

        asistencia = self.registrar_asistencia(registro.data["asistente"]["id"])

        self.assertEqual(registro.status_code, 201)
        self.assertEqual(asistencia.status_code, 200)
        self.assertEqual(asistencia.data["estado_pago"], Pago.EstadoPago.PENDIENTE)

    def test_tarjeta_es_metodo_valido_para_registrar_externo(self):
        registro = self.registrar_externo(
            metodo_pago=Pago.MetodoPago.TARJETA,
        )

        self.assertEqual(registro.status_code, 201)
        self.assertEqual(
            registro.data["asistente"]["metodo_pago"],
            Pago.MetodoPago.TARJETA,
        )

    def test_efectivo_tarjeta_es_metodo_valido_para_registrar_externo(self):
        registro = self.registrar_externo(
            metodo_pago=Pago.MetodoPago.EFECTIVO_TARJETA
        )
        self.assertEqual(registro.status_code, 201, registro.data)
        self.assertEqual(
            registro.data["asistente"]["metodo_pago"],
            Pago.MetodoPago.EFECTIVO_TARJETA
        )

    def test_aprobar_externo_transferencia(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            registro = self.registrar_externo(
                metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
                comprobante=SimpleUploadedFile(
                    "comprobante.png",
                    self.crear_png(),
                    content_type="image/png",
                ),
            )
            self.assertEqual(registro.status_code, 201, registro.data)
            externo = AsistenteExterno.objects.get(
                pk=registro.data["asistente"]["id"]
            )
            self.client.force_authenticate(self.duena)
            respuesta = self.client.post(
                f"/api/pagos/duena/{externo.pago_id}/resolver/",
                {"decision": "APROBAR"},
                format="json",
            )
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            externo.pago.refresh_from_db()
            self.assertEqual(externo.pago.estado, Pago.EstadoPago.APROBADO)
            self.assertTrue(externo.pago.comprobante)
            self.assertFalse(externo.pago.boleta)
            detalle = self.client.get(
                f"/api/pagos/{externo.pago_id}/detalles/"
            )
            self.assertEqual(detalle.status_code, 200)
            self.assertIsInstance(detalle.data, list)

    def test_coach_no_puede_resolver_pago_externo(self):
        registro = self.registrar_externo()
        externo = AsistenteExterno.objects.get(pk=registro.data["asistente"]["id"])
        self.client.force_authenticate(self.coach)

        respuesta = self.client.post(
            f"/api/pagos/duena/{externo.pago_id}/resolver/",
            {"decision": "RECHAZAR", "motivo_rechazo": "Sin pago."},
            format="json",
        )

        self.assertEqual(respuesta.status_code, 403)
        externo.pago.refresh_from_db()
        self.assertEqual(externo.pago.estado, Pago.EstadoPago.PENDIENTE)

    def test_otro_coach_no_puede_registrar_asistencia(self):
        registro = self.registrar_externo()
        self.client.force_authenticate(self.otro_coach)

        respuesta = self.registrar_asistencia(registro.data["asistente"]["id"])

        self.assertEqual(respuesta.status_code, 403)

    def test_rechaza_asistencia_mas_de_20_minutos_despues_del_inicio(self):
        registro = self.registrar_externo()

        respuesta = self.registrar_asistencia(
            registro.data["asistente"]["id"],
            ahora=self.ahora + timedelta(minutes=16),
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_no_permite_registrar_asistencia_duplicada(self):
        registro = self.registrar_externo()
        externo_id = registro.data["asistente"]["id"]
        primera = self.registrar_asistencia(externo_id)
        segunda = self.registrar_asistencia(externo_id)

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(segunda.status_code, 400)
        self.assertEqual(
            AsistenteExterno.objects.get(pk=externo_id).asistencia,
            AsistenteExterno.Asistencia.ASISTIO,
        )

    def test_aprobacion_posterior_no_entrega_bebidas_automaticamente(self):
        registro = self.registrar_externo(
            precio_esperado=3500,
            total_esperado=4500,
            bebidas=[{
                "bebida_id": self.bebida.pk,
                "cantidad": 1,
                "precio_unitario_esperado": 1000,
            }],
        )
        externo = AsistenteExterno.objects.get(pk=registro.data["asistente"]["id"])
        detalle = externo.pago.detalles.get(tipo=PagoDetalle.TipoConcepto.BEBIDA)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 1)
        self.assertEqual(detalle.estado_entrega, "PENDIENTE_PAGO")
        self.assertEqual(self.registrar_asistencia(externo.pk).status_code, 200)

        self.client.force_authenticate(self.coach)
        entrega_pendiente = self.client.post(
            f"/api/pagos/detalles/{detalle.pk}/entregar/",
            {},
            format="json",
        )
        self.assertEqual(entrega_pendiente.status_code, 400)

        boleta = SimpleUploadedFile(
            "boleta.pdf",
            b"%PDF-1.4\n%%EOF",
            content_type="application/pdf",
        )
        self.client.force_authenticate(self.duena)
        aprobacion = self.client.post(
            f"/api/pagos/duena/{externo.pago_id}/resolver/",
            {"decision": "APROBAR", "boleta": boleta},
            format="multipart",
        )
        self.assertEqual(aprobacion.status_code, 200)
        self.assertEqual(aprobacion.data["estado"], Pago.EstadoPago.APROBADO)
        detalle.refresh_from_db()
        externo.refresh_from_db()
        self.assertEqual(detalle.estado_entrega, "PENDIENTE_ENTREGA")
        self.assertEqual(detalle.cantidad_entregada, 0)
        self.assertEqual(externo.asistencia, AsistenteExterno.Asistencia.ASISTIO)
        estadisticas = self.client.get(
            "/api/estadisticas/duena/?periodo=mes"
        )
        self.assertEqual(
            estadisticas.data["asistentes_externos_pagos_aprobados"],
            1,
        )
        entrega_aprobada = self.client.post(
            f"/api/pagos/detalles/{detalle.pk}/entregar/",
            {},
            format="json",
        )
        self.assertEqual(entrega_aprobada.status_code, 200)
        self.assertEqual(entrega_aprobada.data["estado_entrega"], "ENTREGADA")

    def test_transaccion_transferencia_y_reintento_con_tarjeta(self):
        externo = self.crear_externo_asistido()
        self.rechazar_pago(externo.pago)
        comprobante = SimpleUploadedFile(
            "comprobante-regularizacion.png",
            self.crear_png(),
            content_type="image/png",
        )

        transferencia = self.regularizar(
            externo,
            metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
            comprobante=comprobante,
        )

        self.assertEqual(transferencia.status_code, 201, transferencia.data)
        pago_transferencia = Pago.objects.get(pk=transferencia.data["id"])
        self.assertEqual(
            pago_transferencia.comprobante.name.rsplit("/", 1)[-1],
            "comprobante-regularizacion.png",
        )
        self.rechazar_pago(pago_transferencia)
        tarjeta = self.regularizar(
            externo,
            metodo_pago=Pago.MetodoPago.TARJETA,
        )

        self.assertEqual(tarjeta.status_code, 201, tarjeta.data)
        self.assertEqual(
            Pago.objects.filter(
                detalles__asistente_externo=externo,
                detalles__tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
            ).distinct().count(),
            3,
        )
        self.assertEqual(
            Pago.objects.get(pk=tarjeta.data["id"]).metodo_pago,
            Pago.MetodoPago.TARJETA,
        )

    def test_rechazo_posterior_conserva_asistencia_pago_comprobante_cupo_y_metricas(self):
        comprobante = SimpleUploadedFile(
            "comprobante.png",
            self.crear_png(),
            content_type="image/png",
        )
        registro = self.registrar_externo(
            metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
            comprobante=comprobante,
            precio_esperado=3500,
            total_esperado=4500,
            bebidas_json=json.dumps([{
                "bebida_id": self.bebida.pk,
                "cantidad": 1,
                "precio_unitario_esperado": 1000,
            }]),
        )
        self.assertEqual(registro.status_code, 201)
        externo = AsistenteExterno.objects.get(pk=registro.data["asistente"]["id"])
        detalle_bebida = externo.pago.detalles.get(
            tipo=PagoDetalle.TipoConcepto.BEBIDA,
        )
        nombre_comprobante = externo.pago.comprobante.name
        self.assertTrue(nombre_comprobante)
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 1)
        self.assertEqual(detalle_bebida.estado_entrega, "PENDIENTE_PAGO")
        self.assertEqual(self.registrar_asistencia(externo.pk).status_code, 200)

        self.client.force_authenticate(self.duena)
        rechazo = self.client.post(
            f"/api/pagos/duena/{externo.pago_id}/resolver/",
            {
                "decision": "RECHAZAR",
                "motivo_rechazo": "Transferencia no recibida.",
            },
            format="json",
        )

        self.assertEqual(rechazo.status_code, 200)
        self.assertEqual(rechazo.data["estado"], Pago.EstadoPago.RECHAZADO)
        externo.pago.refresh_from_db()
        self.assertEqual(externo.pago.comprobante.name, nombre_comprobante)
        externo.refresh_from_db()
        self.assertEqual(externo.estado_registro, AsistenteExterno.EstadoRegistro.ACTIVO)
        self.assertEqual(externo.asistencia, AsistenteExterno.Asistencia.ASISTIO)
        detalle_bebida.refresh_from_db()
        self.bebida.refresh_from_db()
        self.assertEqual(detalle_bebida.estado_entrega, "ANULADA")
        self.assertEqual(self.bebida.stock, 2)
        self.assertFalse(
            registro.data["asistente"][
                "pendiente_regularizacion_administrativa"
            ]
        )
        listado = self.client.get(
            "/api/pagos/asistentes-externos/listado/"
        )
        self.assertTrue(
            listado.data[0]["pendiente_regularizacion_administrativa"]
        )

        clase = self.client.get(f"/api/clases/{self.clase.pk}/")
        estadisticas = self.client.get(
            "/api/estadisticas/duena/?periodo=mes"
        )
        self.assertEqual(clase.data["cupos_ocupados"], 1)
        self.assertEqual(estadisticas.data["asistentes_externos"], 1)
        self.assertEqual(estadisticas.data["asistentes_externos_asistieron"], 1)
        self.assertEqual(estadisticas.data["asistentes_externos_pagos_rechazados"], 1)
        self.assertEqual(
            estadisticas.data["asistentes_externos_pendientes_regularizacion"],
            1,
        )
        self.assertEqual(estadisticas.data["ingresos_brutos_clp"], 0)

    def test_duena_descarga_boleta_de_un_pago_regularizado(self):
        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root,
        ):
            externo = self.crear_externo_asistido()
            self.rechazar_pago(externo.pago)
            regularizacion = self.regularizar(externo)
            self.assertEqual(
                regularizacion.status_code,
                201,
                regularizacion.data,
            )
            pago_id = regularizacion.data["id"]
            boleta = SimpleUploadedFile(
                "boleta-regularizacion.pdf",
                b"%PDF-1.4\nboleta regularizada\n%%EOF",
                content_type="application/pdf",
            )
            aprobacion = self.client.post(
                f"/api/pagos/duena/{pago_id}/resolver/",
                {"decision": "APROBAR", "boleta": boleta},
                format="multipart",
            )
            self.assertEqual(aprobacion.status_code, 200, aprobacion.data)

            descarga = self.client.get(
                f"/api/pagos/duena/{pago_id}/boleta/"
            )

            self.assertEqual(descarga.status_code, 200)
            self.assertEqual(descarga["Content-Type"], "application/pdf")
            self.assertIn(
                b"boleta regularizada",
                b"".join(descarga.streaming_content),
            )
            descarga.close()

    def test_regularizacion_de_duena_conserva_pago_original_precio_y_cupo(self):
        comprobante = SimpleUploadedFile(
            "comprobante-original.png",
            self.crear_png(),
            content_type="image/png",
        )
        externo = self.crear_externo_asistido(
            metodo_pago=Pago.MetodoPago.TRANSFERENCIA,
            comprobante=comprobante,
            precio_esperado=3500,
            total_esperado=4500,
            bebidas_json=json.dumps([{
                "bebida_id": self.bebida.pk,
                "cantidad": 1,
                "precio_unitario_esperado": 1000,
            }]),
        )
        pago_original = externo.pago
        detalle_original = pago_original.detalles.get(
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
        )
        self.rechazar_pago(pago_original)
        nombre_comprobante = pago_original.comprobante.name
        metodo_pago_original = pago_original.metodo_pago
        motivo_original = pago_original.motivo_rechazo
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 2)

        regularizacion = self.regularizar(externo)

        self.assertEqual(regularizacion.status_code, 201, regularizacion.data)
        pago_nuevo = Pago.objects.get(pk=regularizacion.data["id"])
        detalle_nuevo = pago_nuevo.detalles.get()
        pago_original.refresh_from_db()
        externo.refresh_from_db()
        self.assertEqual(pago_original.estado, Pago.EstadoPago.RECHAZADO)
        self.assertEqual(pago_original.motivo_rechazo, motivo_original)
        self.assertEqual(pago_original.comprobante.name, nombre_comprobante)
        self.assertEqual(pago_original.metodo_pago, metodo_pago_original)
        self.assertEqual(pago_nuevo.estado, Pago.EstadoPago.PENDIENTE)
        self.assertEqual(pago_nuevo.monto, detalle_original.subtotal)
        self.assertEqual(
            detalle_nuevo.precio_unitario,
            detalle_original.precio_unitario,
        )
        self.assertEqual(detalle_nuevo.subtotal, detalle_original.subtotal)
        self.assertEqual(detalle_nuevo.asistente_externo_id, externo.pk)
        self.assertEqual(pago_nuevo.detalles.count(), 1)
        self.assertEqual(
            pago_nuevo.detalles.get().tipo,
            PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
        )
        self.bebida.refresh_from_db()
        self.assertEqual(self.bebida.stock, 2)
        self.assertEqual(externo.pago_id, pago_original.pk)
        self.assertEqual(externo.asistencia, AsistenteExterno.Asistencia.ASISTIO)
        self.assertEqual(AsistenteExterno.objects.filter(clase=self.clase).count(), 1)
        self.assertEqual(
            regularizacion.data["asistente_externo"]["telefono"],
            externo.telefono,
        )

        self.client.force_authenticate(self.duena)
        pagos = self.client.get("/api/pagos/duena/")
        pagos_externo = [
            item for item in pagos.data
            if item["asistente_externo"]
            and item["asistente_externo"]["id"] == externo.pk
        ]
        self.assertEqual(len(pagos_externo), 2)
        self.assertEqual(
            {item["estado"] for item in pagos_externo},
            {Pago.EstadoPago.RECHAZADO, Pago.EstadoPago.PENDIENTE},
        )

    def test_coach_no_puede_regularizar_pago_externo(self):
        externo = self.crear_externo_asistido()
        self.rechazar_pago(externo.pago)

        respuesta = self.regularizar(externo, usuario=self.coach)

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(
            Pago.objects.filter(
                detalles__asistente_externo=externo,
                detalles__tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                estado=Pago.EstadoPago.PENDIENTE,
            ).count(),
            0,
        )

    def test_no_permite_intentos_pendientes_duplicados(self):
        externo = self.crear_externo_asistido()
        self.rechazar_pago(externo.pago)

        primero = self.regularizar(externo)
        segundo = self.regularizar(externo)

        self.assertEqual(primero.status_code, 201)
        self.assertEqual(segundo.status_code, 400)
        self.assertEqual(
            Pago.objects.filter(
                detalles__asistente_externo=externo,
                detalles__tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
                estado=Pago.EstadoPago.PENDIENTE,
            ).distinct().count(),
            1,
        )

    def test_aprobar_regularizacion_cierra_aviso_y_suma_ingreso_una_vez(self):
        externo = self.crear_externo_asistido()
        pago_original = externo.pago
        monto_historico = pago_original.detalles.get(
            tipo=PagoDetalle.TipoConcepto.CLASE_PARTICULAR,
        ).subtotal
        self.rechazar_pago(pago_original)
        regularizacion = self.regularizar(externo)
        pago_nuevo_id = regularizacion.data["id"]
        boleta = SimpleUploadedFile(
            "boleta-regularizacion.pdf",
            b"%PDF-1.4\n%%EOF",
            content_type="application/pdf",
        )
        self.client.force_authenticate(self.duena)

        aprobacion = self.client.post(
            f"/api/pagos/duena/{pago_nuevo_id}/resolver/",
            {"decision": "APROBAR", "boleta": boleta},
            format="multipart",
        )

        self.assertEqual(aprobacion.status_code, 200, aprobacion.data)
        externo.refresh_from_db()
        self.assertEqual(externo.asistencia, AsistenteExterno.Asistencia.ASISTIO)
        self.assertEqual(AsistenteExterno.objects.filter(clase=self.clase).count(), 1)
        listado = self.client.get("/api/pagos/asistentes-externos/listado/")
        self.assertFalse(
            listado.data[0]["pendiente_regularizacion_administrativa"]
        )
        estadisticas = self.client.get(
            "/api/estadisticas/duena/?periodo=mes"
        )
        self.assertEqual(estadisticas.data["asistentes_externos_asistieron"], 1)
        self.assertEqual(estadisticas.data["asistentes_externos_pagos_rechazados"], 1)
        self.assertEqual(estadisticas.data["asistentes_externos_pagos_aprobados"], 1)
        self.assertEqual(estadisticas.data["ingresos_brutos_clp"], monto_historico)

    def test_rechazo_de_regularizacion_conserva_asistencia_y_permite_rastreo(self):
        externo = self.crear_externo_asistido()
        self.rechazar_pago(externo.pago)
        regularizacion = self.regularizar(externo)

        self.rechazar_pago(Pago.objects.get(pk=regularizacion.data["id"]))

        externo.refresh_from_db()
        self.assertEqual(externo.asistencia, AsistenteExterno.Asistencia.ASISTIO)
        self.assertEqual(externo.estado_registro, AsistenteExterno.EstadoRegistro.ACTIVO)
        self.assertEqual(AsistenteExterno.objects.filter(clase=self.clase).count(), 1)
        listado = self.client.get("/api/pagos/asistentes-externos/listado/")
        self.assertTrue(
            listado.data[0]["pendiente_regularizacion_administrativa"]
        )
        pagos = self.client.get("/api/pagos/duena/")
        self.assertEqual(
            len([
                pago for pago in pagos.data
                if pago["asistente_externo"]
                and pago["asistente_externo"]["id"] == externo.pk
            ]),
            2,
        )
        estadisticas = self.client.get(
            "/api/estadisticas/duena/?periodo=mes"
        )
        self.assertEqual(estadisticas.data["asistentes_externos_asistieron"], 1)
        self.assertEqual(estadisticas.data["asistentes_externos_pagos_rechazados"], 2)
        self.assertEqual(
            estadisticas.data["asistentes_externos_pendientes_regularizacion"],
            1,
        )
        self.assertEqual(estadisticas.data["ingresos_brutos_clp"], 0)

    def test_no_se_regulariza_si_ya_hay_un_pago_aprobado(self):
        externo = self.crear_externo_asistido()
        boleta = SimpleUploadedFile(
            "boleta-original.pdf",
            b"%PDF-1.4\n%%EOF",
            content_type="application/pdf",
        )
        self.client.force_authenticate(self.duena)
        aprobacion = self.client.post(
            f"/api/pagos/duena/{externo.pago_id}/resolver/",
            {"decision": "APROBAR", "boleta": boleta},
            format="multipart",
        )
        self.assertEqual(aprobacion.status_code, 200)

        regularizacion = self.regularizar(externo)

        self.assertEqual(regularizacion.status_code, 400)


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
