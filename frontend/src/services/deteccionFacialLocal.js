import {
  FaceLandmarker,
} from "@mediapipe/tasks-vision";
import wasmLoaderPath from "@mediapipe/tasks-vision/wasm/vision_wasm_internal.js?url";
import wasmBinaryPath from "@mediapipe/tasks-vision/wasm/vision_wasm_internal.wasm?url";

const UMBRAL_OJOS_CERRADOS = 0.18;
const UMBRAL_OJOS_ABIERTOS = 0.23;
const UMBRAL_GIRO_CABEZA = 0.12;
const UMBRAL_ROSTRO_FRONTAL = 0.08;

const OJO_IZQUIERDO = [33, 160, 158, 133, 153, 144];
const OJO_DERECHO = [362, 385, 387, 263, 373, 380];

const distancia = (a, b) =>
  Math.hypot(a.x - b.x, a.y - b.y);

function aperturaOjo(landmarks, indices) {
  const [a, b, c, d, e, f] = indices.map(
    (indice) => landmarks[indice],
  );
  const horizontal = distancia(a, d);
  if (!horizontal) {
    return null;
  }

  return (
    (distancia(b, f) + distancia(c, e)) /
    (2 * horizontal)
  );
}

function orientacionCabeza(landmarks) {
  const extremoIzquierdo = landmarks[234];
  const extremoDerecho = landmarks[454];
  const puntaNariz = landmarks[1];
  const ejeX = extremoDerecho.x - extremoIzquierdo.x;
  const ejeY = extremoDerecho.y - extremoIzquierdo.y;
  const anchoRostro = Math.hypot(ejeX, ejeY);

  if (!anchoRostro) {
    return null;
  }

  const centroX = (extremoIzquierdo.x + extremoDerecho.x) / 2;
  const centroY = (extremoIzquierdo.y + extremoDerecho.y) / 2;
  const desplazamiento =
    ((puntaNariz.x - centroX) * ejeX +
      (puntaNariz.y - centroY) * ejeY) /
    anchoRostro;

  return desplazamiento / anchoRostro;
}

export async function crearDetectorFacialLocal() {
  return FaceLandmarker.createFromOptions(
    {
      wasmLoaderPath,
      wasmBinaryPath,
      crossOriginStorage: false,
    },
    {
      baseOptions: {
        modelAssetPath:
          `${import.meta.env.BASE_URL}models/face_landmarker.task`,
        delegate: "CPU",
      },
      runningMode: "VIDEO",
      numFaces: 2,
      minFaceDetectionConfidence: 0.6,
      minFacePresenceConfidence: 0.6,
      minTrackingConfidence: 0.6,
    },
  );
}

export function analizarRostroLocal(landmarks) {
  if (!Array.isArray(landmarks) || landmarks.length !== 1) {
    return {
      cantidadRostros: landmarks?.length ?? 0,
      ojos: "INDETERMINADO",
      cabeza: "INDETERMINADO",
    };
  }

  const rostro = landmarks[0];
  const aperturaIzquierda = aperturaOjo(rostro, OJO_IZQUIERDO);
  const aperturaDerecha = aperturaOjo(rostro, OJO_DERECHO);
  const orientacion = orientacionCabeza(rostro);

  let ojos = "INDETERMINADO";
  if (
    aperturaIzquierda !== null &&
    aperturaDerecha !== null &&
    aperturaIzquierda <= UMBRAL_OJOS_CERRADOS &&
    aperturaDerecha <= UMBRAL_OJOS_CERRADOS
  ) {
    ojos = "CERRADOS";
  } else if (
    aperturaIzquierda !== null &&
    aperturaDerecha !== null &&
    aperturaIzquierda >= UMBRAL_OJOS_ABIERTOS &&
    aperturaDerecha >= UMBRAL_OJOS_ABIERTOS
  ) {
    ojos = "ABIERTOS";
  }

  let cabeza = "INDETERMINADO";
  if (orientacion !== null) {
    if (orientacion <= -UMBRAL_GIRO_CABEZA) {
      cabeza = "IZQUIERDA_IMAGEN";
    } else if (orientacion >= UMBRAL_GIRO_CABEZA) {
      cabeza = "DERECHA_IMAGEN";
    } else if (Math.abs(orientacion) <= UMBRAL_ROSTRO_FRONTAL) {
      cabeza = "FRENTE";
    }
  }

  return {
    cantidadRostros: 1,
    ojos,
    cabeza,
  };
}
