
import argparse
import sys
from pathlib import Path

from io import BytesIO
from pypdf import PdfReader

# Permitir la importacion del modulo comun
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import almacenamiento_s3 as alm


def validar_pdfs(bucket, gestora, fecha):

    s3 = alm.conectar(bucket)
    carpeta = alm.carpeta("download", gestora, fecha)
    claves = alm.listar_claves(s3, bucket, carpeta, ".pdf")

    total = len(claves)
    kids = sum(k.endswith("_datos_fundamentales.pdf") for k in claves)
    fichas = sum(k.endswith("_ficha_fondo.pdf") for k in claves)

    correctos = 0
    errores = 0
    paginas = 0

    print(f"\nBucket: {bucket}")
    print(f"Gestora: {gestora}")
    print(f"Fecha: {fecha}")
    print("-" * 70)

    for clave in claves:
        nombre = clave.split("/")[-1]

        try:
            contenido = alm.leer(s3, bucket, clave)

            if not contenido.startswith(b"%PDF-"):
                raise ValueError("Cabecera PDF no valida")

            doc = PdfReader(BytesIO(contenido))

            if doc.is_encrypted:
                raise ValueError("Documento protegido")

            num_paginas = len(doc.pages)

            if num_paginas == 0:
                raise ValueError("Documento sin paginas")

            paginas += num_paginas
            correctos += 1

            print(f"[OK] {nombre} - {num_paginas} paginas")

        except Exception as e:
            errores += 1
            print(f"[ERROR] {nombre}: {e}")

    print("\n" + "=" * 70)
    print("RESUMEN DE VALIDACION")
    print("=" * 70)
    print(f"Total PDF:          {total}")
    print(f"Documentos KID:     {kids}")
    print(f"Fichas de fondos:   {fichas}")
    print(f"PDF correctos:      {correctos}")
    print(f"PDF con errores:    {errores}")
    print(f"Total paginas:      {paginas}")

    if total:
        print(f"Tasa de exito:      {correctos / total:.2%}")

    return 0 if total > 0 and errores == 0 else 1


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Validacion de documentos PDF almacenados en S3"
    )

    parser.add_argument(
        "--bucket",
        default=alm.BUCKET_POR_DEFECTO
    )

    parser.add_argument(
        "--gestora",
        default="bestinver"
    )

    parser.add_argument(
        "--fecha",
        required=True,
        type=alm.fecha_valida
    )

    args = parser.parse_args()

    sys.exit(validar_pdfs(
        args.bucket,
        args.gestora,
        args.fecha
    ))
