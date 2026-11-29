from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from statistics import mean
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import RefreshToken
import requests

def ejecutar_prueba():
    Usuario = get_user_model()

    socio = Usuario.objects.filter(
        rol="SOCIO",
        is_active=True
    ).first()

    if socio is None:
        print("ERROR: No existen socios activos.")
        return

    token = str(RefreshToken.for_user(socio).access_token)

    headers = {
        "Authorization": f"Bearer {token}"
    }

    base_url = "http://127.0.0.1:8000"

    rutas = [
        "/api/clases/",
        "/api/membresias/",
        "/api/membresias/reservas/"
    ]

    total = 100
    barrera = Barrier(total)

    def solicitud(numero):
        ruta = rutas[(numero - 1) % len(rutas)]

        barrera.wait(timeout=60)

        inicio = perf_counter()

        try:
            respuesta = requests.get(
                base_url + ruta,
                headers=headers,
                timeout=30
            )

            tiempo = perf_counter() - inicio
            codigo = respuesta.status_code

        except requests.RequestException:
            tiempo = perf_counter() - inicio
            codigo = 0

        cumple = codigo == 200 and tiempo <= 2

        return numero, ruta, tiempo, codigo, cumple

    print("=" * 65)
    print("POWERFIT COPIAPO - CP-26")
    print("PRUEBA DE SOLICITUDES CONCURRENTES")
    print("=" * 65)
    print("Solicitudes concurrentes:", total)
    print("Limite permitido: 2 segundos")
    print("Meta requerida: 95%")
    print("-" * 65)

    with ThreadPoolExecutor(max_workers=total) as executor:
        resultados = list(
            executor.map(solicitud, range(1, total + 1))
        )

    tiempos = []
    exitosas = 0
    cumplimiento = 0
    errores = 0
    criticos = 0

    for numero, ruta, tiempo, codigo, cumple in resultados:
        tiempos.append(tiempo)

        if codigo == 200:
            exitosas += 1
        else:
            errores += 1

        if codigo == 0 or codigo >= 500:
            criticos += 1

        if cumple:
            cumplimiento += 1

        estado = "CUMPLE" if cumple else "NO CUMPLE"

        print(
            f"Solicitud {numero:03d} | "
            f"{tiempo:.3f} s | "
            f"HTTP {codigo} | "
            f"{estado}"
        )

    porcentaje = cumplimiento / total * 100

    print("=" * 65)
    print("RESULTADOS CP-26")
    print("=" * 65)
    print(f"Total de solicitudes: {total}")
    print(f"Solicitudes exitosas: {exitosas}")
    print(f"Respuestas dentro de 2 segundos: {cumplimiento}")
    print(f"Errores registrados: {errores}")
    print(f"Errores criticos: {criticos}")
    print(f"Tiempo promedio: {mean(tiempos):.3f} s")
    print(f"Tiempo minimo: {min(tiempos):.3f} s")
    print(f"Tiempo maximo: {max(tiempos):.3f} s")
    print(f"Cumplimiento: {porcentaje:.2f}%")
    print("Meta requerida: 95%")

    print(
        "RESULTADO:",
        "APROBADO"
        if porcentaje >= 95 and criticos == 0
        else "FALLIDO"
    )

    print("=" * 65)

ejecutar_prueba()