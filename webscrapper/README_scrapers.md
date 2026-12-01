# Etapa 1: descarga de KID (Bestinver, Azvalor y Cobas)

Cada gestora tiene su script. El handler Lambda (`app.py`) elige el script por `prefijo`.

| Gestora | Script | Qué descarga |
|---|---|---|
| `bestinver` | `descargar_kids_bestinver.py` | Datos fundamentales y ficha del fondo |
| `azvalor` | `descargar_kids_azvalor.py` | 13 KID (fondos, SICAV, planes de pensiones y clases de Luxemburgo) |
| `cobas` | `descargar_kids_cobas.py` | 22 KID, uno por clase (A, B, C, D; `unica` si solo hay una) |

## Evento de la Lambda
```json
{"bucket": "<bucket>", "prefijo": "azvalor", "fecha": "AAAAMMDD", "delay": 1.0}
```
Con EventBridge Scheduler: `{"time": "<aws.scheduler.scheduled-time>", "prefijo": "cobas", "bucket": "<bucket>"}`. Un `prefijo` distinto de los tres lanza `ErrorEtapa`.

## Salida
- `download/<gestora>/<AAAAMMDD>/<slug>[_<clase>]_datos_fundamentales.pdf`
- Azvalor y Cobas guardan además `_manifiesto.json` en la misma carpeta, con `clave_s3, sha256, url_origen, fecha_descarga` de cada PDF. Los metadatos del objeto en S3 incluyen `url-origen`, `fecha-descarga` y `sha256`.
- Devuelve `{"bucket","prefijo","fecha","carpeta","claves","fallos"}` (Azvalor y Cobas añaden `manifiesto`); es el evento de entrada de la etapa Markdown.

## Uso desde la línea de comandos
```powershell
python webscrapper/descargar_kids_azvalor.py --bucket <bucket> --fecha 20261201
python webscrapper/descargar_kids_cobas.py --solo-listar     # no usa S3 ni descarga PDF; escribe manifiesto_cobas.json
```
Necesita credenciales de AWS en el entorno (salvo con `--solo-listar`).

## Cómo se comportan
- Respetan `robots.txt` y esperan `--delay` segundos entre peticiones (1 s por defecto).
- Comprueban que lo descargado empieza por `%PDF`; si no, lo registran en `fallos` y siguen con el resto.
- Un fallo en un fondo no detiene a los demás.
- Un fondo sin KID (por ejemplo Azvalor Global Value Empleo) se salta y no cuenta como fallo.

## Límites conocidos
- Cinco KID de Azvalor Luxemburgo son «Print To PDF» y no tienen texto: la conversión a Markdown necesita OCR.
- Las URL de los KID salen de las webs oficiales el día de la descarga: si una gestora cambia su web, hay que revisar el scraper.

## Pruebas
```powershell
python -m pytest webscrapper/tests -q
```
Sin red ni AWS: usan páginas guardadas en `tests/fixtures/` y un S3 simulado.
