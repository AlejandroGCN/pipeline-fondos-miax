"""Pruebas del scraper de Cobas: sin red ni AWS (páginas reales guardadas y un S3 falso)."""

import hashlib
import json

import pytest

import descargar_kids_cobas as cb
from common import almacenamiento_s3 as alm
from conftest import SesionFalsa

FECHA = "20261129"
CARPETA = f"download/cobas/{FECHA}"
RAIZ_FICHAS = "https://www.cobasam.com/productos/inversion-libre/"
FICHA_CONCENTRADOS = RAIZ_FICHAS + "cobas_concentrados_fil/"
FICHA_RENTA = RAIZ_FICHAS + "cobas_renta/"
PDF_RENTA = ("https://cobas-static-content.s3.eu-west-1.amazonaws.com/documentos/cobas/"
             "Documentos+web+publica+Yuri+-+ESP/Fondos+de+inversion/Cobas+Renta/dfi-renta.pdf")
PDF_CONCENTRADOS_A = ("https://cobas-static-content.s3.eu-west-1.amazonaws.com/documentos/cobas/"
                      "Documentos+web+publica+Yuri+-+ESP/Fondos+de+inversion/Cobas+Concentrados/Clase+A/"
                      "dfi-concentrados.pdf")

# /productos/ reducido a 2 fondos, un plan de pensiones y un fondo de Luxemburgo (que se excluyen)
PRODUCTOS = f"""<html><body><script>
var product_map = [{{product_id:'COBAS_RENTA',url:'{FICHA_RENTA}'}},
{{product_id:'COBAS_PP',url:'https://www.cobasam.com/productos/pensiones/cobas-global-pp/'}},
{{product_id:'LUX',url:'https://www.cobasam.com/productos/cobas-lux-sicav/cobas-lux-international/'}},
{{product_id:'COBAS_CONC',url:'{FICHA_CONCENTRADOS}'}}];
</script><a href="/productos/inversion-libre/cobas_renta/">Renta (repetido)</a>
<a href="https://otra-web.com/productos/inversion-libre/x/">otra web</a></body></html>"""


@pytest.fixture
def web(html_real, usar_sesion):
    """Sesión falsa con la web de Cobas reducida a 2 fondos reales."""
    paginas = {
        cb.BASE + "/robots.txt": "User-agent: *\nDisallow:\n",
        cb.URL_PRODUCTOS: PRODUCTOS,
        FICHA_RENTA: html_real("cobas_renta.html"),
        FICHA_CONCENTRADOS: html_real("cobas_concentrados.html"),
    }
    return usar_sesion(cb, SesionFalsa(paginas))


# --- piezas sueltas -------------------------------------------------------------------------

def test_slug_sin_acentos_ni_enies():
    assert cb.slug("Cobas Grandes Compañías FI") == "cobas-grandes-companias-fi"
    assert cb.slug("Cobas Selección FI") == "cobas-seleccion-fi"


def test_nombre_fichero_con_clase_y_clase_unica():
    assert cb.nombre_fichero("Cobas Concentrados FIL", "A") == "cobas-concentrados-fil_a_datos_fundamentales.pdf"
    assert cb.nombre_fichero("Cobas Renta FI", "Única") == "cobas-renta-fi_unica_datos_fundamentales.pdf"
    assert cb.nombre_fichero("Cobas Renta FI", None) == "cobas-renta-fi_datos_fundamentales.pdf"


def test_enlace_priip_con_espacios_y_mayusculas():
    assert cb.es_enlace_kid("PRIIP  pdf ")
    assert cb.es_enlace_kid("priip")
    assert not cb.es_enlace_kid("Folleto completo del fondo  pdf")


# --- parseo de páginas reales -----------------------------------------------------------------

def test_productos_reales_7_fondos_de_inversion(html_real):
    fichas = cb.parsear_productos(html_real("cobas_productos.html"))
    assert len(fichas) == 7 and len(set(fichas)) == 7
    assert all(f.startswith(RAIZ_FICHAS) for f in fichas)  # sin pensiones ni Luxemburgo
    assert FICHA_RENTA in fichas and FICHA_CONCENTRADOS in fichas


def test_productos_excluye_pensiones_luxemburgo_y_repetidos():
    assert cb.parsear_productos(PRODUCTOS) == [FICHA_RENTA, FICHA_CONCENTRADOS]


def test_ficha_con_cuatro_clases(html_real):
    clases = cb.parsear_ficha(html_real("cobas_concentrados.html"), FICHA_CONCENTRADOS)
    assert [c["clase"] for c in clases] == ["A", "B", "C", "D"]
    assert [c["isin"] for c in clases] == ["ES0119166033", "ES0119166025", "ES0119166009", "ES0119166017"]
    assert {c["fondo"] for c in clases} == {"Cobas Concentrados FIL"}
    assert clases[0]["url_pdf"] == PDF_CONCENTRADOS_A
    assert clases[3]["url_pdf"].endswith("/Clase+D/dfi-concentrados.pdf")  # las "+" se dejan tal cual


def test_ficha_de_clase_unica(html_real):
    clases = cb.parsear_ficha(html_real("cobas_renta.html"), FICHA_RENTA)
    assert len(clases) == 1
    assert clases[0]["clase"] == "Única"
    assert clases[0]["isin"] == "ES0119207001"
    assert clases[0]["fondo"] == "Cobas Renta FI"
    assert clases[0]["url_pdf"] == PDF_RENTA


def test_clase_por_la_carpeta_del_pdf_si_falta_el_titulo():
    pagina = """<html><body><h1>Fondo Z</h1>
    <article class="ficha"><div class="value-row"><p class="keys">Código ISIN</p><p class="values">ES0000000001</p></div>
    <a class="download" href="/Clase+B/dfi-z.pdf">PRIIP <span>pdf</span></a></article>
    <article class="ficha"><a class="download" href="/Clase+A/dfi-z.pdf">PRIIP <span>pdf</span></a></article>
    </body></html>"""
    clases = cb.parsear_ficha(pagina, "https://www.cobasam.com/productos/inversion-libre/z/")
    assert [c["clase"] for c in clases] == ["B", "A"]
    assert clases[0]["isin"] == "ES0000000001" and clases[1]["isin"] is None
    assert clases[0]["url_pdf"] == "https://www.cobasam.com/Clase+B/dfi-z.pdf"


def test_ficha_sin_bloques_usa_el_respaldo(capsys):
    pagina = '<html><body><h1>Fondo Y</h1><a href="/dfi-y.pdf">PRIIP pdf</a></body></html>'
    clases = cb.parsear_ficha(pagina, "https://www.cobasam.com/productos/inversion-libre/y/")
    assert clases[0]["url_pdf"] == "https://www.cobasam.com/dfi-y.pdf" and clases[0]["clase"] == "Única"
    assert "respaldo" in capsys.readouterr().out


def test_clase_sin_enlace_priip(html_real):
    pagina = html_real("cobas_renta.html").replace(">PRIIP", ">KIID")
    assert cb.parsear_ficha(pagina, FICHA_RENTA)[0]["url_pdf"] is None


# --- descarga completa con S3 falso -------------------------------------------------------------

def test_descarga_completa(web, s3_falso):
    resumen = cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    esperadas = [f"{CARPETA}/cobas-renta-fi_unica_datos_fundamentales.pdf"] + [
        f"{CARPETA}/cobas-concentrados-fil_{c}_datos_fundamentales.pdf" for c in "abcd"]
    assert resumen["claves"] == esperadas
    assert resumen["fallos"] == []
    assert {k: resumen[k] for k in ("bucket", "prefijo", "fecha")} == \
        {"bucket": "bucket-prueba", "prefijo": "cobas", "fecha": FECHA}
    assert sorted(k for k in s3_falso.objetos if k.endswith(".pdf")) == sorted(esperadas)
    assert resumen["manifiesto"] == f"{CARPETA}/_manifiesto.json"
    assert resumen["manifiesto"] in s3_falso.objetos and resumen["manifiesto"] not in resumen["claves"]


def test_metadatos_de_los_objetos(web, s3_falso):
    cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    obj = s3_falso.objetos[f"{CARPETA}/cobas-concentrados-fil_a_datos_fundamentales.pdf"]
    assert obj["ContentType"] == "application/pdf"
    assert obj["Metadata"]["url-origen"] == PDF_CONCENTRADOS_A
    assert obj["Metadata"]["isin"] == "ES0119166033"
    assert obj["Metadata"]["gestora"] == "cobas"
    assert obj["Metadata"]["sha256"] == hashlib.sha256(obj["Body"]).hexdigest()
    assert obj["Metadata"]["fecha-descarga"].endswith("+00:00")


def test_manifiesto_en_s3(web, s3_falso):
    cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    objeto = s3_falso.objetos[f"{CARPETA}/_manifiesto.json"]
    assert objeto["ContentType"] == "application/json"
    filas = json.loads(objeto["Body"].decode("utf-8"))
    assert [(f["fondo"], f["clase"]) for f in filas][:2] == [("Cobas Renta FI", "Única"),
                                                            ("Cobas Concentrados FIL", "A")]
    assert len(filas) == 5
    for f in filas:
        assert set(f) >= {"fondo", "clase", "isin", "url_origen", "clave_s3", "sha256", "bytes", "fecha_descarga"}
        pdf = s3_falso.objetos[f["clave_s3"]]
        assert f["sha256"] == hashlib.sha256(pdf["Body"]).hexdigest() and f["bytes"] == len(pdf["Body"])


def test_user_agent_honesto_y_robots_primero(web, s3_falso):
    cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    assert web.headers["User-Agent"] == "practica-master-miax/1.0"
    assert web.peticiones[0] == cb.BASE + "/robots.txt"


def test_pdf_con_error_o_que_no_es_pdf_va_a_fallos(web, s3_falso):
    web.paginas[PDF_RENTA] = (404, b"")
    web.paginas[PDF_CONCENTRADOS_A] = (200, b"<html>aviso legal</html>")
    resumen = cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    assert {(f["fondo"], f["detalle"]) for f in resumen["fallos"]} == {
        ("Cobas Renta FI Única", "descarga"), ("Cobas Concentrados FIL A", "no es un PDF")}
    assert len(resumen["claves"]) == 3 and resumen["manifiesto"] in s3_falso.objetos


def test_fallo_de_subida_a_s3(web, s3_falso):
    s3_falso.fallar_en = {f"{CARPETA}/cobas-concentrados-fil_b_datos_fundamentales.pdf"}
    resumen = cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    assert resumen["fallos"] == [{"fondo": "Cobas Concentrados FIL B", "detalle": "subida S3"}]
    assert len(resumen["claves"]) == 4


def test_ficha_que_no_abre_va_a_fallos(web, s3_falso):
    web.paginas[FICHA_RENTA] = (500, b"")
    resumen = cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    assert resumen["fallos"] == [{"fondo": FICHA_RENTA, "detalle": "página"}]
    assert len(resumen["claves"]) == 4


def test_robots_prohibe_los_productos(web, s3_falso):
    web.paginas[cb.BASE + "/robots.txt"] = "User-agent: *\nDisallow: /productos/\n"
    with pytest.raises(alm.ErrorEtapa, match="robots.txt"):
        cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)


def test_tope_de_peticiones(web, s3_falso, monkeypatch):
    monkeypatch.setattr(cb, "MAX_PETICIONES", 5)
    with pytest.raises(alm.ErrorEtapa, match="tope"):
        cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0)
    assert len(web.peticiones) == 5


def test_main_devuelve_0_o_1(web, s3_falso):
    assert cb.main(["--fecha", FECHA, "--delay", "0"]) == 0
    web.paginas[PDF_RENTA] = (404, b"")
    assert cb.main(["--fecha", FECHA, "--delay", "0"]) == 1


# --- modo --solo-listar -------------------------------------------------------------------------

def test_solo_listar_no_usa_s3_ni_descarga_pdf(web, sin_s3, tmp_path, capsys):
    ruta = tmp_path / "salida" / "manifiesto.json"
    codigo = cb.main(["--solo-listar", "--manifiesto-local", str(ruta), "--fecha", FECHA, "--delay", "0"])
    assert codigo == 0
    assert not any(p.endswith(".pdf") for p in web.peticiones)
    filas = json.loads(ruta.read_text(encoding="utf-8"))
    assert [f["url_origen"] for f in filas][:2] == [PDF_RENTA, PDF_CONCENTRADOS_A]
    assert len(filas) == 5
    assert all(f["sha256"] is None and f["bytes"] is None for f in filas)
    assert f"{CARPETA}/cobas-renta-fi_unica_datos_fundamentales.pdf" in capsys.readouterr().out


def test_solo_listar_devuelve_las_claves_previstas(web, sin_s3, tmp_path):
    resumen = cb.descargar_documentos("bucket-prueba", "cobas", FECHA, 0, True, str(tmp_path / "m.json"))
    assert len(resumen["claves"]) == 5 and resumen["manifiesto"] is None and resumen["fallos"] == []
