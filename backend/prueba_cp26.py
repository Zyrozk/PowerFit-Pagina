import time
import requests
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from getpass import getpass

BASE_URL = "http://127.0.0.1:8000"
TOTAL = 100
LIMITE = 2

correo = input("Correo del SOCIO: ")
password = getpass("Contraseña: ")

login = requests.post(
    f"{BASE_URL}/api/token/",
    json={
        "email": correo,
        "password": password
    },
    timeout=30
)

if login.status_code != 200:
    print("Error de autenticación:", login.status_code)
    raise SystemExit(1)

headers = {
    "Authorization": f"Bearer {login.json()['access']}"
}

endpoints = [
    "/api/clases/",
    "/api/membresias/",
    "/api/membresias/reservas/"
]

barrera = Barrier(TOTAL)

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
            time.perf_counter() - inicio,
            endpoint
        )

    except requests.RequestException:
        return 0, time.perf_counter() - inicio, endpoint

print("\nIniciando 100 solicitudes concurrentes...\n")

with ThreadPoolExecutor(max_workers=TOTAL) as executor:
    resultados = list(executor.map(ejecutar, range(TOTAL)))

for endpoint in endpoints:
    grupo = [
        (c, t) for c, t, e in resultados
        if e == endpoint
    ]

    total = len(grupo)
    exitosas = sum(c == 200 for c, t in grupo)
    tiempos = [t for c, t in grupo]
    dentro = sum(c == 200 and t <= LIMITE for c, t in grupo)

    print("\n" + "=" * 50)
    print(f"Endpoint: {endpoint}")
    print(f"Solicitudes: {total}")
    print(f"Exitosas: {exitosas}")
    print(f"Promedio: {sum(tiempos)/total:.3f} s")
    print(f"Máximo: {max(tiempos):.3f} s")
    print(f"Cumplimiento: {dentro/total*100:.2f}%")

print("\n" + "=" * 50)

exitosas = sum(c == 200 for c, t, e in resultados)
dentro = sum(c == 200 and t <= LIMITE for c, t, e in resultados)

print(f"Exitosas totales: {exitosas}/{TOTAL}")
print(f"Cumplimiento global: {dentro/TOTAL*100:.2f}%")