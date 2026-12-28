export const API_URL = import.meta.env.VITE_API_URL;

const CLAVE_SESION = "powerfit_sesion";
const CLAVE_RECORDAR = "powerfit_refresh_recordado";

let sesionActual = null;

function guardarSesion(sesion) {
  if (sesion.recordar) {
    localStorage.setItem(CLAVE_RECORDAR, sesion.refreshToken);
  } else {
    localStorage.removeItem(CLAVE_RECORDAR);
  }
  sessionStorage.setItem(
    CLAVE_SESION,
    JSON.stringify({
      access: sesion.accessToken,
      refresh: sesion.recordar ? undefined : sesion.refreshToken,
      recordar: sesion.recordar,
    })
  );
}

export function recuperarSesion() {
  try {
    const datos = JSON.parse(sessionStorage.getItem(CLAVE_SESION));
    const recordado = localStorage.getItem(CLAVE_RECORDAR);
    if (datos?.recordar) {
      if (recordado) {
        return { access: datos.access || "", refresh: recordado, recordar: true };
      }
      sessionStorage.removeItem(CLAVE_SESION);
      return null;
    }
    if (typeof datos?.access === "string" && typeof datos?.refresh === "string" &&
        datos.access && datos.refresh) {
      return { access: datos.access, refresh: datos.refresh, recordar: false };
    }
    if (recordado) {
      return { access: "", refresh: recordado, recordar: true };
    }
    sessionStorage.removeItem(CLAVE_SESION);
    return null;
  } catch {
    sessionStorage.removeItem(CLAVE_SESION);
    localStorage.removeItem(CLAVE_RECORDAR);
    return null;
  }
}

export function configurarSesion(tokens, alExpirar, recordar = tokens.recordar === true) {
  sesionActual = {
    accessToken: tokens.access || "",
    refreshToken: tokens.refresh,
    recordar,
    renovacion: null,
    alExpirar,
  };
  guardarSesion(sesionActual);
}

export function limpiarSesion() {
  sesionActual = null;
  sessionStorage.removeItem(CLAVE_SESION);
  localStorage.removeItem(CLAVE_RECORDAR);
}

window.addEventListener("storage", (evento) => {
  if ((evento.key === CLAVE_RECORDAR || evento.key === null) &&
      !localStorage.getItem(CLAVE_RECORDAR) && sesionActual?.recordar) {
    const sesion = sesionActual;
    expirarSesion(sesion);
  }
});

function expirarSesion(sesion) {
  if (sesionActual !== sesion) {
    return;
  }

  limpiarSesion();
  sesion.alExpirar?.();
}

async function renovarToken(sesion) {
  if (sesionActual !== sesion) {
    throw new Error("La sesión ya no está disponible.");
  }

  if (!sesion.refreshToken) {
    expirarSesion(sesion);
    throw new Error("Debes iniciar sesión nuevamente.");
  }

  if (sesion.renovacion) {
    return sesion.renovacion;
  }

  sesion.renovacion = (async () => {
    if (sesion.recordar) {
      const actual = localStorage.getItem(CLAVE_RECORDAR);
      if (!actual) {
        expirarSesion(sesion);
        throw new Error("Debes iniciar sesión nuevamente.");
      }
      sesion.refreshToken = actual;
    }
    const respuesta = await fetch(
      `${API_URL}/token/refresh/`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          refresh: sesion.refreshToken,
        }),
      }
    );

    if (!respuesta.ok) {
      if ([400, 401, 403].includes(respuesta.status)) {
        expirarSesion(sesion);

        throw new Error(
          "Tu sesión ha expirado. Inicia sesión nuevamente."
        );
      }

      throw new Error(
        "No se pudo renovar la sesión. Inténtalo nuevamente."
      );
    }

    const datos = await respuesta.json();

    if (sesionActual !== sesion ||
        (sesion.recordar && !localStorage.getItem(CLAVE_RECORDAR))) {
      throw new Error("La sesión ya no está disponible.");
    }

    if (!datos.access) {
      expirarSesion(sesion);
      throw new Error("No se recibió un token válido.");
    }

    sesion.accessToken = datos.access;

    if (datos.refresh) {
      sesion.refreshToken = datos.refresh;
    }

    guardarSesion(sesion);

    return sesion.accessToken;
  })();

  try {
    return await sesion.renovacion;
  } finally {
    sesion.renovacion = null;
  }
}

export async function apiFetch(url, opciones = {}) {
  const sesion = sesionActual;

  if (!sesion) {
    throw new Error("Debes iniciar sesión nuevamente.");
  }

  const ejecutarSolicitud = (token) => {
    const headers = new Headers(opciones.headers || {});

    headers.set(
      "Authorization",
      `Bearer ${token}`
    );

    return fetch(url, {
      ...opciones,
      headers,
    });
  };

  const tokenUtilizado = sesion.accessToken || await renovarToken(sesion);

  let respuesta = await ejecutarSolicitud(
    tokenUtilizado
  );

  if (respuesta.status !== 401) {
    return respuesta;
  }

  if (sesionActual !== sesion) {
    throw new Error("La sesión ya no está disponible.");
  }

  const nuevoToken =
    sesion.accessToken !== tokenUtilizado
      ? sesion.accessToken
      : await renovarToken(sesion);

  if (sesionActual !== sesion) {
    throw new Error("La sesión ya no está disponible.");
  }

  respuesta = await ejecutarSolicitud(nuevoToken);

  if (respuesta.status === 401) {
    expirarSesion(sesion);

    throw new Error(
      "Tu sesión ha expirado. Inicia sesión nuevamente."
    );
  }

  return respuesta;
}

export default API_URL;