import time
import requests
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from getpass import getpass
from collections import Counter

BASE_URL = "http://127.0.0.1:8000"
NIVELES = [25, 50, 100, 150, 200]
LIMITE = 2

correo = input("Correo del SOCIO: ")
password = getpass("Contraseña: ")

login = requests.post(
    f"{BASE_URL}/api/token/",
    json={"email": correo, "password": password},
    timeout=30
)

if login.status_code != 200:
    print("Error de autenticación")
    raise SystemExit(1)

headers = {
    "Authorization": f"Bearer {login.json()['access']}"
}

endpoints = [
    "/api/clases/",
    "/api/membresias/",
    "/api/membresias/reservas/"
]

print("\n" + "=" * 50)
print("CP27 - PRUEBA DE ESTRES")
print("=" * 50)

for total in NIVELES:
    barrera = Barrier(total)

    def ejecutar(i):
        endpoint = endpoints[i % len(endpoints)]
        barrera.wait()
        inicio = time.perf_counter()

        try:
            respuesta = requests.get(
                BASE_URL + endpoint,
                headers=headers,
                timeout=30
            )

            return (
                respuesta.status_code,
                time.perf_counter() - inicio
            )

        except requests.RequestException:
            return 0, time.perf_counter() - inicio

    print(f"\nEjecutando nivel de {total} solicitudes...")

    with ThreadPoolExecutor(max_workers=total) as executor:
        resultados = list(
            executor.map(ejecutar, range(total))
        )

    exitosas = sum(c == 200 for c, t in resultados)
    fallidas = total - exitosas
    tiempos = [t for c, t in resultados]
    dentro = sum(
        c == 200 and t <= LIMITE
        for c, t in resultados
    )

    errores = Counter(
        c for c, t in resultados if c != 200
    )

    print("=" * 50)
    print(f"Solicitudes totales: {total}")
    print(f"Exitosas: {exitosas}")
    print(f"Fallidas: {fallidas}")
    print(f"Tasa de éxito: {exitosas / total * 100:.2f}%")
    print(f"Tiempo promedio: {sum(tiempos) / total:.3f} s")
    print(f"Tiempo mínimo: {min(tiempos):.3f} s")
    print(f"Tiempo máximo: {max(tiempos):.3f} s")
    print(f"Solicitudes <= 2 s: {dentro}")
    print(f"Cumplimiento: {dentro / total * 100:.2f}%")
    print(f"Errores registrados: {dict(errores)}")
    print("=" * 50)

    if fallidas > 0:
        print("Se detectaron errores bajo carga.")
        print("Se detiene el aumento de solicitudes.")
        break

    time.sleep(5)

print("\nVERIFICACION DE RECUPERACION")

for endpoint in endpoints:
    inicio = time.perf_counter()

    try:
        respuesta = requests.get(
            BASE_URL + endpoint,
            headers=headers,
            timeout=30
        )

        tiempo = time.perf_counter() - inicio

        print(
            f"{endpoint}: HTTP "
            f"{respuesta.status_code} - {tiempo:.3f} s"
        )

    except requests.RequestException as error:
        print(f"{endpoint}: ERROR - {error}")

print("\nFIN DE LA PRUEBA CP27")