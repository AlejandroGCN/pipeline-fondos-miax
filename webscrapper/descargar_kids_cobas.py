"""
Descarga los KID (enlaces "PRIIP pdf") de los fondos de inversión de Cobas AM y los guarda en S3.

Flujo:
  1. Lee robots.txt y abre https://www.cobasam.com/productos/. La lista completa de productos está
     en la variable JavaScript `product_map` del HTML inicial (no hace falta ejecutar JavaScript).
     Solo se usan los fondos de inversión (/productos/inversion-libre/<fondo>/): se excluyen los
     planes de pensiones (publican un "DFP", no un PRIIP) y los fondos de Luxemburgo (publican un
     "KIID" y no tienen un bloque por clase).
  2. En la ficha de cada fondo hay un bloque <article class="ficha"> por clase (A, B, C, D...), cada
     uno con su ISIN y su enlace "PRIIP pdf". Los fondos con una sola clase quedan como "unica".
  3. Descarga cada PDF y lo sube a
         s3://<bucket>/download/<prefijo>/<AAAAMMDD>/<slug-fondo>[_<clase>]_datos_fundamentales.pdf
     con los metadatos url-origen, isin, gestora, fecha-descarga y sha256.
  4. Sube al lado un `_manifiesto.json` con una fila por documento.

Con --solo-listar no se usa S3 ni credenciales: no descarga ningún PDF, solo imprime lo que
descargaría y escribe el manifiesto en local (--manifiesto-local).

Las credenciales de AWS se toman de la configuración estándar (aws configure / aws login,
variables de entorno o perfil con AWS_PROFILE).

Uso:
    python descargar_kids_cobas.py [--bucket curso-miax-pipeline-fondos]
                                   [--prefijo cobas] [--fecha AAAAMMDD] [--delay 1.0]
                                   [--solo-listar] [--manifiesto-local manifiesto_cobas.json]
"""

import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.robotparser
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from botocore.exceptions import BotoCoreError, ClientError
from lxml import html

# Raíz del repo en el path para poder importar el paquete común al ejecutar el script directamente
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import almacenamiento_s3 as alm  # noqa: E402

GESTORA = "cobas"
BASE = "https://www.cobasam.com"
URL_PRODUCTOS = BASE + "/productos/"
USER_AGENT = "practica-master-miax/1.0"
MAX_PETICIONES = 60  # una ejecución normal hace unas 32; el tope evita bucles sin fin
SUFIJO_KID = "datos_fundamentales"  # las etapas 2 y 3 reconocen así el KID
NOMBRE_MANIFIESTO = "_manifiesto.json"  # .json: las etapas siguientes listan solo los .pdf
CLASE_UNICA = "Única"

# Ficha de un fondo de inversión: /productos/inversion-libre/<fondo>/
RE_FICHA_FONDO = re.compile(r"/productos/inversion-libre/[^/]+/?$")
RE_PRODUCT_MAP = re.compile(r"url:'(https?://[^']+)'")  # dentro de `product_map = [{product_id:'..',url:'..'},...]`

# Selectores: el principal es el XPath encontrado en la web; el de respaldo es más general
XPATH_BLOQUES = '//article[contains(@class, "ficha")]'
XPATH_TITULO_DOCS = './/article[contains(@class, "download-docs")]/h3'
XPATH_ENLACES = './/a[contains(@class, "download")]'
XPATH_ENLACES_RESPALDO = ".//a[@href]"
XPATH_FILAS = './/div[contains(@class, "value-row")]'

RE_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")


def normalizar(texto: str) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


def slug(texto: str) -> str:
    """Texto en minúsculas, sin acentos ni ñ, con solo [a-z0-9-]: 'Compañías FI' -> 'companias-fi'."""
    return re.sub(r"[^a-z0-9]+", "-", normalizar(texto)).strip("-")


def nombre_fichero(fondo: str, clase: str | None) -> str:
    """<slug-fondo>[_<clase>]_datos_fundamentales.pdf (la clase única queda como `unica`)."""
    partes = [slug(fondo) or "fondo"]
    if clase:
        partes.append(slug(clase))
    partes.append(SUFIJO_KID)
    return "_".join(partes) + ".pdf"


def es_enlace_kid(texto: str) -> bool:
    """El enlace al KID se llama "PRIIP pdf" (con un <span> dentro)."""
    return normalizar(texto).startswith("priip")


class Cliente:
    """Sesión HTTP educada: User-Agent honesto, pausa entre peticiones, tope total y robots.txt."""

    def __init__(self, delay: float):
        self.delay = delay
        self.peticiones = 0
        self.ultima = None
        self.robots = None
        self.sesion = requests.Session()
        self.sesion.headers["User-Agent"] = USER_AGENT

    def get(self, url: str, timeout: int = 30):
        if self.peticiones >= MAX_PETICIONES:
            raise alm.ErrorEtapa(f"tope de {MAX_PETICIONES} peticiones alcanzado")
        if self.ultima is not None:
            falta = self.delay - (time.monotonic() - self.ultima)
            if falta > 0:
                time.sleep(falta)
        self.peticiones += 1
        try:
            return self.sesion.get(url, timeout=timeout)
        finally:
            self.ultima = time.monotonic()

    def pagina(self, url: str) -> str:
        """Devuelve el HTML de una página (error si el servidor responde con fallo)."""
        resp = self.get(url)
        resp.raise_for_status()
        return resp.text

    def cargar_robots(self) -> None:
        """Lee robots.txt. Sin reglas (404...) todo está permitido (RFC 9309); con error 5xx, nada."""
        resp = self.get(BASE + "/robots.txt")
        if resp.status_code >= 500:
            raise alm.ErrorEtapa(f"robots.txt no disponible (HTTP {resp.status_code})")
        self.robots = urllib.robotparser.RobotFileParser()
        self.robots.parse(resp.text.splitlines() if resp.status_code == 200 else [])

    def permitido(self, url: str) -> bool:
        """Aplica robots.txt de Cobas a sus URL; los PDF (en un bucket S3 público) no dependen de él."""
        if urlparse(url).netloc != urlparse(BASE).netloc:
            return True
        return self.robots.can_fetch(USER_AGENT, url)


def texto(nodo) -> str:
    """Texto de un nodo con los espacios normalizados."""
    return " ".join(nodo.text_content().split())


def parsear_productos(texto_html: str) -> list[str]:
    """URL de las fichas de fondos de inversión que lista /productos/ (sin duplicados).

    Primero se lee `product_map` (lista completa) y después los enlaces <a href> de la página.
    """
    candidatas = RE_PRODUCT_MAP.findall(texto_html)
    candidatas += [urljoin(URL_PRODUCTOS, href) for href in html.fromstring(texto_html).xpath("//a/@href")]
    fichas = []
    for url in candidatas:
        propia = urlparse(url).netloc == urlparse(BASE).netloc  # no seguir enlaces a otras webs
        if propia and RE_FICHA_FONDO.search(url) and url not in fichas:
            fichas.append(url)
    return fichas


def parsear_ficha(texto_html: str, url_ficha: str) -> list[dict]:
    """Un dict por clase del fondo: fondo, clase, isin y url_pdf (None si no hay enlace PRIIP)."""
    arbol = html.fromstring(texto_html)
    titulo = arbol.xpath("//h1")
    fondo = texto(titulo[0]) if titulo else url_ficha

    bloques = arbol.xpath(XPATH_BLOQUES)
    if not bloques:
        print("    [aviso] XPath de bloques por clase no encontrado, usando respaldo (la página entera).")
        bloques = [arbol]

    clases = []
    for bloque in bloques:
        enlaces = [a for a in bloque.xpath(XPATH_ENLACES) if es_enlace_kid(a.text_content())]
        if not enlaces:
            enlaces = [a for a in bloque.xpath(XPATH_ENLACES_RESPALDO) if es_enlace_kid(a.text_content())]
        url_pdf = urljoin(url_ficha, enlaces[0].get("href")) if enlaces else None

        isin = None
        for fila in bloque.xpath(XPATH_FILAS):
            if normalizar(fila.xpath('string(.//p[@class="keys"])')) == "codigo isin":
                valor = fila.xpath('string(.//p[@class="values"])').strip()
                isin = valor if RE_ISIN.match(valor) else None

        titulos = bloque.xpath(XPATH_TITULO_DOCS)  # "Documentación fondo - X Clase A"
        m = re.search(r"Clase\s+(\S+)\s*$", texto(titulos[0])) if titulos else None
        if not m and url_pdf:  # plan B: la carpeta del PDF es ".../Clase+A/"
            m = re.search(r"Clase\+?\s*([A-Z0-9]+)/", url_pdf)
        clases.append({
            "fondo": fondo, "clase": m.group(1) if m else None, "isin": isin,
            "url_ficha": url_ficha, "url_pdf": url_pdf, "fecha_documento": None,
        })
    if len(clases) == 1 and clases[0]["clase"] is None:
        clases[0]["clase"] = CLASE_UNICA  # fondo de clase única (sin "Clase X")
    return clases


def fila_manifiesto(doc: dict, clave: str, contenido: bytes | None = None) -> dict:
    """Una fila del manifiesto. Sin contenido (--solo-listar) no hay sha256, tamaño ni fecha de descarga."""
    descargado = contenido is not None
    return {
        "fondo": doc["fondo"],
        "clase": doc["clase"],
        "isin": doc["isin"],
        "url_origen": doc["url_pdf"],
        "clave_s3": clave,
        "sha256": hashlib.sha256(contenido).hexdigest() if descargado else None,
        "bytes": len(contenido) if descargado else None,
        "fecha_descarga": datetime.now(timezone.utc).isoformat(timespec="seconds") if descargado else None,
        "fecha_documento": doc["fecha_documento"],
        "url_ficha": doc["url_ficha"],
    }


def metadatos_s3(fila: dict) -> dict:
    """Metadatos del objeto en S3 (x-amz-meta-*); el isin solo si se conoce."""
    meta = {
        "url-origen": fila["url_origen"],
        "gestora": GESTORA,
        "fecha-descarga": fila["fecha_descarga"],
        "sha256": fila["sha256"],
    }
    if fila["isin"]:
        meta["isin"] = fila["isin"]
    return meta


def descargar_documentos(
    bucket: str = alm.BUCKET_POR_DEFECTO,
    prefijo: str = GESTORA,
    fecha: str | None = None,
    delay: float = 1.0,
    solo_listar: bool = False,
    manifiesto_local: str | None = None,
) -> dict:
    """Descarga los KID de Cobas (uno por clase) y los sube a S3 junto con `_manifiesto.json`.

    `fecha` (AAAAMMDD) es la subcarpeta de destino; por defecto, hoy. Con `solo_listar` no se usa
    S3 ni se descarga ningún PDF: `claves` son las que se subirían y el manifiesto se escribe en
    `manifiesto_local` (por defecto manifiesto_cobas.json).
    Devuelve el resumen con `bucket`, `prefijo`, `fecha`, `claves` (los PDF, no el manifiesto)
    y `fallos`; es el evento de entrada de la etapa 2.
    """
    fecha = alm.comprobar_fecha(fecha) if fecha else date.today().strftime("%Y%m%d")
    carpeta_s3 = alm.carpeta(alm.CARPETA_DESCARGA, prefijo, fecha)
    s3 = None if solo_listar else alm.conectar(bucket)
    destino = "(solo listar, sin S3)" if solo_listar else f"s3://{bucket}/{carpeta_s3}/"
    print(f"Destino: {destino}\n")

    cliente = Cliente(delay)
    try:
        cliente.cargar_robots()
        if not cliente.permitido(URL_PRODUCTOS):
            raise alm.ErrorEtapa("robots.txt no permite leer /productos/: se aborta")
        fichas = parsear_productos(cliente.pagina(URL_PRODUCTOS))
    except requests.RequestException as e:
        raise alm.ErrorEtapa(f"no se pudo abrir la web de Cobas: {e}") from e
    print(f"Encontrados {len(fichas)} fondos.\n")

    filas, fallos = [], []
    for url_ficha in fichas:
        print(f"- {url_ficha}")
        if not cliente.permitido(url_ficha):
            print("    [omitida] robots.txt no la permite")
            fallos.append({"fondo": url_ficha, "detalle": "robots.txt"})
            continue
        try:
            docs = parsear_ficha(cliente.pagina(url_ficha), url_ficha)
        except requests.RequestException as e:
            print(f"    [error] no se pudo abrir la página: {e}")
            fallos.append({"fondo": url_ficha, "detalle": "página"})
            continue

        for doc in docs:
            nombre = f"{doc['fondo']} {doc['clase'] or ''}".strip()
            if not doc["url_pdf"]:
                print(f"    [sin documento] {nombre}")
                continue
            if not cliente.permitido(doc["url_pdf"]):
                print(f"    [omitido] robots.txt no permite el PDF de {nombre}")
                fallos.append({"fondo": nombre, "detalle": "robots.txt"})
                continue

            clave = f"{carpeta_s3}/{nombre_fichero(doc['fondo'], doc['clase'])}"
            if any(f["clave_s3"] == clave for f in filas):
                print(f"    [error] nombre repetido: {clave}")
                fallos.append({"fondo": nombre, "detalle": "nombre repetido"})
                continue

            if solo_listar:
                filas.append(fila_manifiesto(doc, clave))
                print(f"    [listar] {clave} <- {doc['url_pdf']}")
                continue
            try:
                resp = cliente.get(doc["url_pdf"], timeout=60)
                resp.raise_for_status()
            except requests.RequestException as e:
                print(f"    [error] descarga {nombre}: {e}")
                fallos.append({"fondo": nombre, "detalle": "descarga"})
                continue
            if not resp.content.startswith(b"%PDF"):
                print(f"    [error] lo descargado de {nombre} no es un PDF")
                fallos.append({"fondo": nombre, "detalle": "no es un PDF"})
                continue
            fila = fila_manifiesto(doc, clave, resp.content)
            try:
                alm.escribir(s3, bucket, clave, resp.content, "application/pdf", metadatos_s3(fila))
            except (BotoCoreError, ClientError) as e:
                print(f"    [error] subida {nombre}: {e}")
                fallos.append({"fondo": nombre, "detalle": "subida S3"})
                continue
            filas.append(fila)
            print(f"    [ok] s3://{bucket}/{clave}")

    manifiesto = json.dumps(filas, ensure_ascii=False, indent=2)
    if solo_listar and not manifiesto_local:
        manifiesto_local = f"manifiesto_{GESTORA}.json"
    if manifiesto_local:
        ruta = Path(manifiesto_local)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(manifiesto, encoding="utf-8")
        print(f"\nManifiesto local: {ruta}")
    clave_manifiesto = None
    if not solo_listar:
        clave_manifiesto = f"{carpeta_s3}/{NOMBRE_MANIFIESTO}"
        try:
            alm.escribir(s3, bucket, clave_manifiesto, manifiesto.encode("utf-8"), "application/json",
                         {"gestora": GESTORA})
        except (BotoCoreError, ClientError) as e:
            print(f"[error] subida del manifiesto: {e}")
            fallos.append({"fondo": "manifiesto", "detalle": "subida S3"})
            clave_manifiesto = None

    verbo = "Listados" if solo_listar else "Subidos"
    print(f"\n{verbo} {len(filas)} documentos ({cliente.peticiones} peticiones).")
    if fallos:
        print(f"Fallos ({len(fallos)}):")
        for fallo in fallos:
            print(f"  - {fallo['fondo']}: {fallo['detalle']}")
    return {
        "bucket": bucket, "prefijo": prefijo, "fecha": fecha, "carpeta": carpeta_s3,
        "claves": [f["clave_s3"] for f in filas], "manifiesto": clave_manifiesto, "fallos": fallos,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bucket", default=alm.BUCKET_POR_DEFECTO, help="Bucket de S3 de destino")
    parser.add_argument("--prefijo", default=GESTORA, help="Gestora (carpeta dentro de download/)")
    parser.add_argument(
        "--fecha", type=alm.fecha_valida, default=date.today().strftime("%Y%m%d"),
        help="Subcarpeta de fecha AAAAMMDD (por defecto, hoy)",
    )
    parser.add_argument("--delay", type=float, default=1.0, help="Segundos de espera entre peticiones")
    parser.add_argument("--solo-listar", action="store_true",
                        help="No usa S3 ni descarga PDF: imprime lo que descargaría y escribe el manifiesto local")
    parser.add_argument("--manifiesto-local", help="Ruta donde guardar una copia local del manifiesto")
    args = parser.parse_args(argv)

    try:
        resumen = descargar_documentos(
            args.bucket, args.prefijo, args.fecha, args.delay, args.solo_listar, args.manifiesto_local)
    except alm.ErrorEtapa as e:
        print(f"[error] {e}")
        return 1
    return 1 if resumen["fallos"] else 0


if __name__ == "__main__":
    sys.exit(main())
