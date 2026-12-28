import { useEffect, useRef, useState } from "react";
import API_URL, {
  configurarSesion,
  limpiarSesion,
  recuperarSesion,
  apiFetch,
} from "./services/api";
import PanelDuena from "./components/PanelDuena";
import HistorialPagos from "./components/HistorialPagos";
import EnrolamientoFacial from "./components/EnrolamientoFacial";
import "./App.css";
import RecuperarContrasena from "./components/RecuperarContrasena";

function App() {
  const [usuario, setUsuario] = useState("");
  const [contrasena, setContrasena] = useState("");
  const [recordar, setRecordar] = useState(false);
  const [error, setError] = useState("");
  const [cargando, setCargando] = useState(false);
  const [sesion, setSesion] = useState(null);
  const [recuperandoContrasena, setRecuperandoContrasena] = useState(false);

  const [pantalla, setPantalla] = useState(() => {
    const guardada = sessionStorage.getItem("powerfit_pantalla");

    return ["panel", "historial", "enrolamiento"].includes(guardada)
      ? guardada
      : "panel";
  });

  const [restaurando, setRestaurando] = useState(true);

  const restauracionIniciada = useRef(false);

  useEffect(() => {
    sessionStorage.setItem("powerfit_pantalla", pantalla);
  }, [pantalla]);

  const sesionExpirada = () => {
    limpiarSesion();
    setSesion(null);
    setContrasena("");
    setPantalla("panel");
    setError(
      "Tu sesión ha expirado. Inicia sesión nuevamente."
    );
  };

  useEffect(() => {
    if (restauracionIniciada.current) {
      return;
    }

    restauracionIniciada.current = true;

    const restaurarSesion = async () => {
      try {
        const tokens = recuperarSesion();

        if (!tokens) {
          setPantalla("panel");
          return;
        }

        configurarSesion(tokens, sesionExpirada);

        const respuestaPerfil = await apiFetch(
          `${API_URL}/usuarios/mi-perfil/`
        );

        if (!respuestaPerfil.ok) {
          throw new Error(
            "No se pudo verificar la sesión."
          );
        }

        const perfil = await respuestaPerfil.json();

        if (perfil.rol !== "DUENA") {
          throw new Error(
            "No tienes permisos para acceder al panel de administración."
          );
        }

        const tokensActualizados = recuperarSesion();

        if (!tokensActualizados) {
          throw new Error(
            "La sesión ya no está disponible."
          );
        }

        setSesion({
          usuario: perfil,
          accessToken: tokensActualizados.access,
        });
      } catch (err) {
        limpiarSesion();
        setSesion(null);
        setPantalla("panel");
        setError(
          err.message ||
          "Debes iniciar sesión nuevamente."
        );
      } finally {
        setRestaurando(false);
      }
    };

    restaurarSesion();
  }, []);

  const iniciarSesion = async (e) => {
    e.preventDefault();
    setError("");
    setCargando(true);

    try {
      const respuesta = await fetch(
        `${API_URL}/token/`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            email: usuario,
            password: contrasena,
          }),
        }
      );

      if (!respuesta.ok) {
        const datosError = await respuesta
          .json()
          .catch(() => ({}));

        throw new Error(
          datosError.detail ||
          datosError.username?.[0] ||
          datosError.password?.[0] ||
          "No se pudo iniciar sesión."
        );
      }

      const tokens = await respuesta.json();

      if (!tokens.access || !tokens.refresh) {
        throw new Error(
          "El servidor no entregó los tokens de sesión."
        );
      }

      const respuestaPerfil = await fetch(
        `${API_URL}/usuarios/mi-perfil/`,
        {
          headers: {
            Authorization: `Bearer ${tokens.access}`,
          },
        }
      );

      if (!respuestaPerfil.ok) {
        throw new Error(
          "No se pudo verificar la cuenta."
        );
      }

      const perfil = await respuestaPerfil.json();

      if (perfil.rol !== "DUENA") {
        throw new Error(
          "No tienes permisos para acceder al panel de administración."
        );
      }

      configurarSesion(tokens, sesionExpirada, recordar);

      setSesion({
        usuario: perfil,
        accessToken: tokens.access,
      });

      setPantalla("panel");
      setContrasena("");
    } catch (err) {
      limpiarSesion();
      setError(err.message);
    } finally {
      setCargando(false);
    }
  };

  const cerrarSesion = () => {
    if (!window.confirm("¿Estás segura de que deseas cerrar sesión?")) return;
    limpiarSesion();
    setRecordar(false);
    setSesion(null);
    setUsuario("");
    setContrasena("");
    setError("");
    setPantalla("panel");
  };

  if (restaurando) {
    return (
      <div className="contenedor">
        <div className="login-tarjeta">
          <div className="login-encabezado">
            <div className="login-icono">P</div>
            <h1>PowerFit Copiapó</h1>
            <p>Verificando sesión...</p>
          </div>
        </div>
      </div>
    );
  }
  if (!sesion && recuperandoContrasena) {
  return (
    <RecuperarContrasena
      volver={() => {
        setRecuperandoContrasena(false);
        setError("");
      }}
    />
  );
}

  if (sesion) {
    if (pantalla === "historial") {
      return (
        <HistorialPagos
          accessToken={sesion.accessToken}
          volver={() => setPantalla("panel")}
        />
      );
    }

    if (pantalla === "enrolamiento") {
      return (
        <EnrolamientoFacial
          accessToken={sesion.accessToken}
          volver={() => setPantalla("panel")}
        />
      );
    }

    return (
      <PanelDuena
        usuario={sesion.usuario}
        cerrarSesion={cerrarSesion}
        verHistorial={() => setPantalla("historial")}
        verEnrolamiento={() =>
          setPantalla("enrolamiento")
        }
      />
    );
  }

  return (
    <div className="contenedor">
      <div className="login-tarjeta">
        <div className="login-encabezado">
          <div className="login-icono">P</div>
          <h1>PowerFit Copiapó</h1>
          <p>Panel de Administración</p>
        </div>

        <form
          onSubmit={iniciarSesion}
          className="login-formulario"
        >
          <div className="campo">
            <label htmlFor="usuario">Usuario</label>

            <input
              id="usuario"
              type="text"
              placeholder="Ingresa tu usuario"
              value={usuario}
              onChange={(e) =>
                setUsuario(e.target.value)
              }
              autoComplete="username"
              required
            />
          </div>

          <div className="campo">
            <label htmlFor="contrasena">
              Contraseña
            </label>

            <input
              id="contrasena"
              type="password"
              placeholder="Ingresa tu contraseña"
              value={contrasena}
              onChange={(e) =>
                setContrasena(e.target.value)
              }
              autoComplete="current-password"
              required
            />
          </div>
          <label className="recordar-sesion">
            <input
              type="checkbox"
              checked={recordar}
              onChange={(e) => setRecordar(e.target.checked)}
              disabled={cargando}
            />
            <span>Recordar sesión en este dispositivo</span>
          </label>
          <p className="recordar-aviso">Usa esta opción solo en un equipo de confianza.</p>
          <button
            type="button"
            className="boton-olvidar-contrasena"
            disabled={cargando}
            onClick={() => {
              setError("");
              setContrasena("");
              setRecuperandoContrasena(true);
            }}
          >
            ¿Has olvidado tu contraseña?
          </button>

          {error && (
            <p
              style={{
                color: "#dc3545",
                fontSize: "14px",
              }}
            >
              {error}
            </p>
          )}

          <button
            type="submit"
            className="boton-ingresar"
            disabled={cargando}
          >
            {cargando
              ? "Ingresando..."
              : "Iniciar sesión"}
          </button>
        </form>

        <p className="login-pie">
          Acceso exclusivo para la administración
        </p>
      </div>
    </div>
  );
}

export default App;
