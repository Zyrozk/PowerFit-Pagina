import { useState } from "react";
import API_URL from "../services/api";

function RecuperarContrasena({ volver }) {
  const [correo, setCorreo] = useState("");
  const [cargando, setCargando] = useState(false);
  const [enviado, setEnviado] = useState(false);
  const [error, setError] = useState("");

  const solicitarRecuperacion = async (e) => {
    e.preventDefault();

    if (cargando || enviado) return;

    const correoLimpio = correo.trim();

    setError("");

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correoLimpio)) {
      setError("Ingresa un correo electrónico válido.");
      return;
    }

    setCargando(true);

    try {
      const respuesta = await fetch(
        `${API_URL}/usuarios/solicitar-recuperacion/`,
        {
          method: "POST",
          credentials: "omit",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            email: correoLimpio,
          }),
        }
      );

      if (respuesta.status === 429) {
        setError(
          "Has realizado demasiadas solicitudes. Inténtalo más tarde."
        );
        return;
      }

      if (respuesta.status === 400) {
        setError("Comprueba el correo electrónico ingresado.");
        return;
      }

      if (!respuesta.ok) {
        setError(
          "No se pudo procesar la solicitud. Inténtalo nuevamente."
        );
        return;
      }

      setEnviado(true);
    } catch {
      setError(
        "No se pudo conectar con el servidor. Comprueba tu conexión a Internet."
      );
    } finally {
      setCargando(false);
    }
  };

  return (
    <div className="contenedor">
      <div className="login-tarjeta">
        <div className="login-encabezado">
          <div className="login-icono">P</div>

          <h1>PowerFit Copiapó</h1>

          <p>
            {enviado
              ? "Solicitud recibida"
              : "Recuperar contraseña"}
          </p>
        </div>

        <p className="recuperacion-descripcion">
          {enviado
            ? "Si el correo está registrado, recibirás un enlace para restablecer tu contraseña. Revisa también tu carpeta de spam."
            : "Ingresa el correo electrónico asociado a tu cuenta y te enviaremos un enlace para restablecer tu contraseña."}
        </p>

        <form
          className="login-formulario"
          onSubmit={solicitarRecuperacion}
        >
          {!enviado && (
            <>
              <div className="campo">
                <label htmlFor="correo-recuperacion">
                  Correo electrónico
                </label>

                <input
                  id="correo-recuperacion"
                  type="email"
                  placeholder="tucorreo@mail.com"
                  value={correo}
                  onChange={(e) => {
                    setCorreo(e.target.value);
                    setError("");
                  }}
                  autoComplete="email"
                  disabled={cargando}
                  required
                />
              </div>

              {error && (
                <p
                  className="recuperacion-error"
                  role="alert"
                >
                  {error}
                </p>
              )}

              <button
                type="submit"
                className="boton-ingresar"
                disabled={cargando || !correo.trim()}
              >
                {cargando
                  ? "Enviando enlace..."
                  : "Enviar enlace"}
              </button>
            </>
          )}

          <button
            type="button"
            className="boton-ingresar"
            onClick={volver}
            disabled={cargando}
          >
            Volver a iniciar sesión
          </button>
        </form>

        <p className="login-pie">
          Acceso exclusivo para la administración
        </p>
      </div>
    </div>
  );
}

export default RecuperarContrasena;
