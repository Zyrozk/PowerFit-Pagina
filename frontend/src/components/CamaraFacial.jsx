import { useEffect, useRef, useState } from "react";
import API_URL, { apiFetch } from "../services/api";

const ENDPOINT = `${API_URL}/usuarios/enrolamiento-facial/`;

const PRUEBA_VIDA_HABILITADA = false;

const esperar = (ms) =>
  new Promise((resolve) => setTimeout(resolve, ms));

function CamaraFacial({
  socio,
  accessToken,
  volver,
  alGuardar,
}) {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const montadoRef = useRef(false);
  const ejecucionRef = useRef(0);

  const [camaraActiva, setCamaraActiva] = useState(false);
  const [cargando, setCargando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");
  const [fotografia, setFotografia] = useState(null);
  const [archivoFotografia, setArchivoFotografia] = useState(null);
  const [guardado, setGuardado] = useState(false);

  const [desafio, setDesafio] = useState(null);
  const [fotogramas, setFotogramas] = useState([]);
  const [pruebaActiva, setPruebaActiva] = useState(false);
  const [pruebaCapturada, setPruebaCapturada] = useState(false);
  const [pasoActual, setPasoActual] = useState(0);
  const [cuentaRegresiva, setCuentaRegresiva] = useState(0);
  const [instruccion, setInstruccion] = useState("");

  const detenerCamara = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        track.stop();
      });

      streamRef.current = null;
    }

    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }

    setCamaraActiva(false);
  };

  const limpiarPrueba = () => {
    ejecucionRef.current += 1;

    setDesafio(null);
    setFotogramas([]);
    setPruebaActiva(false);
    setPruebaCapturada(false);
    setPasoActual(0);
    setCuentaRegresiva(0);
    setInstruccion("");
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
    setError("");
  };

  const iniciarCamara = async () => {
    limpiarPrueba();
    detenerCamara();

    const ejecucion = ejecucionRef.current;

    setError("");
    setCargando(true);

    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error(
          "Este navegador no permite acceder a la cámara."
        );
      }

      const stream =
        await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: "user",
            width: { ideal: 1280 },
            height: { ideal: 720 },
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

      detenerCamara();

      if (err.name === "NotAllowedError") {
        setError(
          "No se otorgó permiso para utilizar la cámara."
        );
      } else if (err.name === "NotFoundError") {
        setError(
          "No se encontró una cámara conectada al computador."
        );
      } else {
        setError(
          err.message || "No se pudo iniciar la cámara."
        );
      }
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
    if (
      camaraActiva &&
      videoRef.current &&
      streamRef.current
    ) {
      const video = videoRef.current;

      video.srcObject = streamRef.current;

      video.play().catch(() => {
        setError("No se pudo reproducir la cámara.");
      });
    }
  }, [camaraActiva]);

  const comprobarEjecucion = (ejecucion) => {
    if (
      !montadoRef.current ||
      ejecucion !== ejecucionRef.current
    ) {
      throw new Error("PRUEBA_CANCELADA");
    }
  };

  const capturarImagen = async (
    nombre,
    anchoMaximo = 640,
    calidad = 0.85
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
      throw new Error(
        "La cámara todavía no está lista."
      );
    }

    const escala = Math.min(
      1,
      anchoMaximo / video.videoWidth
    );

    canvas.width = Math.round(
      video.videoWidth * escala
    );

    canvas.height = Math.round(
      video.videoHeight * escala
    );

    const contexto = canvas.getContext("2d");

    if (!contexto) {
      throw new Error(
        "No se pudo capturar la imagen."
      );
    }

    contexto.drawImage(
      video,
      0,
      0,
      canvas.width,
      canvas.height
    );

    const blob = await new Promise((resolve) => {
      canvas.toBlob(
        resolve,
        "image/jpeg",
        calidad
      );
    });

    if (!blob) {
      throw new Error(
        "No se pudo generar la imagen."
      );
    }

    if (blob.size > 5 * 1024 * 1024) {
      throw new Error(
        "La imagen supera el máximo de 5 MB."
      );
    }

    return new File(
      [blob],
      nombre,
      { type: "image/jpeg" }
    );
  };

  const iniciarPruebaVida = async () => {
    if (
      !PRUEBA_VIDA_HABILITADA ||
      pruebaActiva ||
      guardando ||
      !camaraActiva
    ) {
      return;
    }

    const ejecucion = ++ejecucionRef.current;

    setError("");
    setPruebaActiva(true);
    setPruebaCapturada(false);
    setDesafio(null);
    setFotogramas([]);
    setPasoActual(0);
    setInstruccion("Generando prueba de vida...");

    try {
      const formulario = new FormData();

      formulario.append(
        "accion",
        "generar_desafio"
      );

      formulario.append(
        "socio_id",
        String(socio.id)
      );

      const respuesta = await apiFetch(
        ENDPOINT,
        {
          method: "POST",
          body: formulario,
        }
      );

      const datos = await respuesta
        .json()
        .catch(() => ({}));

      comprobarEjecucion(ejecucion);

      if (!respuesta.ok) {
        const motivos = Array.isArray(datos.motivos)
          ? datos.motivos.join(" ")
          : "";

        throw new Error(
          [
            datos.error ||
              datos.detail ||
              "No se pudo generar la prueba de vida.",
            motivos,
          ].filter(Boolean).join(" ")
        );
      }

      if (
        !datos.token_desafio ||
        !Array.isArray(datos.instrucciones) ||
        datos.instrucciones.length !== 5
      ) {
        throw new Error(
          "El servidor no entregó un desafío válido."
        );
      }

      setDesafio(datos);

      const capturas = [];

      for (
        let paso = 0;
        paso < datos.instrucciones.length;
        paso++
      ) {
        comprobarEjecucion(ejecucion);

        setPasoActual(paso + 1);
        setInstruccion(
          datos.instrucciones[paso]
        );

        for (
          let segundos = 3;
          segundos > 0;
          segundos--
        ) {
          comprobarEjecucion(ejecucion);

          setCuentaRegresiva(segundos);

          await esperar(1000);
        }

        comprobarEjecucion(ejecucion);

        setCuentaRegresiva(0);

        for (
          let captura = 0;
          captura < 3;
          captura++
        ) {
          comprobarEjecucion(ejecucion);

          const archivo = await capturarImagen(
            `fotograma_${paso + 1}_${captura + 1}.jpeg`
          );

          comprobarEjecucion(ejecucion);

          capturas.push(archivo);

          await esperar(700);
        }
      }

      comprobarEjecucion(ejecucion);

      setFotogramas(capturas);
      setPruebaCapturada(true);
      setInstruccion(
        "Movimientos capturados. Mira de frente para tomar la fotografía final."
      );
    } catch (err) {
      if (
        !montadoRef.current ||
        ejecucion !== ejecucionRef.current ||
        err.message === "PRUEBA_CANCELADA"
      ) {
        return;
      }

      setDesafio(null);
      setFotogramas([]);
      setPruebaCapturada(false);
      setPasoActual(0);
      setInstruccion("");

      setError(
        err.message ||
          "No se pudo completar la captura de movimientos."
      );
    } finally {
      if (
        montadoRef.current &&
        ejecucion === ejecucionRef.current
      ) {
        setPruebaActiva(false);
        setCuentaRegresiva(0);
      }
    }
  };

  const capturarRostro = async () => {
    if (
      cargando ||
      guardando ||
      !camaraActiva ||
      pruebaActiva
    ) {
      return;
    }

    if (
      PRUEBA_VIDA_HABILITADA &&
      (
        !pruebaCapturada ||
        !desafio ||
        fotogramas.length < 5
      )
    ) {
      setError(
        "Primero debes completar los movimientos de la prueba de vida."
      );
      return;
    }

    const ejecucion = ejecucionRef.current;

    setError("");
    setCargando(true);

    try {
      const archivo = await capturarImagen(
        "rostro.jpeg",
        1280,
        0.9
      );

      comprobarEjecucion(ejecucion);

      setArchivoFotografia(archivo);

      setFotografia(
        canvasRef.current.toDataURL(
          "image/jpeg",
          0.9
        )
      );

      detenerCamara();
    } catch (err) {
      if (
        montadoRef.current &&
        ejecucion === ejecucionRef.current
      ) {
        setError(
          err.message ||
            "No se pudo capturar la fotografía."
        );
      }
    } finally {
      if (
        montadoRef.current &&
        ejecucion === ejecucionRef.current
      ) {
        setCargando(false);
      }
    }
  };

  const repetirFotografia = () => {
    iniciarCamara();
  };

  const confirmarFotografia = async () => {
    if (guardando || guardado) {
      return;
    }

    if (!archivoFotografia) {
      setError(
        "Debes capturar la fotografía del rostro."
      );
      return;
    }

    if (
      PRUEBA_VIDA_HABILITADA &&
      (
        !desafio?.token_desafio ||
        !pruebaCapturada ||
        fotogramas.length < 5
      )
    ) {
      setError(
        "Debes completar la prueba de vida y capturar la fotografía."
      );
      return;
    }

    setGuardando(true);
    setError("");

    try {
      const formulario = new FormData();

      formulario.append(
        "socio_id",
        String(socio.id)
      );

      formulario.append(
        "imagen",
        archivoFotografia
      );

      if (PRUEBA_VIDA_HABILITADA) {
        formulario.append(
          "token_desafio",
          desafio.token_desafio
        );

        fotogramas.forEach((fotograma) => {
          formulario.append(
            "fotogramas",
            fotograma
          );
        });
      }

      const respuesta = await apiFetch(
        ENDPOINT,
        {
          method: "POST",
          body: formulario,
        }
      );

      const datos = await respuesta
        .json()
        .catch(() => ({}));

      if (!montadoRef.current) {
        return;
      }

      if (!respuesta.ok) {
        const motivos = Array.isArray(datos.motivos)
          ? datos.motivos.join(" ")
          : "";

        throw new Error(
          [
            datos.error ||
              datos.detail ||
              (PRUEBA_VIDA_HABILITADA
                ? "No se pudo validar la prueba de vida."
                : "No se pudo validar el rostro capturado."),
            motivos,
          ].filter(Boolean).join(" ")
        );
      }

      if (
        respuesta.status !== 201 ||
        datos.activo !== true ||
        datos.reconocimiento_facial_habilitado !== true
      ) {
        throw new Error(
          "No se pudo confirmar la activación del registro facial."
        );
      }

      limpiarPrueba();
      detenerCamara();
      setGuardado(true);
    } catch (err) {
      if (!montadoRef.current) {
        return;
      }

      limpiarPrueba();
      detenerCamara();

      setError(
        err.message ||
          "Ocurrió un error durante el enrolamiento."
      );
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

      if (streamRef.current) {
        streamRef.current
          .getTracks()
          .forEach((track) => track.stop());

        streamRef.current = null;
      }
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
            <div className="registro-facial-icono">
              ✓
            </div>

            <h2>Registro facial exitoso</h2>

            <p>
              Socio: <strong>{nombreCompleto}</strong>
            </p>
          </div>

          <div className="camara-instrucciones">
            <h3>Reconocimiento facial activo</h3>

            <p>
              {PRUEBA_VIDA_HABILITADA
                ? "La prueba de vida fue validada correctamente."
                : "El rostro del socio fue procesado correctamente."}
            </p>

            <p>
              El registro facial del socio se ha
              guardado correctamente.
            </p>

            <p>
              Los datos biométricos se encuentran
              almacenados de forma cifrada.
            </p>
          </div>

          <div className="camara-acciones">
            <button
              className="opcion-boton"
              onClick={alGuardar}
            >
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
          <div className="registro-facial-icono">
            📷
          </div>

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

        <canvas
          ref={canvasRef}
          style={{ display: "none" }}
        />

        {error && (
          <p
            className="camara-error"
            role="alert"
          >
            {error}
          </p>
        )}

        {PRUEBA_VIDA_HABILITADA &&
          (pruebaActiva || pruebaCapturada) &&
          !fotografia && (
            <div
              className="prueba-vida-panel"
              aria-live="polite"
            >
              <div className="prueba-vida-estado">
                {pruebaCapturada
                  ? "Captura de movimientos completada"
                  : `Prueba de vida · Paso ${pasoActual} de 5`}
              </div>

              <div className="prueba-vida-progreso">
                {Array.from(
                  { length: 5 },
                  (_, indice) => (
                    <div
                      key={indice}
                      className={
                        "prueba-vida-paso " +
                        (
                          pruebaCapturada ||
                          indice + 1 < pasoActual
                            ? "completado"
                            : indice + 1 === pasoActual
                              ? "actual"
                              : ""
                        )
                      }
                    >
                      {pruebaCapturada ||
                      indice + 1 < pasoActual
                        ? "✓"
                        : indice + 1}
                    </div>
                  )
                )}
              </div>

              <h3>{instruccion}</h3>

              {pruebaActiva &&
                pasoActual > 0 && (
                  <div className="prueba-vida-contador">
                    {cuentaRegresiva > 0
                      ? cuentaRegresiva
                      : "Mantén la posición"}
                  </div>
                )}

              {pruebaCapturada && (
                <p>
                  Los movimientos serán validados por el
                  servidor al confirmar el enrolamiento.
                </p>
              )}
            </div>
          )}

        <div className="camara-instrucciones">
          <h3>
            {fotografia
              ? "Confirmar fotografía"
              : "Indicaciones para el socio"}
          </h3>

          {fotografia ? (
            <>
              <p>
                Comprueba que el rostro sea visible antes
                de confirmar y guardar el registro facial.
              </p>

              <p>
                {PRUEBA_VIDA_HABILITADA
                  ? "El servidor verificará los movimientos realizados y su coincidencia con la fotografía final."
                  : "Verifica presencialmente la identidad del socio antes de confirmar el registro facial."}
              </p>
            </>
          ) : (
            <>
              <p>
                Colócate frente a la cámara, mantén el
                rostro completamente visible y procura
                tener buena iluminación.
              </p>

              <p>
                Retira temporalmente los accesorios que
                puedan ocultar tu rostro o generar sombras,
                como gorros, jockeys, lentes de sol o
                mascarillas, siempre que sea posible
                hacerlo de forma segura.
              </p>

              <p>
                Si utilizas lentes ópticos, evita los
                reflejos o retíralos temporalmente si
                dificultan la detección de tus ojos.
              </p>

              <p>
                Mantén el cabello apartado del rostro
                si cubre tus ojos o dificulta el
                reconocimiento facial.
              </p>

              <p>
                {PRUEBA_VIDA_HABILITADA
                  ? "Sigue cada instrucción y mantén la posición hasta que aparezca el siguiente movimiento."
                  : "Mira directamente a la cámara, mantén ambos ojos abiertos y permanece inmóvil durante la captura."}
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
              {cargando
                ? "Iniciando cámara..."
                : "Activar cámara"}
            </button>
          )}

          {PRUEBA_VIDA_HABILITADA &&
            camaraActiva &&
            !pruebaActiva &&
            !pruebaCapturada && (
              <button
                className="opcion-boton"
                onClick={iniciarPruebaVida}
                disabled={cargando || guardando}
              >
                Iniciar prueba de vida
              </button>
            )}

          {camaraActiva &&
            !pruebaActiva &&
            (!PRUEBA_VIDA_HABILITADA || pruebaCapturada) && (
              <button
                className="opcion-boton"
                onClick={capturarRostro}
                disabled={cargando || guardando}
              >
                {cargando
                  ? "Capturando..."
                  : "📸 Capturar rostro"}
              </button>
            )}

          {camaraActiva && (
            <button
              className="panel-salir"
              onClick={cancelarPrueba}
              disabled={guardando || cargando}
            >
              {PRUEBA_VIDA_HABILITADA && pruebaActiva
                ? "Cancelar prueba de vida"
                : "Desactivar cámara"}
            </button>
          )}

          {fotografia && (
            <>
              <button
                className="panel-salir"
                onClick={repetirFotografia}
                disabled={guardando}
              >
                {PRUEBA_VIDA_HABILITADA
                  ? "Repetir proceso"
                  : "Repetir fotografía"}
              </button>

              <button
                className="opcion-boton"
                onClick={confirmarFotografia}
                disabled={
                  guardando ||
                  !archivoFotografia ||
                  (PRUEBA_VIDA_HABILITADA && !pruebaCapturada)
                }
              >
                {guardando
                  ? PRUEBA_VIDA_HABILITADA
                    ? "Validando prueba de vida..."
                    : "Validando rostro..."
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