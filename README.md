# Pipeline de datos de fondos de inversión

**XIV Máster en Inteligencia Artificial y Computación Cuántica — Instituto BME**

Taller de Puesta en Producción | Diciembre 2026

## 1. Objetivo

Automatizar la adquisición, extracción, almacenamiento y consulta de
información financiera contenida en los documentos de datos fundamentales
(KID) de fondos de inversión mediante una arquitectura serverless en AWS.

El sistema utiliza modelos generativos con salida estructurada y evidencias
documentales verificables.

## 2. Arquitectura

```mermaid
flowchart TD
    A[Bestinver] --> B[Lambda Scraper]
    B --> C[(S3 - PDF)]
    C --> D[Lambda PDF a Markdown]
    D --> E[(S3 - Markdown)]
    E --> F[Lambda Extraccion]
    G[Amazon Bedrock] <--> F
    F --> H[(S3 - JSON)]
    H --> I[Data Quality]
    H -.-> J[Parquet / Glue / Athena]
    J -.-> K[Streamlit]

    L[Step Functions] -.-> B
    L -.-> D
    L -.-> F
    M[EventBridge Scheduler] -.-> L
    N[GitHub Actions + Terraform] -.-> L
```

Las conexiones hacia Parquet, Athena y Streamlit representan
componentes pendientes de integración en v0.3.0.
Data Quality se ejecuta de forma independiente.

## 3. Stack tecnológico

| Componente | Tecnología |
|---|---|
| Lenguaje | Python |
| Adquisición documental | Web scraping |
| Procesamiento documental | PDF, OCR y Markdown |
| Extracción IA | Amazon Bedrock y Structured Output |
| Validación de esquema | Pydantic |
| Almacenamiento | Amazon S3 |
| Orquestación | AWS Step Functions y JSONata |
| Computación | AWS Lambda |
| Contenedores | Docker y Amazon ECR |
| Automatización | EventBridge Scheduler |
| Infraestructura como código | Terraform |
| CI/CD | GitHub Actions y OIDC |
| Monitorización | Amazon CloudWatch |

## 4. Información extraída

Cada KID genera un registro estructurado con diez campos:

- ISIN.
- Nombre del producto y clase.
- Gestora.
- Fecha del documento.
- Indicador sintético de riesgo (SRI).
- Periodo de mantenimiento recomendado.
- Gastos corrientes.
- Costes de entrada y salida.

Los campos informados incluyen evidencias textuales.
Los datos ausentes se representan mediante null.

Las comisiones condicionadas temporalmente requieren interpretación
de su evidencia y no deben considerarse automáticamente vigentes.

## 5. Principales mejoras

- Scraper robusto y validación de integridad documental.
- Extracción estructurada mediante esquema JSON.
- Validación determinista de ISIN, rangos y evidencias.
- Idempotencia en las etapas Markdown y JSON.
- Procesamiento paralelo de documentos.
- Tres modos de ejecución y control explícito de fallos.
- Construcción selectiva de imágenes Docker.
- Autenticación de CI/CD mediante OIDC, sin claves AWS permanentes.
- Almacenamiento documental privado en S3.

## 6. Resultados

Validación realizada sobre Bestinver los días 27 y 30 de noviembre de 2026.

| Indicador | Resultado |
|---|---:|
| PDF por captura | 37 |
| KID por captura | 22 |
| Extracciones totales evaluadas | 44 |
| Campos evaluados | 440 |
| Campos informados | 412 |
| Evidencias verificadas | 412/412 |
| Documentos con errores detectados | 0 |
| ISIN válidos y únicos por captura | 22/22 |
| Pruebas unitarias | 6/6 |
| Pruebas funcionales AWS | 7/7 |
| Coincidencia exacta entre extracciones | 219/220 |
| Coincidencia ignorando capitalización | 220/220 |
| Coincidencia de campos numéricos | 110/110 |

El pipeline completo procesó 22 KID desde cero en 503,096 segundos.

Una ejecución posterior desde PDF con resultados existentes reutilizó
22 documentos en 3,572 segundos, sin nuevas inferencias.

## 7. Instalación local

Requisitos: Python, Git, AWS CLI y acceso autorizado a AWS.
Docker y Terraform son necesarios para tareas de infraestructura.

```powershell
git clone https://github.com/rodovilllapa210/pipeline-fondos-miax.git
cd pipeline-fondos-miax
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Consultar la configuración de AWS y las instrucciones de despliegue
antes de ejecutar operaciones contra la nube.

### Pruebas unitarias

```powershell
python -m unittest discover -s tests -v
```

## 8. Ejecución

Step Functions admite tres modos:

| Modo | Descripción |
|---|---|
| completo | Descarga, conversión y extracción |
| desde_pdf | Conversión y extracción desde PDF existentes |
| desde_markdown | Extracción desde Markdown existentes |

La infraestructura está desplegada en eu-west-3 (París).
El Scheduler permanece deshabilitado para controlar el consumo.

## 9. Documentación técnica

- [Arquitectura](docs/arquitectura.md)
- [Despliegue y operación](docs/despliegue-operacion.md)
- [Validación y resultados](docs/validacion.md)

## 10. Estado del proyecto

Versión validada: v0.3.0.

Pendiente de integración:

- Segunda gestora: Azvalor.
- Persistencia Parquet y consultas Athena.
- Dashboard Streamlit y URL pública.

## 11. Limitaciones

- La validación textual no garantiza exactitud semántica absoluta.
- El análisis de estabilidad comprende dos capturas de 22 KID.
- La idempotencia se basa en la existencia de resultados.
- Data Quality todavía no está integrado en Step Functions.
- Las comisiones condicionadas requieren interpretación temporal.

## 12. Referencias y autoría

Proyecto académico desarrollado en el XIV Máster MIA-X del Instituto BME.

Repositorio base:
https://github.com/Ardark27/pipeline-fondos

Material docente:
https://github.com/Ardark27/miax-cloud

Repositorio del equipo:
https://github.com/rodovilllapa210/pipeline-fondos-miax
