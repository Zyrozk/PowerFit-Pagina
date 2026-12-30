import { useEffect, useState } from "react";
import API_URL, { apiFetch } from "../services/api";
import DetallePagoAdmin from "./DetallePagoAdmin";

function extraerLista(datos, origen) {
  if (Array.isArray(datos)) {
    return datos;
  }
  if (Array.isArray(datos.results)) {
    return datos.results;
  }
  throw new Error(`El servidor devolvió una lista inválida de ${origen}.`);
}

function HistorialPagos({ accessToken, volver }) {
  const [pagos, setPagos] = useState([]);
  const [fechaInicio, setFechaInicio] = useState("");
  const [fechaFin, setFechaFin] = useState("");
  const [filtros, setFiltros] = useState({
    inicio: "",
    fin: "",
  });
  const [filtroRapido, setFiltroRapido] = useState("");
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [pagoSeleccionado, setPagoSeleccionado] = useState(null);
  const [actualizacion, setActualizacion] = useState(0);

  useEffect(() => {
    const controlador = new AbortController();

    const obtenerPagos = async () => {
      setCargando(true);
      setError("");

      try {
        const parametros = new URLSearchParams();

        if (filtros.inicio) {
          parametros.append("fecha_inicio", filtros.inicio);
        }

        if (filtros.fin) {
          parametros.append("fecha_fin", filtros.fin);
        }

        const consulta = parametros.toString();

        const url = `${API_URL}/pagos/historial/${
          consulta ? `?${consulta}` : ""
        }`;

        const [respuesta, respuestaDuena, respuestaMembresias] =
          await Promise.all([
            apiFetch(url, { signal: controlador.signal }),
            apiFetch(`${API_URL}/pagos/duena/`, {
              signal: controlador.signal,
            }),
            apiFetch(`${API_URL}/membresias/`, {
              signal: controlador.signal,
            }),
          ]);

        if (!respuesta.ok) {
          throw new Error("No se pudo obtener el historial de pagos.");
        }
        if (!respuestaDuena.ok) {
          throw new Error("No se pudo obtener el detalle administrativo de los pagos.");
        }
        if (!respuestaMembresias.ok) {
          throw new Error("No se pudo obtener la categoría histórica de las membresías.");
        }

        const [datos, datosDuena, datosMembresias] = await Promise.all([
          respuesta.json(),
          respuestaDuena.json(),
          respuestaMembresias.json(),
        ]);
        const historial = extraerLista(datos, "pagos");
        const pagosDuena = extraerLista(datosDuena, "pagos administrativos");
        const membresias = extraerLista(datosMembresias, "membresías");
        const pagosDuenaPorId = new Map(
          pagosDuena.map((pago) => [Number(pago.id), pago]),
        );
        const membresiaPorPago = new Map(
          membresias.map((membresia) => [
            Number(membresia.pago),
            membresia,
          ]),
        );
        const intentosPorAsistente = new Map();
        pagosDuena.forEach((pago) => {
          if (!pago.asistente_externo?.id) {
            return;
          }
          const idExterno = Number(pago.asistente_externo.id);
          const intentos = intentosPorAsistente.get(idExterno) || [];
          intentos.push(pago);
          intentosPorAsistente.set(idExterno, intentos);
        });
        const idsRegularizacion = new Set();
        intentosPorAsistente.forEach((intentos) => {
          if (intentos.length < 2) {
            return;
          }
          intentos
            .sort((a, b) =>
              new Date(a.fecha_pago) - new Date(b.fecha_pago) ||
              Number(a.id) - Number(b.id),
            )
            .slice(1)
            .forEach((pago) => idsRegularizacion.add(Number(pago.id)));
        });

        setPagos(
          historial.map((pago) => {
            const administrativo = pagosDuenaPorId.get(Number(pago.id));
            const membresia = membresiaPorPago.get(Number(pago.id));
            return {
              ...pago,
              concepto: administrativo?.concepto || "",
              tiene_comprobante:
                administrativo?.tiene_comprobante === true,
              tiene_boleta:
                administrativo?.tiene_boleta === true ||
                pago.tiene_boleta === true,
              membresia: membresia || null,
              es_regularizacion: idsRegularizacion.has(Number(pago.id)),
            };
          }),
        );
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

    obtenerPagos();

    return () => controlador.abort();
  }, [accessToken, filtros, actualizacion]);

  const convertirFecha = (fecha) => {
    const anio = fecha.getFullYear();
    const mes = String(fecha.getMonth() + 1).padStart(2, "0");
    const dia = String(fecha.getDate()).padStart(2, "0");

    return `${anio}-${mes}-${dia}`;
  };

  const aplicarFiltroRapido = (tipo) => {
    const hoy = new Date();
    const inicio = new Date(
      hoy.getFullYear(),
      hoy.getMonth(),
      hoy.getDate()
    );

    if (tipo === "semana") {
      inicio.setDate(inicio.getDate() - 7);
    }

    if (tipo === "mes") {
      inicio.setMonth(inicio.getMonth() - 1);
    }

    if (tipo === "seis_meses") {
      inicio.setMonth(inicio.getMonth() - 6);
    }

    const fechaDesde = convertirFecha(inicio);
    const fechaHasta = convertirFecha(hoy);

    setFechaInicio(fechaDesde);
    setFechaFin(fechaHasta);

    setFiltroRapido(tipo);
    setError("");

    setFiltros({
      inicio: fechaDesde,
      fin: fechaHasta,
    });
  };

  const aplicarFiltros = (e) => {
    e.preventDefault();

    if (fechaInicio && fechaFin && fechaInicio > fechaFin) {
      setError(
        "La fecha de inicio no puede ser posterior a la fecha de término."
      );
      return;
    }

    setError("");
    setFiltroRapido("");

    setFiltros({
      inicio: fechaInicio,
      fin: fechaFin,
    });
  };

  const limpiarFiltros = () => {
    setFechaInicio("");
    setFechaFin("");
    setFiltroRapido("");
    setError("");

    setFiltros({
      inicio: "",
      fin: "",
    });
  };

  const [exportando, setExportando] = useState(false);
const [errorExportacion, setErrorExportacion] = useState("");

const exportarExcel = async () => {
  setErrorExportacion("");
  setExportando(true);

  try {
    const parametros = new URLSearchParams();

    if (filtros.inicio) {
      parametros.append("fecha_inicio", filtros.inicio);
    }

    if (filtros.fin) {
      parametros.append("fecha_fin", filtros.fin);
    }

    const consulta = parametros.toString();

    const url = `${API_URL}/pagos/exportar-excel/${
      consulta ? `?${consulta}` : ""
    }`;

    const respuesta = await apiFetch(url);

    if (!respuesta.ok) {
      throw new Error("No se pudo exportar el historial de pagos.");
    }

    const archivo = await respuesta.blob();
    const enlaceTemporal = URL.createObjectURL(archivo);

    const formatearFechaArchivo = (fecha) => {
  if (!fecha) return "";

  const [anio, mes, dia] = fecha.split("-");
  return `${dia}-${mes}-${anio}`;
};

    let nombreArchivo = "historial_pagos_completo.xlsx";

    if (filtros.inicio && filtros.fin) {
    const inicio = formatearFechaArchivo(filtros.inicio);
    const fin = formatearFechaArchivo(filtros.fin);

    nombreArchivo = `historial_pagos_${inicio}_al_${fin}.xlsx`;
    } else if (filtros.inicio) {
    const inicio = formatearFechaArchivo(filtros.inicio);

    nombreArchivo = `historial_pagos_desde_${inicio}.xlsx`;
    } else if (filtros.fin) {
    const fin = formatearFechaArchivo(filtros.fin);

    nombreArchivo = `historial_pagos_hasta_${fin}.xlsx`;
    }

    const enlace = document.createElement("a");
    enlace.href = enlaceTemporal;
    enlace.download = nombreArchivo;

    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();

    setTimeout(() => URL.revokeObjectURL(enlaceTemporal), 1000);
  } catch (err) {
    setErrorExportacion(err.message);
  } finally {
    setExportando(false);
  }
};

  const formatearMonto = (monto) => {
    return new Intl.NumberFormat("es-CL", {
      style: "currency",
      currency: "CLP",
      maximumFractionDigits: 0,
    }).format(monto);
  };

  const formatearFecha = (fecha) => {
    return new Date(fecha).toLocaleString("es-CL");
  };

  const obtenerConcepto = (pago) => {
    if (pago.membresia) {
      const categorias = {
        DIRIGIDA: "Dirigida",
        MUSCULACION: "Musculación",
      };
      const categoria =
        categorias[pago.membresia.categoria] ||
        pago.membresia.categoria ||
        "categoría no informada";
      const meses = Number(pago.membresia.duracion_meses || 1);
      const cupos = Number(pago.membresia.clases_por_mes || pago.membresia.clases_totales);
      const periodo = meses > 1 && cupos > 0 ? ` · ${meses} meses · ${cupos} clases/mes` : "";
      return `Membresía ${categoria} · ${
        pago.membresia.nombre_plan || pago.concepto || "Plan"
      }${periodo}`;
    }
    if (pago.tipo_pago === "ASISTENTE_EXTERNO") {
      return pago.es_regularizacion
        ? `Regularización · ${pago.concepto || "Clase particular"}`
        : `Asistente externo · ${pago.concepto || "Clase particular"}`;
    }
    return pago.concepto || pago.tipo_pago_nombre;
  };
  const pagoSeleccionadoActual = pagos.find(
    (pago) => pago.id === pagoSeleccionado,
  );

  return (
    <div className="panel-contenedor">
      <main className="panel-contenido">
        <button className="panel-salir" onClick={volver}>
          Volver al panel
        </button>

        <div className="panel-bienvenida">
          <h2>Historial de pagos</h2>
          <p>
            Consulta los pagos registrados en PowerFit Copiapó.
          </p>
        </div>

        <div className="filtros-rapidos">
          <h3>Búsqueda rápida</h3>

          <div className="filtros-rapidos-botones">
            <button
              type="button"
              className={`filtro-rapido ${
                filtroRapido === "semana" ? "activo" : ""
              }`}
              onClick={() => aplicarFiltroRapido("semana")}
            >
              Última semana
            </button>

            <button
              type="button"
              className={`filtro-rapido ${
                filtroRapido === "mes" ? "activo" : ""
              }`}
              onClick={() => aplicarFiltroRapido("mes")}
            >
              Último mes
            </button>

            <button
              type="button"
              className={`filtro-rapido ${
                filtroRapido === "seis_meses" ? "activo" : ""
              }`}
              onClick={() => aplicarFiltroRapido("seis_meses")}
            >
              Últimos 6 meses
            </button>
          </div>
        </div>

        <form onSubmit={aplicarFiltros} className="filtros-pagos">
          <div className="campo">
            <label htmlFor="fechaInicio">
              Fecha de inicio
            </label>
            <input
              id="fechaInicio"
              type="date"
              value={fechaInicio}
              onChange={(e) => {
                setFechaInicio(e.target.value);
                setFiltroRapido("");
              }}
            />
          </div>

          <div className="campo">
            <label htmlFor="fechaFin">
              Fecha de término
            </label>
            <input
              id="fechaFin"
              type="date"
              value={fechaFin}
              onChange={(e) => {
                setFechaFin(e.target.value);
                setFiltroRapido("");
              }}
            />
          </div>

          <button type="submit" className="opcion-boton">
            Filtrar
          </button>

          <button
            type="button"
            className="panel-salir"
            onClick={limpiarFiltros}
          >
            Limpiar
          </button>
        </form>


        <div className="exportar-contenedor">
        <button
            type="button"
            className="opcion-boton"
            onClick={exportarExcel}
            disabled={exportando || cargando || Boolean(error)}
        >
            {exportando ? "Exportando..." : "📥 Exportar a Excel"}
        </button>

        {errorExportacion && (
            <p style={{ color: "#dc3545" }}>
            {errorExportacion}
            </p>
        )}
        </div>

        {cargando && <p>Cargando pagos...</p>}

        {error && (
          <p style={{ color: "#dc3545" }}>{error}</p>
        )}

        {!cargando && !error && (
          <div className="tabla-contenedor">
            <table className="tabla-pagos">
              <thead>
                <tr>
                  <th>Socio / cliente</th>
                  <th>Concepto</th>
                  <th>Método</th>
                  <th>Monto histórico</th>
                  <th>Estado</th>
                  <th>Reembolsos</th>
                  <th>Fecha</th>
                  <th>Detalle</th>
                </tr>
              </thead>

              <tbody>
                {pagos.map((pago) => (
                  <tr key={pago.id}>
                    <td>
                      {pago.socio_nombre ||
                        pago.asistente_externo?.nombre ||
                        "Sin socio asociado"}
                      {pago.asistente_externo?.telefono && (
                        <small className="pago-cliente-secundario">
                          Externo · {pago.asistente_externo.telefono}
                        </small>
                      )}
                    </td>
                    <td>
                      {obtenerConcepto(pago)}
                      <small className="pago-cliente-secundario">
                        {pago.tipo_pago_nombre}
                      </small>
                    </td>
                    <td>{pago.metodo_pago_nombre}</td>
                    <td>{formatearMonto(pago.monto)}</td>
                    <td>{pago.estado_nombre}</td>
                    <td>
                      {pago.estado_reembolso === "SIN_REEMBOLSO"
                        ? "Sin reembolsos"
                        : pago.estado_reembolso}
                      {pago.monto_reembolsado_confirmado > 0 && (
                        <small className="pago-cliente-secundario">
                          Confirmados:{" "}
                          {formatearMonto(
                            pago.monto_reembolsado_confirmado,
                          )}
                        </small>
                      )}
                    </td>
                    <td>{formatearFecha(pago.fecha_pago)}</td>
                    <td>
                      <button
                        type="button"
                        className="panel-salir"
                        aria-haspopup="dialog"
                        aria-expanded={pagoSeleccionado === pago.id}
                        onClick={() =>
                          setPagoSeleccionado((actual) =>
                            actual === pago.id ? null : pago.id,
                          )
                        }
                      >
                        {pagoSeleccionado === pago.id
                          ? "Cerrar"
                          : "Detalle y reembolsos"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            {pagos.length === 0 && (
              <p>
                No se encontraron pagos para las fechas seleccionadas.
              </p>
            )}
          </div>
        )}

        {pagoSeleccionadoActual && (
          <DetallePagoAdmin
            key={pagoSeleccionado}
            pago={pagoSeleccionadoActual}
            accessToken={accessToken}
            alActualizar={() =>
              setActualizacion((anterior) => anterior + 1)
            }
            cerrar={() => setPagoSeleccionado(null)}
          />
        )}
      </main>
    </div>
  );
}

export default HistorialPagos;