"""Pruebas unitarias del extractor KID sin servicios AWS reales."""

import unittest
from unittest.mock import patch, MagicMock

from structured_output import extractor_kid as ext


BUCKET = "bucket-pruebas"
PREFIJO = "bestinver"
FECHA = "20261127"

MD = "markdown/bestinver/20261127/prueba_datos_fundamentales.md"
JSON = "extraction/bestinver/20261127/prueba_datos_fundamentales.json"

MD2 = "markdown/bestinver/20261127/prueba2_datos_fundamentales.md"


class TestExtractor(unittest.TestCase):

    def setUp(self):
        parche_alm = patch.object(ext, "alm")
        self.alm = parche_alm.start()
        self.addCleanup(parche_alm.stop)

        self.alm.CARPETA_MARKDOWN = "markdown"
        self.alm.CARPETA_EXTRACCION = "extraction"
        self.alm.resolver_fecha.return_value = FECHA
        self.alm.carpeta.side_effect = (
            lambda etapa, prefijo, fecha:
            f"{etapa}/{prefijo}/{fecha}"
        )

        self.alm.leer.return_value = (
            b"ISIN: ES0114673033. Fondo de prueba. SRI 4."
        )

        parche_modelo = patch.object(ext, "ChatBedrockConverse")
        self.modelo = parche_modelo.start()
        self.addCleanup(parche_modelo.stop)

        self.datos = ext.DatosKID(
            isin="ES0114673033",
            nombre_producto="Fondo de prueba",
            gestora="Gestora de prueba",
            sri=4,
            isin_evidencia="ISIN: ES0114673033",
        )

        self.estructurado = MagicMock()
        self.estructurado.invoke.return_value = self.datos

        self.modelo.return_value.with_structured_output.return_value = (
            self.estructurado
        )

    def ejecutar(self, sobrescribir=False, claves=None):
        return ext.extraer_kids(
            bucket=BUCKET,
            prefijo=PREFIJO,
            fecha=FECHA,
            claves=[MD] if claves is None else claves,
            sobrescribir=sobrescribir,
        )

    def test_json_existente(self):
        self.alm.existe.return_value = True

        resultado = self.ejecutar()

        self.assertEqual(resultado["claves"], [JSON])
        self.assertEqual(resultado["extraidos"], [])
        self.assertEqual(resultado["omitidos"], [JSON])
        self.assertEqual(resultado["fallos"], [])

        self.modelo.assert_not_called()
        self.alm.leer.assert_not_called()
        self.alm.escribir.assert_not_called()

    def test_json_inexistente(self):
        self.alm.existe.side_effect = [True, False]

        resultado = self.ejecutar()

        self.assertEqual(resultado["extraidos"], [JSON])
        self.assertEqual(resultado["omitidos"], [])
        self.assertEqual(resultado["fallos"], [])

        self.modelo.assert_called_once()
        self.estructurado.invoke.assert_called_once()
        self.alm.escribir.assert_called_once()

    def test_sobrescribir(self):
        self.alm.existe.return_value = True

        resultado = self.ejecutar(sobrescribir=True)

        self.assertEqual(resultado["extraidos"], [JSON])
        self.assertEqual(resultado["omitidos"], [])
        self.assertEqual(resultado["fallos"], [])

        self.modelo.assert_called_once()
        self.estructurado.invoke.assert_called_once()
        self.alm.escribir.assert_called_once()

    def test_markdown_inexistente(self):
        self.alm.existe.return_value = False

        resultado = self.ejecutar()

        self.assertEqual(resultado["claves"], [])
        self.assertEqual(len(resultado["fallos"]), 1)

        self.modelo.assert_not_called()
        self.alm.escribir.assert_not_called()

    def test_error_bedrock(self):
        self.alm.existe.side_effect = [True, False]

        self.estructurado.invoke.side_effect = RuntimeError(
            "Error simulado de Bedrock"
        )

        resultado = self.ejecutar()

        self.assertEqual(resultado["claves"], [])
        self.assertEqual(len(resultado["fallos"]), 1)

        self.alm.escribir.assert_not_called()

    def test_reutilizacion_del_modelo(self):
        self.alm.existe.side_effect = [True, False, True, False]

        resultado = self.ejecutar(claves=[MD, MD2])

        self.assertEqual(len(resultado["extraidos"]), 2)
        self.assertEqual(resultado["fallos"], [])

        self.modelo.assert_called_once()

        self.assertEqual(self.estructurado.invoke.call_count, 2)
        self.assertEqual(self.alm.escribir.call_count, 2)


if __name__ == "__main__":
    unittest.main()
