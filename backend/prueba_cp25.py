from time import perf_counter
from statistics import mean
from django.db import transaction
from rest_framework.test import APIClient
from membresias.models import Reserva, SesionQRAsistencia

def ejecutar_prueba():
    sesiones = SesionQRAsistencia.objects.filter(
        habilitada=True
    ).select_related("clase")

    sesion = next(
        (s for s in sesiones if s.vigente),
        None
    )

    if sesion is None:
        print("ERROR: No existe un QR vigente.")
        return

    reserva = Reserva.objects.filter(
        clase_id=sesion.clase_id,
        estado=Reserva.Estado.CONFIRMADA
    ).select_related("socio").first()

    if reserva is None:
        print("ERROR: No existen reservas confirmadas.")
        return

    cliente = APIClient()
    cliente.force_authenticate(user=reserva.socio)

    tiempos = []
    exitosas = 0
    cumplimiento = 0
    intentos = 20

    print("=" * 60)
    print("POWERFIT COPIAPO - CP-25")
    print("TIEMPO DE VALIDACION DE ACCESO QR")
    print("=" * 60)
    print("Clase:", sesion.clase.get_tipo_display())
    print("Intentos:", intentos)
    print("Limite permitido: 10 segundos")
    print("-" * 60)

    for i in range(1, intentos + 1):
        with transaction.atomic():
            Reserva.objects.filter(
                pk=reserva.pk
            ).update(
                asistencia=Reserva.Asistencia.PENDIENTE
            )

            inicio = perf_counter()

            respuesta = cliente.post(
                "/api/membresias/qr/escanear/",
                {"token": sesion.token},
                format="json"
            )

            tiempo = perf_counter() - inicio
            tiempos.append(tiempo)

            codigo = getattr(
                respuesta, "data", {}
            ).get("codigo", "")

            exito = (
                respuesta.status_code == 200
                and codigo == "ASISTENCIA_REGISTRADA"
            )

            cumple = exito and tiempo <= 10

            if exito:
                exitosas += 1

            if cumple:
                cumplimiento += 1

            resultado = "CUMPLE" if cumple else "NO CUMPLE"

            print(
                f"Intento {i:02d} | "
                f"{tiempo:.3f} segundos | "
                f"HTTP {respuesta.status_code} | "
                f"{resultado}"
            )

            transaction.set_rollback(True)

    porcentaje = cumplimiento / intentos * 100

    print("=" * 60)
    print("RESULTADOS CP-25 - API QR")
    print("=" * 60)
    print(f"Total de intentos: {intentos}")
    print(f"Validaciones exitosas: {exitosas}")
    print(f"Validaciones dentro del limite: {cumplimiento}")
    print(f"Tiempo promedio: {mean(tiempos):.3f} s")
    print(f"Tiempo minimo: {min(tiempos):.3f} s")
    print(f"Tiempo maximo: {max(tiempos):.3f} s")
    print(f"Cumplimiento: {porcentaje:.2f}%")
    print("Meta requerida: 95%")

    print(
        "RESULTADO:",
        "APROBADO" if porcentaje >= 95 else "FALLIDO"
    )

    print("Cambios en asistencias revertidos.")
    print("=" * 60)

ejecutar_prueba()