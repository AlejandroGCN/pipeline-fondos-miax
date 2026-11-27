
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from webscrapper.descargar_kids_bestinver import (
    obtener_fondos,
    obtener_documentos,
    HEADERS,
)


def main():

    kids = 0
    fichas = 0
    sin_documentos = 0
    errores = 0

    with requests.Session() as session:

        session.headers.update(HEADERS)
        fondos = obtener_fondos(session)

        for nombre, url in fondos:

            time.sleep(2)

            try:
                docs = obtener_documentos(session, url)

                tiene_kid = "datos_fundamentales" in docs
                tiene_ficha = "ficha_fondo" in docs

                kids += int(tiene_kid)
                fichas += int(tiene_ficha)

                if not docs:
                    sin_documentos += 1

                print(
                    f"[OK] {nombre} | "
                    f"KID: {tiene_kid} | "
                    f"Ficha: {tiene_ficha}"
                )

            except requests.RequestException as e:
                errores += 1
                print(f"[ERROR] {nombre}: {e}")

    print("\n" + "=" * 60)
    print("RESUMEN DEL DESCUBRIMIENTO")
    print("=" * 60)
    print(f"Paginas identificadas: {len(fondos)}")
    print(f"Documentos KID:        {kids}")
    print(f"Fichas de fondos:      {fichas}")
    print(f"Total documentos:      {kids + fichas}")
    print(f"Paginas sin documentos:{sin_documentos}")
    print(f"Errores HTTP:          {errores}")

    return 0 if fondos and kids and not errores else 1


if __name__ == "__main__":
    sys.exit(main())
