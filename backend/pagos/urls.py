
from django.urls import path
from .views import (
    HistorialPagosView,
    ExportarPagosExcelView,
    PagosDuenaView,
    DocumentoPagoDuenaView,
    BoletaPagoDuenaView,
    BoletaPagoSocioView,
    BebidasView,
    BebidaDuenaView,
    BebidaImagenView,
    ComprarBebidasView,
    DetalleEntregaView,
    BebidasPendientesEntregaView,
    RegistrarAsistenteExternoView,
    RegularizarPagoAsistenteExternoView,
    ReembolsosView,
    ResolverPagoProductoView,
    ResolverReembolsoView,
    ReembolsoDocumentoView,
    AsistentesExternosView,
    AsistenciaAsistenteExternoView,
    DetallesPagoView,
    CancelarCompraBebidasView,
)
from .views_datos_bancarios import DatosBancariosView

urlpatterns = [
    path(
        "historial/",
        HistorialPagosView.as_view(),
        name="historial-pagos"
    ),
    path(
        "exportar-excel/",
        ExportarPagosExcelView.as_view(),
        name="exportar-pagos-excel"
    ),
    path(
        "duena/",
        PagosDuenaView.as_view(),
        name="pagos-duena"
    ),
    path(
        "duena/<int:pago_id>/documento/",
        DocumentoPagoDuenaView.as_view(),
        name="documento-pago-duena"
    ),
    path(
        "duena/<int:pago_id>/boleta/",
        BoletaPagoDuenaView.as_view(),
        name="boleta-pago-duena"
    ),
    path(
        "socio/<int:pago_id>/boleta/",
        BoletaPagoSocioView.as_view(),
        name="boleta-pago-socio"
    ),
    path(
    "datos-bancarios/",
    DatosBancariosView.as_view(),
    name="datos-bancarios"
    ),
    path("bebidas/", BebidasView.as_view(), name="bebidas"),
    path("bebidas/<int:pk>/imagen/", BebidaImagenView.as_view(), name="bebida-imagen"),
    path("bebidas/administrar/", BebidaDuenaView.as_view(), name="bebidas-administrar"),
    path("bebidas/administrar/<int:pk>/", BebidaDuenaView.as_view(), name="bebida-administrar-detalle"),
    path("bebidas/comprar/", ComprarBebidasView.as_view(), name="comprar-bebidas"),
    path("<int:pago_id>/cancelar-compra/", CancelarCompraBebidasView.as_view(), name="cancelar-compra-bebidas"),
    path("<int:pago_id>/detalles/", DetallesPagoView.as_view(), name="detalles-pago"),
    path("detalles/<int:detalle_id>/entregar/", DetalleEntregaView.as_view(), name="entregar-producto"),
    path("entregas/pendientes/", BebidasPendientesEntregaView.as_view(), name="bebidas-pendientes-entrega"),
    path("asistentes-externos/", RegistrarAsistenteExternoView.as_view(), name="registrar-asistente-externo"),
    path("asistentes-externos/listado/", AsistentesExternosView.as_view(), name="asistentes-externos"),
    path("asistentes-externos/<int:pk>/asistencia/", AsistenciaAsistenteExternoView.as_view(), name="asistencia-asistente-externo"),
    path("asistentes-externos/<int:pk>/regularizar/", RegularizarPagoAsistenteExternoView.as_view(), name="regularizar-pago-asistente-externo"),
    path("reembolsos/", ReembolsosView.as_view(), name="reembolsos"),
    path("reembolsos/<int:pk>/resolver/", ResolverReembolsoView.as_view(), name="resolver-reembolso"),
    path("reembolsos/<int:pk>/documento/", ReembolsoDocumentoView.as_view(), name="documento-reembolso"),
    path("duena/<int:pago_id>/resolver/", ResolverPagoProductoView.as_view(), name="resolver-pago-producto"),
]
