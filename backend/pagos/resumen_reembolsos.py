def resumen_reembolsos(pago, reembolsos=None):
    if reembolsos is None:
        reembolsos = list(pago.reembolsos.all())

    confirmado = sum(r.monto for r in reembolsos if r.estado == "CONFIRMADO")
    pendiente = sum(r.monto for r in reembolsos if r.estado == "PENDIENTE")
    if confirmado >= pago.monto and confirmado:
        estado = "TOTAL"
    elif confirmado:
        estado = "PARCIAL"
    elif any(r.estado == "PENDIENTE" for r in reembolsos):
        estado = "PENDIENTE"
    else:
        estado = "SIN_REEMBOLSO"
    return confirmado, pendiente, estado
