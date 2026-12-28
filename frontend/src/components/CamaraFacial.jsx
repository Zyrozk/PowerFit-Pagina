import { useEffect, useRef, useState } from "react";
import API_URL, { apiFetch } from "../services/api";
import {
  analizarRostroLocal,
  crearDetectorFacialLocal,
} from "../services/deteccionFacialLocal";

const ENDPOINT = `${API_URL}/usuarios/enrolamiento-facial/`;
const FOTOGRAMAS_ESTABLES = 4;
const MAXIMO_FOTOGRAMA = 1024 * 1024;

function CamaraFacial({
  socio,
  consentimientoVerificado,
  volver,
  alGuardar,
}) {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const detectorRef = useRef(null);
  const montadoRef = useRef(false);
  const ejecutandoRef = useRef(false);
  const ejecucionRef = useRef(0);
  const frameRequestRef = useRef(null);
  const desafioRef = useRef(null);
  const fotogramasRef = useRef([]);
  const pasoRef = useRef(0);
  const estabilidadRef = useRef(0);
  const ultimoTiempoVideoRef = useRef(-1);
  const estadoAccionRef = useRef("");

  const [camaraActiva, setCamaraActiva] = useState(false);
  const [cargando, setCargando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");
  const [fotografia, setFotografia] = useState(null);
  const [archivoFotografia, setArchivoFotografia] = useState(null);
  const [guardado, setGuardado] = useState(false);
  const [desafio, setDesafio] = useState(null);
  const [cantidadFotogramas, setCantidadFotogramas] = useState(0);
  const [pruebaActiva, setPruebaActiva] = useState(false);
  const [pruebaCapturada, setPruebaCapturada] = useState(false);
  const [pasoActual, setPasoActual] = useState(0);
  const [estadoAccion, setEstadoAccion] = useState("");

  const establecerEstadoAccion = (mensaje) => {
    if (estadoAccionRef.current !== mensaje) {
      estadoAccionRef.current = mensaje;
      setEstadoAccion(mensaje);
    }
  };

  const detenerBucle = () => {
    ejecutandoRef.current = false;
    if (frameRequestRef.current !== null) {
      cancelAnimationFrame(frameRequestRef.current);
      frameRequestRef.current = null;
    }
  };

  const liberarDetector = () => {
    detectorRef.current?.close();
    detectorRef.current = null;
  };

  const detenerCamara = () => {
    detenerBucle();
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCamaraActiva(false);
  };

  const limpiarPrueba = () => {
    ejecucionRef.current += 1;
    detenerBucle();
    desafioRef.current = null;
    fotogramasRef.current = [];
    pasoRef.current = 0;
    estabilidadRef.current = 0;
    ultimoTiempoVideoRef.current = -1;
    estadoAccionRef.current = "";
    setDesafio(null);
    setCantidadFotogramas(0);
    setPruebaActiva(false);
    setPruebaCapturada(false);
    setPasoActual(0);
    setEstadoAccion("");
    setFotografia(null);
    setArchivoFotografia(null);
    if (canvasRef.current) {
      canvasRef.current.width = 0;
      canvasRef.current.height = 0;
    }
  };

  const cancelarPrueba = () => {
    limpiarPrueba();
    detenerCamara();
    liberarDetector();
    setCargando(false);
    setError("");
  };

  const iniciarCamara = async () => {
    limpiarPrueba();
    detenerCamara();
    liberarDetector();
    setError("");
    setCargando(true);
    const ejecucion = ejecucionRef.current;

    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Este navegador no permite acceder a la cámara.");
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: "user",
          width: { ideal: 640 },
          height: { ideal: 480 },
        },
        audio: false,
      });

      if (
        !montadoRef.current ||
        ejecucion !== ejecucionRef.current
      ) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }

      streamRef.current = stream;
      setCamaraActiva(true);
    } catch (err) {
      if (
        !montadoRef.current ||
        ejecucion !== ejecucionRef.current
      ) {
        return;
      }

      if (err.name === "NotAllowedError") {
        setError("No se otorgó permiso para utilizar la cámara.");
      } else if (err.name === "NotFoundError") {
        setError("No se encontró una cámara conectada al computador.");
      } else {
        setError(err.message || "No se pudo iniciar la cámara.");
      }
      detenerCamara();
    } finally {
      if (
        montadoRef.current &&
        ejecucion === ejecucionRef.current
      ) {
        setCargando(false);
      }
    }
  };

  useEffect(() => {
    if (camaraActiva && videoRef.current && streamRef.current) {
      const video = videoRef.current;
      video.srcObject = streamRef.current;
      video.play().catch(() => {
        setError("No se pudo reproducir la cámara.");
      });
    }
  }, [camaraActiva]);

  const capturarImagen = async (
    nombre,
    anchoMaximo = 640,
    calidad = 0.82,
    maximoBytes = MAXIMO_FOTOGRAMA,
  ) => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (
      !video ||
      !canvas ||
      video.readyState < 2 ||
      !video.videoWidth ||
      !video.videoHeight
    ) {
      throw new Error("La cámara todavía no está lista.");
    }

    const escala = Math.min(1, anchoMaximo / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * escala);
    canvas.height = Math.round(video.videoHeight * escala);
    const contexto = canvas.getContext("2d");
    if (!contexto) {
      throw new Error("No se pudo capturar la imagen.");
    }

    contexto.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => {
      canvas.toBlob(resolve, "image/jpeg", calidad);
    });
    if (!blob) {
      throw new Error("No se pudo generar la imagen.");
    }
    if (blob.size > maximoBytes) {
      throw new Error(
        `La imagen supera el máximo de ${Math.floor(maximoBytes / 1024 / 1024)} MB.`,
      );
    }

    return new File([blob], nombre, { type: "image/jpeg" });
  };

  const comprobarEjecucion = (ejecucion) => {
    if (
      !montadoRef.current ||
      ejecucion !== ejecucionRef.current
    ) {
      throw new Error("PRUEBA_CANCELADA");
    }
  };

  const fallarPrueba = (mensaje) => {
    limpiarPrueba();
    detenerCamara();
    liberarDetector();
    setCargando(false);
    setError(mensaje);
  };

  const iniciarDeteccion = (ejecucion) => {
    ejecutandoRef.current = true;

    const analizarFrame = async (timestamp) => {
      frameRequestRef.current = null;
      if (
        !ejecutandoRef.current ||
        ejecucion !== ejecucionRef.current
      ) {
        return;
      }

      const desafioActual = desafioRef.current;
      if (
        !desafioActual ||
        Date.now() >= desafioActual.expiraEn
      ) {
        fallarPrueba(
          "El desafío expiró. Activa la cámara y solicita uno nuevo.",
        );
        return;
      }

      const video = videoRef.current;
      if (!video || video.readyState < 2) {
        frameRequestRef.current = requestAnimationFrame(analizarFrame);
        return;
      }
      if (video.currentTime === ultimoTiempoVideoRef.current) {
        frameRequestRef.current = requestAnimationFrame(analizarFrame);
        return;
      }
      ultimoTiempoVideoRef.current = video.currentTime;

      try {
        const resultado = detectorRef.current.detectForVideo(
          video,
          timestamp,
        );
        const analisis = analizarRostroLocal(resultado.faceLandmarks);
        if (analisis.cantidadRostros === 0) {
          estabilidadRef.current = 0;
          establecerEstadoAccion("Ubica tu rostro frente a la cámara.");
        } else if (analisis.cantidadRostros > 1) {
          estabilidadRef.current = 0;
          establecerEstadoAccion(
            "Debe aparecer una sola persona en la imagen.",
          );
        } else {
          const esperado =
            desafioActual.secuencia[pasoRef.current];
          const accionValida =
            analisis.ojos === esperado.ojos &&
            analisis.cabeza === esperado.cabeza;

          estabilidadRef.current = accionValida
            ? estabilidadRef.current + 1
            : 0;

          establecerEstadoAccion(
            accionValida
              ? "Acción detectada. Mantén la posición."
              : "Esperando que completes la acción indicada.",
          );

          if (estabilidadRef.current >= FOTOGRAMAS_ESTABLES) {
            estabilidadRef.current = 0;
            const numeroPaso = pasoRef.current;
            const fotograma = await capturarImagen(
              `fotograma_${numeroPaso + 1}.jpg`,
            );
            comprobarEjecucion(ejecucion);
            fotogramasRef.current = [
              ...fotogramasRef.current,
              fotograma,
            ];
            const cantidad = fotogramasRef.current.length;
            setCantidadFotogramas(cantidad);

            if (numeroPaso === desafioActual.secuencia.length - 1) {
              const fotoFinal = await capturarImagen(
                "rostro.jpeg",
                1280,
                0.9,
                5 * 1024 * 1024,
              );
              comprobarEjecucion(ejecucion);
              setArchivoFotografia(fotoFinal);
              setFotografia(
                canvasRef.current.toDataURL("image/jpeg", 0.9),
              );
              setPruebaCapturada(true);
              setPruebaActiva(false);
              establecerEstadoAccion(
                "Prueba completada y fotografía final capturada.",
              );
              detenerCamara();
              liberarDetector();
              setCargando(false);
              return;
            }

            pasoRef.current += 1;
            setPasoActual(pasoRef.current);
            establecerEstadoAccion(
              "Acción capturada. Continúa con la siguiente instrucción.",
            );
          }
        }
      } catch (err) {
        if (
          err.message === "PRUEBA_CANCELADA" ||
          ejecucion !== ejecucionRef.current
        ) {
          return;
        }
        fallarPrueba(
          err.message || "No se pudo analizar el rostro localmente.",
        );
        return;
      }

      if (
        ejecutandoRef.current &&
        ejecucion === ejecucionRef.current
      ) {
        frameRequestRef.current = requestAnimationFrame(analizarFrame);
      }
    };

    frameRequestRef.current = requestAnimationFrame(analizarFrame);
  };

  const iniciarPruebaVida = async () => {
    if (
      !consentimientoVerificado ||
      !camaraActiva ||
      cargando ||
      guardando ||
      pruebaActiva
    ) {
      return;
    }

    const ejecucion = ++ejecucionRef.current;
    setError("");
    setCargando(true);
    setPruebaActiva(true);
    setPruebaCapturada(false);
    setDesafio(null);
    desafioRef.current = null;
    fotogramasRef.current = [];
    pasoRef.current = 0;
    ultimoTiempoVideoRef.current = -1;
    setCantidadFotogramas(0);
    setPasoActual(0);
    establecerEstadoAccion("Solicitando un desafío vigente al servidor...");

    try {
      const formulario = new FormData();
      formulario.append("accion", "generar_desafio");
      formulario.append("socio_id", String(socio.id));
      const respuesta = await apiFetch(ENDPOINT, {
        method: "POST",
        body: formulario,
      });
      const datos = await respuesta.json().catch(() => ({}));
      comprobarEjecucion(ejecucion);

      if (!respuesta.ok) {
        const motivos = Array.isArray(datos.motivos)
          ? datos.motivos.join(" ")
          : "";
        throw new Error(
          [datos.error, datos.detail, motivos]
            .filter(Boolean)
            .join(" ") || "No se pudo generar la prueba de vida.",
        );
      }
      if (
        !datos.token_desafio ||
        !Array.isArray(datos.secuencia) ||
        datos.secuencia.length !== 5 ||
        !Array.isArray(datos.instrucciones) ||
        datos.instrucciones.length !== datos.secuencia.length ||
        !Number.isFinite(datos.vigencia_segundos) ||
        datos.vigencia_segundos <= 0
      ) {
        throw new Error("El servidor no entregó un desafío válido.");
      }

      const expiracion =
        Date.now() + datos.vigencia_segundos * 1000;
      const desafioVigente = {
        ...datos,
        expiraEn: expiracion,
      };
      desafioRef.current = desafioVigente;
      setDesafio(desafioVigente);
      setPasoActual(0);
      establecerEstadoAccion(datos.instrucciones[0]);

      const detector = await crearDetectorFacialLocal();
      if (
        !montadoRef.current ||
        ejecucion !== ejecucionRef.current
      ) {
        detector.close();
        return;
      }
      detectorRef.current = detector;
      if (Date.now() >= expiracion) {
        throw new Error(
          "El desafío expiró al preparar la cámara. Solicita uno nuevo.",
        );
      }
      iniciarDeteccion(ejecucion);
    } catch (err) {
      if (
        !montadoRef.current ||
        ejecucion !== ejecucionRef.current ||
        err.message === "PRUEBA_CANCELADA"
      ) {
        return;
      }
      limpiarPrueba();
      liberarDetector();
      setPruebaActiva(false);
      setCargando(false);
      setError(
        err.message ||
          "No se pudo iniciar la prueba de vida.",
      );
    } finally {
      if (
        montadoRef.current &&
        ejecucion === ejecucionRef.current
      ) {
        setCargando(false);
      }
    }
  };

  const confirmarFotografia = async () => {
    if (guardando || guardado) {
      return;
    }
    if (!consentimientoVerificado) {
      setError("El socio no tiene un consentimiento vigente confirmado.");
      return;
    }
    if (!archivoFotografia || !desafioRef.current) {
      setError("Completa la prueba y captura automáticamente la fotografía final.");
      return;
    }
    if (Date.now() >= desafioRef.current.expiraEn) {
      fallarPrueba(
        "El desafío expiró. Activa la cámara y solicita uno nuevo.",
      );
      return;
    }
    if (fotogramasRef.current.length < 5) {
      setError("Faltan fotogramas de la secuencia facial.");
      return;
    }

    setGuardando(true);
    setError("");
    try {
      const formulario = new FormData();
      formulario.append("socio_id", String(socio.id));
      formulario.append("imagen", archivoFotografia);
      formulario.append(
        "token_desafio",
        desafioRef.current.token_desafio,
      );
      fotogramasRef.current.forEach((fotograma) => {
        formulario.append("fotogramas", fotograma);
      });

      const respuesta = await apiFetch(ENDPOINT, {
        method: "POST",
        body: formulario,
      });
      const datos = await respuesta.json().catch(() => ({}));
      if (!montadoRef.current) {
        return;
      }
      if (!respuesta.ok) {
        throw new Error(
          datos.error ||
            datos.detail ||
            "Django no pudo validar el enrolamiento facial.",
        );
      }
      if (
        respuesta.status !== 201 ||
        datos.activo !== true ||
        datos.reconocimiento_facial_habilitado !== true
      ) {
        throw new Error(
          "No se pudo confirmar la activación del registro facial.",
        );
      }

      limpiarPrueba();
      detenerCamara();
      liberarDetector();
      setGuardado(true);
    } catch (err) {
      if (!montadoRef.current) {
        return;
      }
      const mensaje =
        err.message || "Ocurrió un error durante el enrolamiento.";
      limpiarPrueba();
      detenerCamara();
      liberarDetector();
      setError(mensaje);
    } finally {
      if (montadoRef.current) {
        setGuardando(false);
      }
    }
  };

  useEffect(() => {
    montadoRef.current = true;
    return () => {
      montadoRef.current = false;
      ejecucionRef.current += 1;
      detenerBucle();
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
      }
      liberarDetector();
      fotogramasRef.current = [];
      desafioRef.current = null;
    };
  }, []);

  const nombreCompleto =
    `${socio.first_name} ${socio.last_name}`.trim() ||
    socio.username;
  if (guardado) {
    return (
      <div className="registro-facial-contenedor">
        <div className="registro-facial-tarjeta">
          <div className="registro-facial-encabezado">
            <div className="registro-facial-icono">✓</div>
            <h2>Registro facial exitoso</h2>
            <p>
              Socio: <strong>{nombreCompleto}</strong>
            </p>
          </div>
          <div className="camara-instrucciones">
            <h3>Reconocimiento facial activo</h3>
            <p>La prueba de vida fue validada correctamente por Django.</p>
            <p>Los datos biométricos se almacenan de forma cifrada.</p>
          </div>
          <div className="camara-acciones">
            <button className="opcion-boton" onClick={alGuardar}>
              Finalizar enrolamiento
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="registro-facial-contenedor">
      <button
        className="panel-salir"
        disabled={guardando}
        onClick={() => {
          cancelarPrueba();
          volver();
        }}
      >
        Volver
      </button>

      <div className="registro-facial-tarjeta">
        <div className="registro-facial-encabezado">
          <div className="registro-facial-icono">📷</div>
          <h2>Cámara de enrolamiento facial</h2>
          <p>
            Socio: <strong>{nombreCompleto}</strong>
          </p>
        </div>

        <div className="camara-contenedor">
          {fotografia ? (
            <img
              src={fotografia}
              alt="Fotografía capturada del socio"
              className="camara-video"
            />
          ) : (
            <>
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="camara-video"
              />
              {!camaraActiva && (
                <div className="camara-mensaje">
                  <span>📷</span>
                  <p>La cámara está desactivada</p>
                </div>
              )}
            </>
          )}
        </div>

        <canvas ref={canvasRef} style={{ display: "none" }} />

        {error && (
          <p className="camara-error" role="alert">
            {error}
          </p>
        )}

        {pruebaActiva && desafio && !fotografia && (
          <div className="prueba-vida-panel" aria-live="polite">
            <div className="prueba-vida-estado">
              Prueba de vida · Paso {pasoActual + 1} de{" "}
              {desafio.secuencia.length}
            </div>
            <div className="prueba-vida-progreso">
              {desafio.secuencia.map((_, indice) => (
                <div
                  key={indice}
                  className={
                    "prueba-vida-paso " +
                    (indice < pasoActual
                      ? "completado"
                      : indice === pasoActual
                        ? "actual"
                        : "")
                  }
                >
                  {indice < pasoActual ? "✓" : indice + 1}
                </div>
              ))}
            </div>
            <h3>{desafio.instrucciones[pasoActual]}</h3>
            <p>{estadoAccion}</p>
            <p>
              Fotogramas capturados: {cantidadFotogramas} de{" "}
              {desafio.secuencia.length}
            </p>
            <p>
              Detección ejecutada localmente en este navegador. Las imágenes
              solo se envían a Django para su validación definitiva.
            </p>
          </div>
        )}

        {pruebaCapturada && (
          <div className="prueba-vida-panel" aria-live="polite">
            <div className="prueba-vida-estado">
              Captura de movimientos completada
            </div>
            <h3>{estadoAccion}</h3>
            <p>
              Django validará los fotogramas, el desafío y la fotografía final
              antes de activar el registro.
            </p>
          </div>
        )}

        <div className="camara-instrucciones">
          <h3>
            {fotografia
              ? "Confirmar fotografía final"
              : "Indicaciones para el socio"}
          </h3>
          {fotografia ? (
            <>
              <p>
                Comprueba que el rostro sea visible antes de confirmar y
                guardar el registro facial.
              </p>
              <p>
                La imagen se capturó automáticamente al completar el retorno
                frontal. La vista previa y la captura mantienen la orientación
                real de la cámara, sin efecto espejo.
              </p>
            </>
          ) : (
            <>
              <p>
                Colócate frente a la cámara, mantén el rostro completamente
                visible y procura tener buena iluminación.
              </p>
              <p>
                Retira temporalmente los accesorios que puedan ocultar tu
                rostro o generar sombras, como gorros, jockeys, lentes de sol o
                mascarillas, siempre que sea posible hacerlo de forma segura.
              </p>
              <p>
                Si utilizas lentes ópticos, evita los reflejos o retíralos
                temporalmente si dificultan la detección de tus ojos.
              </p>
              <p>
                Mantén el cabello apartado del rostro si cubre tus ojos o
                dificulta el reconocimiento facial.
              </p>
              <p>
                Sigue las instrucciones reales del desafío. La captura de cada
                acción y de la fotografía final es automática; no se usan
                temporizadores para simular movimientos.
              </p>
              <p>
                El video de la cámara se procesa localmente; no se envía a
                servicios externos.
              </p>
            </>
          )}
        </div>

        <div className="camara-acciones">
          {!camaraActiva && !fotografia && (
            <button
              className="opcion-boton"
              onClick={iniciarCamara}
              disabled={cargando || guardando}
            >
              {cargando ? "Iniciando cámara..." : "Activar cámara"}
            </button>
          )}

          {camaraActiva && !pruebaActiva && !pruebaCapturada && (
            <button
              className="opcion-boton"
              onClick={iniciarPruebaVida}
              disabled={
                cargando ||
                guardando ||
                !consentimientoVerificado
              }
            >
              {cargando
                ? "Preparando prueba de vida..."
                : "Solicitar desafío e iniciar"}
            </button>
          )}

          {camaraActiva && (
            <button
              className="panel-salir"
              onClick={cancelarPrueba}
              disabled={guardando || cargando}
            >
              Cancelar y descartar capturas
            </button>
          )}

          {fotografia && (
            <>
              <button
                className="panel-salir"
                onClick={iniciarCamara}
                disabled={guardando}
              >
                Repetir enrolamiento
              </button>
              <button
                className="opcion-boton"
                onClick={confirmarFotografia}
                disabled={
                  guardando ||
                  !archivoFotografia ||
                  !desafio
                }
              >
                {guardando
                  ? "Validando prueba de vida..."
                  : "Confirmar y guardar"}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default CamaraFacial;
