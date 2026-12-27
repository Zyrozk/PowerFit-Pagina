from django.test import TestCase

from clases.models import (
    CategoriaClase,
    TipoClase,
    obtener_categoria_tipo_clase,
)

from .models import (
    PlanMembresia,
    ConfiguracionPrecio,
)


class MusculacionConfiguracionTest(TestCase):

    def test_tipo_musculacion_creado(self):

        tipo = TipoClase.objects.get(
            codigo="MUSCULACION"
        )

        self.assertEqual(
            tipo.categoria,
            CategoriaClase.MUSCULACION
        )

    def test_tipo_dirigida_por_defecto(self):

        tipo = TipoClase.objects.create(
            nombre="Clase dirigida de prueba",
            cupos_predeterminados=17
        )

        self.assertEqual(
            tipo.categoria,
            CategoriaClase.DIRIGIDA
        )

    def test_identificar_categoria_musculacion(self):

        self.assertEqual(
            obtener_categoria_tipo_clase(
                "MUSCULACION"
            ),
            CategoriaClase.MUSCULACION
        )

    def test_membresia_musculacion_creada(self):

        plan = PlanMembresia.objects.get(
            codigo="PLAN_MUSCULACION"
        )

        self.assertEqual(
            plan.precio_clp,
            50000
        )

        self.assertEqual(
            plan.clases,
            12
        )

        self.assertEqual(
            plan.categoria,
            CategoriaClase.MUSCULACION
        )

    def test_plan_dirigidas_por_defecto(self):

        plan = PlanMembresia.objects.create(
            nombre="Plan dirigido de prueba",
            precio_clp=30000,
            clases=10
        )

        self.assertEqual(
            plan.categoria,
            CategoriaClase.DIRIGIDA
        )

    def test_precio_particular_musculacion(self):

        precio = ConfiguracionPrecio.objects.get(
            clave="CLASE_PARTICULAR_MUSCULACION"
        )

        self.assertEqual(
            precio.precio_clp,
            7000
        )

    def test_precio_particular_dirigidas(self):

        precio = ConfiguracionPrecio.objects.get(
            clave="CLASE_PARTICULAR"
        )

        self.assertEqual(
            precio.precio_clp,
            3500
        )