import { useEffect, useRef, useState } from "react";
import API_URL, { apiFetch } from "../services/api";

const METODOS_REEMBOLSO = [
  ["EFECTIVO", "Efectivo"],
  ["TARJETA", "Tarjeta"],
  ["TRANSFERENCIA", "Transferencia"],
];

function formatearMonto(monto) {
  return new Intl.NumberFormat("es-CL", {
    style: "currency",
    currency: "CLP",
    maximumFractionDigits: 0,
  }).format(monto || 0);
}

async function leerJson(respuesta) {
  const texto = await respuesta.text();
  if (!texto) {
    return {};
  }
  try {
    return JSON.parse(texto);
  } catch {
    return { detail: texto };
  }
}

function mensajeError(datos, predeterminado) {
  if (typeof datos.detail === "string") {
    return datos.detail;
  }
  if (typeof datos.error === "string") {
    return datos.error;
  }
  for (const valor of Object.values(datos)) {
    if (typeof valor === "string") {
      return valor;
    }
    if (Array.isArray(valor) && typeof valor[0] === "string") {
      return valor[0];
    }
  }
  return predeterminado;
}

function nombreDetalle(detalle) {
  if (detalle.bebida_nombre) {
    return detalle.bebida_nombre;
  }
  if (detalle.asistente_externo) {
    return "Clase particular · asistente externo";
  }
  if (detalle.tipo === "CLASE_PARTICULAR") {
    return "Clase particular";
  }
  if (detalle.tipo === "BEBIDA") {
    return "Bebida";
  }
  return detalle.tipo;
}

function nombreArchivo(respuesta, alternativo) {
  const contenido = respuesta.headers.get("Content-Disposition") || "";
  const coincidencia = contenido.match(
    /filename\*=(?:UTF-8'')?([^;]+)|filename="?([^";]+)"?/i,
  );
  const valor = coincidencia?.[1] || coincidencia?.[2];
  if (!valor) {
    return alternativo;
  }
  try {
    return decodeURIComponent(valor.replaceAll('"', ""));
  } catch {
    return valor.replaceAll('"', "");
  }
}

async function descargarArchivo(url, nombreAlternativo) {
  const respuesta = await apiFetch(url);
  if (!respuesta.ok) {
    const datos = await leerJson(respuesta);
    throw new Error(
      mensajeError(datos, "No se pudo descargar el documento."),
    );
  }

  const archivo = await respuesta.blob();
  const urlTemporal = URL.createObjectURL(archivo);
  const enlace = document.createElement("a");
  enlace.href = urlTemporal;
  const extensiones = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
  };
  const extension = extensiones[archivo.type] || "bin";
  enlace.download = nombreArchivo(
    respuesta,
    `${nombreAlternativo}.${extension}`,
  );
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  window.setTimeout(() => URL.revokeObjectURL(urlTemporal), 1000);
}

function DetallePagoAdmin({ pago, accessToken, alActualizar, cerrar }) {
  const [detalles, setDetalles] = useState([]);
  const [reembolsos, setReembolsos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [detalleCargado, setDetalleCargado] = useState(false);
  const [error, setError] = useState("");
  const [objetivo, setObjetivo] = useState(null);
  const [cantidad, setCantidad] = useState(1);
  const [motivo, setMotivo] = useState("");
  const [metodo, setMetodo] = useState("EFECTIVO");
  const [comprobante, setComprobante] = useState(null);
  const [comprobantesResolucion, setComprobantesResolucion] = useState({});
  const [operacion, setOperacion] = useState("");
  const [descargando, setDescargando] = useState("");
  const [revision, setRevision] = useState(0);
  const dialogo = useRef(null);

  useEffect(() => {
    const elemento = dialogo.current;
    if (!elemento) return;
    if (!elemento.open) elemento.showModal();
    return () => {
      if (elemento.open) elemento.close();
    };
  }, []);

  useEffect(() => {
    const controlador = new AbortController();
    const cargar = async () => {
      setCargando(true);
      setDetalleCargado(false);
      setError("");
      try {
        const [respuestaDetalle, respuestaReembolso] = await Promise.all([
          apiFetch(`${API_URL}/pagos/${pago.id}/detalles/`, {
            signal: controlador.signal,
          }),
          apiFetch(`${API_URL}/pagos/reembolsos/`, {
            signal: controlador.signal,
          }),
        ]);
        const [datosDetalle, datosReembolso] = await Promise.all([
          leerJson(respuestaDetalle),
          leerJson(respuestaReembolso),
        ]);
        if (!respuestaDetalle.ok) {
          throw new Error(
            mensajeError(datosDetalle, "No se pudieron consultar los detalles del pago."),
          );
        }
        if (!respuestaReembolso.ok) {
          throw new Error(
            mensajeError(datosReembolso, "No se pudieron consultar los reembolsos."),
          );
        }
        if (!Array.isArray(datosDetalle) || !Array.isArray(datosReembolso)) {
          throw new Error("El servidor devolvió un formato de detalle inválido.");
        }
        setDetalles(datosDetalle);
        setReembolsos(
          datosReembolso.filter(
            (reembolso) => Number(reembolso.pago) === Number(pago.id),
          ),
        );
        setDetalleCargado(true);
      } catch (err) {
        if (err.name !== "AbortError") {
          setError(err.message);
        }
      } finally {
        if (!controlador.signal.aborted) {
          setCargando(false);
        }
      }
    };
    cargar();
    return () => controlador.abort();
  }, [accessToken, pago.id, revision]);

  const recargar = () => {
    setRevision((anterior) => anterior + 1);
    alActualizar();
  };

  const iniciarSolicitudDetalle = (detalle) => {
    setObjetivo({
      detalleId: detalle.id,
      cantidadMaxima: detalle.cantidad_reembolsable,
      montoMaximo: detalle.monto_maximo_reembolsable,
      precioUnitario: detalle.precio_unitario_historico,
      producto: detalle.bebida_nombre || "Clase particular",
    });
    setCantidad(1);
    setMotivo("");
    setMetodo("EFECTIVO");
    setComprobante(null);
    setError("");
  };

  const iniciarSolicitudCredito = (detalle, credito) => {
    setObjetivo({
      creditoId: credito.id,
      cantidadMaxima: 1,
      montoMaximo: credito.monto_maximo_reembolsable,
      precioUnitario: credito.monto_maximo_reembolsable,
      producto: `Crédito ${credito.categoria_nombre}`,
      detalleId: detalle.id,
    });
    setCantidad(1);
    setMotivo("");
    setMetodo("EFECTIVO");
    setComprobante(null);
    setError("");
  };

  const solicitarReembolso = async (evento) => {
    evento.preventDefault();
    if (!objetivo) {
      return;
    }

    const unidades = objetivo.creditoId ? 1 : Number(cantidad);
    if (
      !Number.isInteger(unidades) ||
      unidades < 1 ||
      unidades > objetivo.cantidadMaxima ||
      !motivo.trim()
    ) {
      setError("Revisa la cantidad disponible y el motivo del reembolso.");
      return;
    }

    const monto = objetivo.creditoId
      ? objetivo.montoMaximo
      : Math.min(
        unidades * objetivo.precioUnitario,
        objetivo.montoMaximo,
      );
    const confirmacion = window.confirm(
      `¿Registrar una solicitud de reembolso por ${formatearMonto(monto)}? ` +
        "Esto solo registra una solicitud administrativa; no realizará una transferencia bancaria.",
    );
    if (!confirmacion) {
      return;
    }

    setOperacion("crear");
    setError("");
    try {
      const formulario = new FormData();
      formulario.append("pago_id", String(pago.id));
      if (objetivo.creditoId) {
        formulario.append("credito_id", String(objetivo.creditoId));
      } else {
        formulario.append("detalle_id", String(objetivo.detalleId));
      }
      formulario.append("cantidad", String(unidades));
      formulario.append("motivo", motivo.trim());
      formulario.append("metodo", metodo);
      if (comprobante) {
        formulario.append("comprobante", comprobante);
      }

      const respuesta = await apiFetch(`${API_URL}/pagos/reembolsos/`, {
        method: "POST",
        body: formulario,
      });
      const datos = await leerJson(respuesta);
      if (!respuesta.ok) {
        throw new Error(
          mensajeError(datos, "No se pudo registrar la solicitud de reembolso."),
        );
      }
      setObjetivo(null);
      setComprobante(null);
      recargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setOperacion("");
    }
  };

  const resolverReembolso = async (reembolso, decision) => {
    const confirmando = decision === "CONFIRMAR";
    const archivo = comprobantesResolucion[reembolso.id];
    if (
      confirmando &&
      reembolso.metodo === "TRANSFERENCIA" &&
      !reembolso.tiene_comprobante &&
      !archivo
    ) {
      setError(
        "Adjunta el comprobante de devolución para confirmar esta transferencia.",
      );
      return;
    }
    const accion = confirmando
      ? "registrar como confirmado"
      : "rechazar";
    const aviso = confirmando
      ? " Esto solo actualiza el registro administrativo y no transfiere dinero."
      : "";
    if (
      !window.confirm(
        `¿Confirmas ${accion} el reembolso #${reembolso.id} por ${formatearMonto(reembolso.monto)}?${aviso}`,
      )
    ) {
      return;
    }

    setOperacion(`resolver-${reembolso.id}`);
    setError("");
    try {
      const formulario = new FormData();
      formulario.append("decision", decision);
      if (archivo) {
        formulario.append("comprobante", archivo);
      }
      const respuesta = await apiFetch(
        `${API_URL}/pagos/reembolsos/${reembolso.id}/resolver/`,
        {
          method: "POST",
          body: formulario,
        },
      );
      const datos = await leerJson(respuesta);
      if (!respuesta.ok) {
        throw new Error(
          mensajeError(datos, "No se pudo resolver el reembolso."),
        );
      }
      setComprobantesResolucion((anteriores) => {
        const siguientes = { ...anteriores };
        delete siguientes[reembolso.id];
        return siguientes;
      });
      recargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setOperacion("");
    }
  };

  const descargar = async (tipo, url, alternativo) => {
    setDescargando(tipo);
    setError("");
    try {
      await descargarArchivo(url, alternativo);
    } catch (err) {
      setError(err.message);
    } finally {
      setDescargando("");
    }
  };

  const descargarComprobante = () =>
    descargar(
      "comprobante",
      `${API_URL}/pagos/duena/${pago.id}/documento/`,
      `pago_${pago.id}_comprobante`,
    );

  const descargarBoleta = () =>
    descargar(
      "boleta",
      `${API_URL}/pagos/duena/${pago.id}/boleta/`,
      `pago_${pago.id}_boleta`,
    );

  const montoConfirmado = detalleCargado
    ? reembolsos.reduce((total, reembolso) =>
        reembolso.estado === "CONFIRMADO" ? total + Number(reembolso.monto) : total,
      0)
    : Number(pago.monto_reembolsado_confirmado || 0);
  const ingresoBruto = pago.estado === "APROBADO" ? Number(pago.monto) : 0;
  const cliente = pago.socio_nombre || "Cliente";
  const fechaPago = new Date(pago.fecha_pago).toLocaleString("es-CL", {
    timeZone: "America/Santiago",
  });

  return (
    <dialog
      ref={dialogo}
      className="pago-detalle-admin"
      aria-labelledby="titulo-detalle-pago"
      onCancel={(evento) => {
        evento.preventDefault();
        if (!operacion) cerrar();
      }}
    >
      <div className="pago-detalle-admin-encabezado">
        <div>
          <h3 id="titulo-detalle-pago">Pago #{pago.id}: detalle y reembolsos</h3>
          <p>
            {cliente} · {pago.concepto || pago.tipo_pago_nombre}
          </p>
        </div>
        <button type="button" className="panel-salir" onClick={cerrar} disabled={Boolean(operacion)}>
          Cerrar detalle
        </button>
      </div>

      <dl className="pago-resumen">
        <div><dt>Monto histórico</dt><dd>{formatearMonto(pago.monto)}</dd></div>
        <div><dt>Método de pago</dt><dd>{pago.metodo_pago_nombre || pago.metodo_pago}</dd></div>
        <div><dt>Estado</dt><dd>{pago.estado_nombre || pago.estado}</dd></div>
        <div><dt>Fecha del pago</dt><dd>{fechaPago}</dd></div>
        <div><dt>Reembolsos confirmados</dt><dd>{formatearMonto(montoConfirmado)}</dd></div>
        <div><dt>Ingreso neto del pago</dt><dd>{formatearMonto(ingresoBruto - montoConfirmado)}</dd></div>
      </dl>

      {pago.motivo_rechazo && <p>Motivo del rechazo: {pago.motivo_rechazo}</p>}

      <div className="pago-documentos">
        {pago.metodo_pago === "TRANSFERENCIA" && pago.tiene_comprobante && (
          <button
            type="button"
            className="panel-salir"
            disabled={Boolean(descargando)}
            onClick={descargarComprobante}
          >
            {descargando === "comprobante"
              ? "Descargando comprobante..."
              : "Descargar comprobante de transferencia"}
          </button>
        )}
        {pago.tiene_boleta && (
          <button
            type="button"
            className="panel-salir"
            disabled={Boolean(descargando)}
            onClick={descargarBoleta}
          >
            {descargando === "boleta"
              ? "Descargando boleta..."
              : "Descargar boleta"}
          </button>
        )}
        {!pago.tiene_comprobante && !pago.tiene_boleta && (
          <p>Este pago no tiene documentos disponibles.</p>
        )}
      </div>

      {error && (
        <p className="camara-error" role="alert">
          {error}
        </p>
      )}
      {cargando ? (
        <p role="status">Consultando detalle histórico y reembolsos...</p>
      ) : !detalleCargado ? (
        <button type="button" className="panel-salir" onClick={() => setRevision((valor) => valor + 1)}>
          Reintentar consulta
        </button>
      ) : (
        <>
          <div className="pago-detalles-lista">
            {detalles.map((detalle) => {
              const unidad = detalle.precio_unitario_historico ??
                detalle.precio_unitario;
              const credito = detalle.credito_clase_particular;
              return (
                <article className="pago-detalle-item" key={detalle.id}>
                  <h4>
                    {nombreDetalle(detalle)}
                  </h4>
                  <p>
                    Cantidad: {detalle.cantidad_comprada ?? detalle.cantidad}
                    {" · "}Precio histórico unitario: {formatearMonto(unidad)}
                    {" · "}Subtotal histórico: {formatearMonto(detalle.subtotal)}
                  </p>
                  {detalle.estado_entrega && (
                    <p>Estado de entrega: {detalle.estado_entrega}</p>
                  )}
                  {detalle.cantidad_entregada !== undefined && (
                    <p>
                      Entregadas: {detalle.cantidad_entregada}
                      {" · "}Reembolsadas: {detalle.cantidad_reembolsada}
                      {" · "}Pendientes: {detalle.cantidad_reembolso_pendiente}
                      {" · "}Aún reembolsables: {detalle.cantidad_reembolsable}
                    </p>
                  )}
                  {detalle.elegible_reembolso && (
                    <p>
                      Máximo reembolsable:{" "}
                      {formatearMonto(detalle.monto_maximo_reembolsable)}
                    </p>
                  )}
                  {detalle.elegible_reembolso &&
                    detalle.cantidad_reembolsable > 0 && (
                      <button
                        type="button"
                        className="opcion-boton"
                        onClick={() => iniciarSolicitudDetalle(detalle)}
                      >
                        Solicitar reembolso de este detalle
                      </button>
                    )}
                  {credito && (
                    <div className="pago-credito-reembolso">
                      <h5>Crédito particular #{credito.id}</h5>
                      <p>
                        {credito.categoria_nombre} · Estado: {credito.estado}
                        {" · "}Disponible para reembolso:{" "}
                        {credito.disponible_para_reembolso ? "Sí" : "No"}
                      </p>
                      <p>
                        Máximo:{" "}
                        {formatearMonto(credito.monto_maximo_reembolsable)}
                      </p>
                      {credito.disponible_para_reembolso && (
                        <button
                          type="button"
                          className="opcion-boton"
                          onClick={() =>
                            iniciarSolicitudCredito(detalle, credito)
                          }
                        >
                          Solicitar reembolso del crédito
                        </button>
                      )}
                    </div>
                  )}
                  {[
                    ...(detalle.reembolsos_pendientes || []),
                    ...(detalle.reembolsos_confirmados || []),
                  ].map((reembolso) => (
                    <p key={reembolso.id}>
                      Reembolso #{reembolso.id}: {reembolso.estado} ·{" "}
                      {formatearMonto(reembolso.monto)}
                    </p>
                  ))}
                  {credito && [
                    ...(credito.reembolsos_pendientes || []),
                    ...(credito.reembolsos_confirmados || []),
                  ].map((reembolso) => (
                    <p key={`credito-${reembolso.id}`}>
                      Reembolso de crédito #{reembolso.id}: {reembolso.estado} ·{" "}
                      {formatearMonto(reembolso.monto)}
                    </p>
                  ))}
                </article>
              );
            })}
            {detalles.length === 0 && (
              <p>
                {pago.tipo_pago === "MEMBRESIA"
                  ? `Membresía histórica: ${pago.concepto || "sin detalle adicional"}.`
                  : "Este pago no tiene conceptos detallados."}
              </p>
            )}
          </div>

          {objetivo && (
            <form
              className="formulario-reembolso"
              onSubmit={solicitarReembolso}
            >
              <h4>Registrar solicitud para {objetivo.producto}</h4>
              {!objetivo.creditoId && (
                <label className="campo">
                  Cantidad (máximo {objetivo.cantidadMaxima})
                  <input
                    type="number"
                    min="1"
                    max={objetivo.cantidadMaxima}
                    step="1"
                    value={cantidad}
                    onChange={(evento) => setCantidad(evento.target.value)}
                    required
                  />
                </label>
              )}
              <label className="campo">
                Motivo
                <textarea
                  maxLength="1000"
                  value={motivo}
                  onChange={(evento) => setMotivo(evento.target.value)}
                  required
                />
              </label>
              <label className="campo">
                Método de devolución a registrar
                <select
                  value={metodo}
                  onChange={(evento) => setMetodo(evento.target.value)}
                >
                  {METODOS_REEMBOLSO.map(([valor, texto]) => (
                    <option value={valor} key={valor}>
                      {texto}
                    </option>
                  ))}
                </select>
              </label>
              <label className="campo">
                Comprobante opcional (JPG, PNG, WEBP o PDF, máximo 10 MB)
                <input
                  type="file"
                  accept=".jpg,.jpeg,.png,.webp,.pdf"
                  onChange={(evento) =>
                    setComprobante(evento.target.files?.[0] || null)
                  }
                />
              </label>
              <p>
                El sistema registra la solicitud. No realiza cobros ni
                devoluciones bancarias automáticas.
              </p>
              <div className="camara-acciones">
                <button
                  type="submit"
                  className="opcion-boton"
                  disabled={Boolean(operacion)}
                >
                  {operacion === "crear"
                    ? "Registrando..."
                    : "Confirmar solicitud"}
                </button>
                <button
                  type="button"
                  className="panel-salir"
                  onClick={() => setObjetivo(null)}
                  disabled={Boolean(operacion)}
                >
                  Cancelar
                </button>
              </div>
            </form>
          )}

          <div className="solicitudes-reembolso">
            <h4>Solicitudes de reembolso de este pago</h4>
            {reembolsos.length === 0 ? (
              <p>No existen solicitudes de reembolso.</p>
            ) : (
              reembolsos.map((reembolso) => (
                <article
                  className="solicitud-reembolso-item"
                  key={reembolso.id}
                >
                  <p>
                    #{reembolso.id} ·{" "}
                    {reembolso.detalle
                      ? `Detalle #${reembolso.detalle}`
                      : `Crédito #${reembolso.credito}`}
                    {" · "}{reembolso.estado}
                    {" · "}{formatearMonto(reembolso.monto)}
                  </p>
                  <p>
                    {reembolso.metodo} · {reembolso.motivo}
                  </p>
                  {reembolso.tiene_comprobante && (
                    <button
                      type="button"
                      className="panel-salir"
                      disabled={Boolean(descargando)}
                      onClick={() =>
                        descargar(
                          `reembolso-${reembolso.id}`,
                          `${API_URL}/pagos/reembolsos/${reembolso.id}/documento/`,
                          `reembolso_${reembolso.id}_comprobante`,
                        )
                      }
                    >
                      Descargar comprobante de reembolso
                    </button>
                  )}
                  {reembolso.estado === "PENDIENTE" && (
                    <div className="camara-acciones">
                      {reembolso.metodo === "TRANSFERENCIA" &&
                        !reembolso.tiene_comprobante && (
                          <label className="campo">
                            Comprobante requerido para confirmar
                            <input
                              type="file"
                              accept=".jpg,.jpeg,.png,.webp,.pdf"
                              onChange={(evento) =>
                                setComprobantesResolucion((anteriores) => ({
                                  ...anteriores,
                                  [reembolso.id]:
                                    evento.target.files?.[0] || null,
                                }))
                              }
                            />
                          </label>
                        )}
                      <button
                        type="button"
                        className="opcion-boton"
                        disabled={Boolean(operacion)}
                        onClick={() =>
                          resolverReembolso(reembolso, "CONFIRMAR")
                        }
                      >
                        {operacion === `resolver-${reembolso.id}`
                          ? "Procesando..."
                          : "Registrar como confirmado"}
                      </button>
                      <button
                        type="button"
                        className="panel-salir"
                        disabled={Boolean(operacion)}
                        onClick={() =>
                          resolverReembolso(reembolso, "RECHAZAR")
                        }
                      >
                        Rechazar solicitud
                      </button>
                    </div>
                  )}
                </article>
              ))
            )}
          </div>
        </>
      )}
    </dialog>
  );
}

export default DetallePagoAdmin;
