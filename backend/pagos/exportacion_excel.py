from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .resumen_reembolsos import resumen_reembolsos


MONEDA = '"$"#,##0;[Red]-"$"#,##0'
FECHA = "dd-mm-yyyy hh:mm"


def _nombre_usuario(usuario):
    if usuario is None:
        return ""
    return usuario.get_full_name().strip() or usuario.username


def _nombre_cliente(pago):
    if pago.socio_id:
        return _nombre_usuario(pago.socio)
    externo = pago.obtener_asistente_externo()
    if externo:
        return f"{externo.nombre} {externo.apellido}".strip()
    return "Asistente externo"


def _concepto_detalle(detalle):
    if detalle.bebida_id:
        return detalle.bebida.nombre
    if detalle.clase_id:
        return f"{detalle.get_tipo_display()} - {detalle.clase.get_tipo_display()}"
    if detalle.asistente_externo_id:
        return f"Clase particular - {detalle.asistente_externo.clase.get_tipo_display()}"
    return detalle.get_tipo_display()


def _concepto_membresia(pago):
    membresia = getattr(pago, "membresia", None)
    if membresia is not None:
        return f"Membresía {membresia.get_categoria_display()} - {membresia.nombre_plan_mostrado}"
    return "Membresía - plan no informado"


def _producto_reembolso(reembolso):
    if reembolso.detalle_id:
        return _concepto_detalle(reembolso.detalle)
    if reembolso.credito_id:
        return f"Crédito de clase particular - {reembolso.credito.get_categoria_display()}"
    return "Concepto no informado"


def _fila(hoja, valores):
    hoja.append(valores)
    # Nombres y motivos ingresados por usuarios son texto, nunca fórmulas.
    for celda, valor in zip(hoja[hoja.max_row], valores):
        if isinstance(valor, str):
            celda.data_type = "s"


def _preparar_hoja(hoja, encabezados, anchos):
    _fila(hoja, encabezados)
    for celda in hoja[1]:
        celda.font = Font(color="FFFFFF", bold=True)
        celda.fill = PatternFill(
            start_color="198754", end_color="198754", fill_type="solid"
        )
        celda.alignment = Alignment(vertical="center", wrap_text=True)
    hoja.row_dimensions[1].height = 32
    for indice, ancho in enumerate(anchos, 1):
        hoja.column_dimensions[get_column_letter(indice)].width = ancho
    hoja.freeze_panes = "A2"


def _finalizar_hoja(hoja, columnas_monedas=(), columnas_fechas=(), columnas_texto=()):
    hoja.auto_filter.ref = hoja.dimensions
    for fila in hoja.iter_rows(min_row=2, max_row=hoja.max_row):
        for indice in columnas_monedas:
            fila[indice - 1].number_format = MONEDA
        for indice in columnas_fechas:
            fila[indice - 1].number_format = FECHA
        for indice in columnas_texto:
            fila[indice - 1].alignment = Alignment(vertical="top", wrap_text=True)


def construir_historial_excel(pagos, fecha_local):
    libro = Workbook()
    historial = libro.active
    historial.title = "Historial de pagos"
    detalle_hoja = libro.create_sheet("Detalle de pagos")
    reembolso_hoja = libro.create_sheet("Reembolsos")

    _preparar_hoja(
        historial,
        [
            "ID", "Socio / cliente", "Tipo de pago", "Método de pago",
            "Monto (CLP)", "Estado", "Fecha de pago", "Concepto",
            "Ingreso bruto aprobado (CLP)", "Reembolsado confirmado (CLP)",
            "Ingreso neto (CLP)", "Reembolso pendiente (CLP)",
            "Estado de reembolso",
        ],
        [10, 30, 22, 25, 18, 16, 22, 50, 21, 22, 18, 20, 22],
    )
    _preparar_hoja(
        detalle_hoja,
        [
            "ID pago", "ID detalle", "Socio / cliente", "Tipo de concepto",
            "Concepto / producto", "Cantidad", "Precio histórico unitario (CLP)",
            "Subtotal histórico (CLP)", "Estado de entrega", "Unidades entregadas",
            "Estado del pago", "Fecha de pago",
        ],
        [13, 13, 30, 24, 50, 12, 25, 24, 26, 20, 18, 22],
    )
    _preparar_hoja(
        reembolso_hoja,
        [
            "ID reembolso", "ID pago", "Socio / cliente", "ID detalle", "ID crédito",
            "Concepto / producto", "Cantidad", "Monto (CLP)", "Estado", "Método",
            "Motivo", "Fecha solicitud", "Fecha resolución", "Solicitado por",
            "Resuelto por", "Comprobante adjunto",
        ],
        [15, 12, 30, 13, 13, 48, 12, 18, 18, 20, 50, 23, 23, 25, 25, 21],
    )

    estados = {
        "SIN_REEMBOLSO": "Sin reembolso confirmado",
        "PENDIENTE": "Pendiente",
        "PARCIAL": "Parcial",
        "TOTAL": "Total",
    }

    for pago in pagos:
        cliente = _nombre_cliente(pago)
        fecha = fecha_local(pago.fecha_pago)
        detalles = list(pago.detalles.all())
        reembolsos = list(pago.reembolsos.all())
        monto_confirmado, monto_pendiente, estado = resumen_reembolsos(pago, reembolsos)
        ingreso_bruto = pago.monto if pago.estado == "APROBADO" else 0
        concepto = (
            _concepto_membresia(pago) if pago.tipo_pago == "MEMBRESIA"
            else ", ".join(f"{d.cantidad} x {_concepto_detalle(d)}" for d in detalles)
            or pago.get_tipo_pago_display()
        )

        _fila(historial, [
            pago.id, cliente, pago.get_tipo_pago_display(), pago.get_metodo_pago_display(),
            pago.monto, pago.get_estado_display(), fecha, concepto, ingreso_bruto,
            monto_confirmado, ingreso_bruto - monto_confirmado, monto_pendiente,
            estados[estado],
        ])

        for detalle in detalles:
            es_bebida = detalle.tipo == "BEBIDA"
            _fila(detalle_hoja, [
                pago.id, detalle.id, cliente, detalle.get_tipo_display(),
                _concepto_detalle(detalle), detalle.cantidad,
                detalle.precio_unitario, detalle.subtotal,
                detalle.get_estado_entrega_display(),
                detalle.cantidad_entregada if es_bebida else None,
                pago.get_estado_display(), fecha,
            ])

        if not detalles:
            if pago.tipo_pago == "MEMBRESIA":
                # La membresía representa una compra, no una fila por cada clase del plan.
                _fila(detalle_hoja, [
                    pago.id, None, cliente, "Membresía", concepto, 1,
                    pago.monto, pago.monto, "No aplica", None,
                    pago.get_estado_display(), fecha,
                ])
            else:
                # No reconstruir precios unitarios de pagos antiguos sin detalle.
                _fila(detalle_hoja, [
                    pago.id, None, cliente, pago.get_tipo_pago_display(),
                    "Sin detalle histórico registrado", None, None, None,
                    None, None, pago.get_estado_display(), fecha,
                ])

        for reembolso in reembolsos:
            _fila(reembolso_hoja, [
                reembolso.id, pago.id, cliente, reembolso.detalle_id, reembolso.credito_id,
                _producto_reembolso(reembolso), reembolso.cantidad, reembolso.monto,
                reembolso.get_estado_display(), reembolso.get_metodo_display(),
                reembolso.motivo, fecha_local(reembolso.fecha_creacion),
                fecha_local(reembolso.fecha_resolucion),
                _nombre_usuario(reembolso.duena), _nombre_usuario(reembolso.resuelto_por),
                "Sí" if reembolso.comprobante else "No",
            ])

    _finalizar_hoja(historial, (5, 9, 10, 11, 12), (7,), (8,))
    _finalizar_hoja(detalle_hoja, (7, 8), (12,), (5,))
    _finalizar_hoja(reembolso_hoja, (8,), (12, 13), (6, 11))
    return libro
