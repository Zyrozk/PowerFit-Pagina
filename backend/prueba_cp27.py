from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter, sleep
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

    niveles = [25, 50, 100, 150, 200]
    resumen = []

    print("=" * 65)
    print("POWERFIT COPIAPO - CP-27")
    print("PRUEBA DE ESTRES PROGRESIVO")
    print("=" * 65)

    for total in niveles:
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

                codigo = respuesta.status_code

            except requests.RequestException:
                codigo = 0

            tiempo = perf_counter() - inicio

            return tiempo, codigo

        print()
        print("-" * 65)
        print(f"NIVEL DE CARGA: {total} SOLICITUDES")
        print("-" * 65)

        with ThreadPoolExecutor(max_workers=total) as executor:
            resultados = list(
                executor.map(
                    solicitud,
                    range(1, total + 1)
                )
            )

        tiempos = [r[0] for r in resultados]

        exitosas = sum(
            1 for t, c in resultados if c == 200
        )

        errores = total - exitosas

        criticos = sum(
            1 for t, c in resultados
            if c == 0 or c >= 500
        )

        cumplimiento = sum(
            1 for t, c in resultados
            if c == 200 and t <= 2
        )

        porcentaje = cumplimiento / total * 100
        tasa_exito = exitosas / total * 100

        promedio = mean(tiempos)
        maximo = max(tiempos)

        print(f"Solicitudes exitosas: {exitosas}/{total}")
        print(f"Errores registrados: {errores}")
        print(f"Errores criticos: {criticos}")
        print(f"Tiempo promedio: {promedio:.3f} s")
        print(f"Tiempo minimo: {min(tiempos):.3f} s")
        print(f"Tiempo maximo: {maximo:.3f} s")
        print(f"Tasa de exito: {tasa_exito:.2f}%")
        print(f"Respuestas dentro de 2 s: {porcentaje:.2f}%")

        resumen.append(
            (
                total,
                exitosas,
                errores,
                criticos,
                promedio,
                maximo,
                porcentaje
            )
        )

        if criticos > 0:
            print("Carga detenida por errores criticos.")
            break

        sleep(5)

    print()
    print("=" * 80)
    print("RESUMEN FINAL CP-27")
    print("=" * 80)

    print(
        f"{'Carga':>6} | "
        f"{'Exitos':>6} | "
        f"{'Errores':>7} | "
        f"{'Criticos':>8} | "
        f"{'Promedio':>8} | "
        f"{'Maximo':>8} | "
        f"{'<=2s':>7}"
    )

    print("-" * 80)

    for total, exitosas, errores, criticos, promedio, maximo, porcentaje in resumen:
        print(
            f"{total:>6} | "
            f"{exitosas:>6} | "
            f"{errores:>7} | "
            f"{criticos:>8} | "
            f"{promedio:>7.3f}s | "
            f"{maximo:>7.3f}s | "
            f"{porcentaje:>6.2f}%"
        )

    niveles_estables = [
        r[0] for r in resumen
        if r[2] == 0
    ]

    niveles_objetivo = [
        r[0] for r in resumen
        if r[6] >= 95 and r[3] == 0
    ]

    print("-" * 80)

    print(
        "Mayor carga probada sin errores:",
        max(niveles_estables, default=0)
    )

    print(
        "Mayor carga probada que cumple meta de rendimiento:",
        max(niveles_objetivo, default=0)
    )

    try:
        respuesta = requests.get(
            base_url + "/api/clases/",
            headers=headers,
            timeout=30
        )

        print(
            "Verificacion posterior a la carga:",
            f"HTTP {respuesta.status_code}"
        )

    except requests.RequestException:
        print("Verificacion posterior: ERROR")

    print("=" * 80)
    print("PRUEBA DE ESTRES FINALIZADA")
    print("=" * 80)

ejecutar_prueba()