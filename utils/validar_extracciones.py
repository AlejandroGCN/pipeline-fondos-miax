"""Validacion determinista de las extracciones KID."""

import argparse
import html
import json
import math
import re
import unicodedata

from collections import Counter
from datetime import date
from pathlib import Path


CAMPOS = (
    "isin",
    "nombre_producto",
    "nombre_clase",
    "gestora",
    "fecha_documento",
    "sri",
    "periodo_mantenimiento_anios",
    "gastos_corrientes_pct",
    "costes_entrada_pct",
    "costes_salida_pct",
)

CAMPOS_COSTES = (
    "gastos_corrientes_pct",
    "costes_entrada_pct",
    "costes_salida_pct",
)

CAMPOS_IDENTIFICACION = (
    "isin",
    "nombre_producto",
    "gestora",
)


def normalizar(texto):
    texto = html.unescape(texto)
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.DOTALL)
    texto = re.sub(r"</?[a-zA-Z][^>]*>", "", texto)
    texto = unicodedata.normalize("NFKC", texto)
    texto = re.sub(r"[*_~`#|>]", "", texto)
    texto = re.sub(r"\s+", "", texto)
    return texto.casefold()


def isin_valido(isin):
    if not isinstance(isin, str):
        return False

    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        return False

    digitos = "".join(
        str(ord(c) - 55) if c.isalpha() else c
        for c in isin
    )

    total = 0

    for i, c in enumerate(reversed(digitos)):
        n = int(c)

        if i % 2:
            n *= 2

        total += n // 10 + n % 10

    return total % 10 == 0


def numero_valido(valor):
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and math.isfinite(valor)
    )


def coste_condicionado(evidencia):
    if not isinstance(evidencia, str):
        return False

    return bool(
        re.search(
            r"\b(desde|hasta|excepto|siempre que|"
            r"en caso de|durante|antes de|despues de|"
            r"después de|a partir de)\b",
            evidencia,
            flags=re.IGNORECASE,
        )
    )


def validar_documento(ruta_json, directorio_md):
    contenido = json.loads(
        ruta_json.read_text(encoding="utf-8-sig")
    )

    if not isinstance(contenido, dict):
        raise ValueError("El JSON no contiene un objeto")

    datos = contenido.get("datos")

    if not isinstance(datos, dict):
        raise ValueError("Falta el objeto datos")

    verificacion_original = contenido.get(
        "verificacion_evidencias", {}
    )

    if not isinstance(verificacion_original, dict):
        raise ValueError("Verificacion original invalida")

    ruta_md = directorio_md / (ruta_json.stem + ".md")

    errores = []
    advertencias = []
    estados = {}

    origen = contenido.get("markdown_origen")

    if not isinstance(origen, str) or not origen:
        errores.append("markdown_origen ausente")
    elif origen.split("/")[-1] != ruta_md.name:
        errores.append("markdown_origen no coincide")

    if not contenido.get("modelo"):
        advertencias.append("Modelo no informado")

    if ruta_md.exists():
        markdown = normalizar(
            ruta_md.read_text(encoding="utf-8-sig")
        )
    else:
        markdown = ""
        errores.append("Markdown asociado no encontrado")

    for campo in CAMPOS:
        valor = datos.get(campo)
        evidencia = datos.get(campo + "_evidencia")

        if campo not in datos:
            errores.append(f"Campo inexistente: {campo}")

        if valor is None:
            estados[campo] = "nulo"

            if evidencia:
                advertencias.append(
                    f"Evidencia con valor nulo: {campo}"
                )

            continue

        if not isinstance(evidencia, str) or not evidencia.strip():
            estados[campo] = "sin_evidencia"
            advertencias.append(f"Sin evidencia: {campo}")

        elif normalizar(evidencia) and normalizar(evidencia) in markdown:
            estados[campo] = "verificada"

        else:
            estados[campo] = "no_verificada"
            advertencias.append(
                f"Evidencia no verificada: {campo}"
            )

    isin = datos.get("isin")

    if not isin_valido(isin):
        errores.append("ISIN ausente o invalido")

    for campo in CAMPOS_IDENTIFICACION[1:]:
        valor = datos.get(campo)

        if not isinstance(valor, str) or not valor.strip():
            errores.append(f"Identificacion invalida: {campo}")

    sri = datos.get("sri")

    if type(sri) is not int or not 1 <= sri <= 7:
        errores.append("SRI ausente o fuera de rango")

    fecha_documento = datos.get("fecha_documento")

    if fecha_documento is not None:
        try:
            date.fromisoformat(fecha_documento)
        except (ValueError, TypeError):
            errores.append("Fecha de documento invalida")

    horizonte = datos.get("periodo_mantenimiento_anios")

    if horizonte is not None:
        if not numero_valido(horizonte) or horizonte <= 0:
            errores.append("Horizonte temporal invalido")

    for campo in CAMPOS_COSTES:
        valor = datos.get(campo)
        evidencia = datos.get(campo + "_evidencia")

        if valor is not None:
            if not numero_valido(valor):
                errores.append(f"Coste no numerico: {campo}")
            elif not 0 <= valor <= 100:
                advertencias.append(
                    f"Coste fuera del rango esperado: {campo}"
                )

            if coste_condicionado(evidencia):
                advertencias.append(
                    f"Coste condicionado: {campo}"
                )

    recuperadas = [
        campo for campo in CAMPOS
        if verificacion_original.get(campo) is False
        and estados[campo] == "verificada"
    ]

    return {
        "documento": ruta_json.name,
        "isin": isin,
        "nombre_producto": datos.get("nombre_producto"),
        "sri": sri,
        "datos": datos,
        "markdown_origen": origen,
        "modelo": contenido.get("modelo"),
        "estados_evidencias": estados,
        "evidencias_recuperadas": recuperadas,
        "errores": errores,
        "advertencias": advertencias,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Evaluacion Data Quality de documentos KID"
    )

    parser.add_argument("--json-dir", type=Path, required=True)
    parser.add_argument("--markdown-dir", type=Path, required=True)
    parser.add_argument("--salida", type=Path, required=True)

    args = parser.parse_args()

    if not args.json_dir.is_dir():
        parser.error("El directorio JSON no existe")

    if not args.markdown_dir.is_dir():
        parser.error("El directorio Markdown no existe")

    archivos = sorted(
        args.json_dir.glob("*_datos_fundamentales.json")
    )

    if not archivos:
        parser.error("No se encontraron extracciones KID")

    resultados = []
    fallos_lectura = []

    for archivo in archivos:
        try:
            resultados.append(
                validar_documento(archivo, args.markdown_dir)
            )
        except (OSError, ValueError, TypeError) as exc:
            fallos_lectura.append({
                "documento": archivo.name,
                "error": str(exc),
            })

    estados = Counter()
    por_campo = {campo: Counter() for campo in CAMPOS}
    isins = Counter()
    riesgos = Counter()
    recuperadas = 0

    for resultado in resultados:
        if isin_valido(resultado["isin"]):
            isins[resultado["isin"]] += 1

        sri = resultado["sri"]

        if type(sri) is int and 1 <= sri <= 7:
            riesgos[sri] += 1

        recuperadas += len(
            resultado["evidencias_recuperadas"]
        )

        for campo, estado in resultado["estados_evidencias"].items():
            estados[estado] += 1
            por_campo[campo][estado] += 1

    duplicados = {
        isin: n for isin, n in isins.items() if n > 1
    }

    verificadas = estados["verificada"]
    evaluadas = verificadas + estados["no_verificada"]
    informados = evaluadas + estados["sin_evidencia"]

    resumen = {
        "documentos_encontrados": len(archivos),
        "documentos_leidos": len(resultados),
        "fallos_lectura": len(fallos_lectura),
        "documentos_sin_errores": sum(
            not r["errores"] for r in resultados
        ),
        "documentos_con_errores": sum(
            bool(r["errores"]) for r in resultados
        ),
        "documentos_con_advertencias": sum(
            bool(r["advertencias"]) for r in resultados
        ),
        "isin_validos": sum(isins.values()),
        "isin_unicos_validos": len(isins),
        "duplicados_isin": duplicados,
        "distribucion_sri": dict(sorted(riesgos.items())),
        "campos_totales": len(resultados) * len(CAMPOS),
        "campos_informados": informados,
        "campos_nulos": estados["nulo"],
        "evidencias_verificadas": verificadas,
        "evidencias_no_verificadas": estados["no_verificada"],
        "campos_sin_evidencia": estados["sin_evidencia"],
        "evidencias_recuperadas": recuperadas,
        "tasa_verificacion_pct": round(
            100 * verificadas / evaluadas, 2
        ) if evaluadas else None,
        "cobertura_evidencias_pct": round(
            100 * verificadas / informados, 2
        ) if informados else None,
    }

    informe = {
        "resumen": resumen,
        "calidad_por_campo": {
            campo: dict(contador)
            for campo, contador in por_campo.items()
        },
        "documentos": resultados,
        "fallos_lectura": fallos_lectura,
    }

    args.salida.parent.mkdir(parents=True, exist_ok=True)

    args.salida.write_text(
        json.dumps(
            informe,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    print("\n=== RESUMEN DATA QUALITY ===")

    for clave, valor in resumen.items():
        print(f"{clave}: {valor}")

    print("\n=== CALIDAD POR CAMPO ===")

    for campo, contador in por_campo.items():
        print(f"{campo}: {dict(contador)}")

    print("\n=== INCIDENCIAS ===")

    for r in resultados:
        for mensaje in r["errores"]:
            print(f"[ERROR] {r['documento']}: {mensaje}")

        for mensaje in r["advertencias"]:
            print(f"[AVISO] {r['documento']}: {mensaje}")

        for campo in r["evidencias_recuperadas"]:
            print(f"[RECUPERADA] {r['documento']}: {campo}")

    for fallo in fallos_lectura:
        print(f"[ERROR] {fallo}")

    print(f"\nInforme generado: {args.salida}")

    return int(
        bool(fallos_lectura)
        or any(r["errores"] for r in resultados)
    )


if __name__ == "__main__":
    raise SystemExit(main())
