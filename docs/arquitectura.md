# Arquitectura técnica

## Diseño

Arquitectura serverless basada en procesamiento documental por etapas,
almacenamiento desacoplado y orquestación mediante Step Functions.

| Servicio | Responsabilidad |
|---|---|
| Lambda | Descarga, conversión y extracción |
| S3 | Persistencia de documentos y resultados |
| Bedrock | Extracción mediante IA generativa |
| Step Functions | Orquestación y control de errores |
| ECR | Registro de imágenes Docker |
| EventBridge | Programación periódica |
| CloudWatch | Registros de ejecución |
| IAM | Identidad y permisos |
| Terraform | Gestión declarativa de infraestructura |
| GitHub Actions | Construcción y despliegue |

## Organización de S3

    download/<gestora>/<AAAAMMDD>/
    markdown/<gestora>/<AAAAMMDD>/
    extraction/<gestora>/<AAAAMMDD>/

La fecha de captura se mantiene separada de la fecha de elaboración del KID.
Los PDF originales se conservan para facilitar la auditoría documental.

## Orquestación

Step Functions utiliza Amazon States Language y JSONata.

- Selección del modo de entrada.
- Descarga y selección de documentos KID.
- Conversión paralela mediante Map, con concurrencia máxima de 2.
- Agregación de resultados.
- Extracción estructurada.
- Validación de fallos entre etapas.

Los errores de servicios Lambda admiten reintentos controlados.
Los fallos documentales impiden avanzar a la siguiente etapa.

## Configuración de Lambda

| Etapa | Memoria | Timeout |
|---|---:|---:|
| Descarga | 256 MB | 300 s |
| Markdown | 3008 MB | 900 s |
| Extracción | 512 MB | 900 s |

Las tres funciones utilizan imágenes Docker x86_64.

## Extracción mediante IA

Modelo: global.moonshotai.kimi-k3.1.

La extracción utiliza ChatBedrockConverse y Structured Output
mediante un esquema Pydantic y el método json_schema.

Cada campo informado incorpora una evidencia textual.
No se utiliza exclusivamente prompting para imponer el formato JSON.

## Idempotencia

Las etapas Markdown y extracción comprueban si existe su resultado en S3.
Si existe, lo reutilizan evitando procesamiento redundante.

La sobrescritura puede solicitarse explícitamente mediante ejecución directa.
Step Functions mantiene la sobrescritura deshabilitada.

Limitación: no se comprueba automáticamente si el contenido original
ha cambiado dentro de una misma fecha de captura.

## Seguridad

- Bloqueo de acceso público en S3.
- Cifrado de almacenamiento.
- Roles IAM diferenciados por etapa.
- Permisos S3 limitados a los prefijos necesarios.
- Autenticación de GitHub Actions mediante OIDC.
- Ausencia de credenciales AWS permanentes en el repositorio.

## Extensiones pendientes en v0.3.0

Integración de Azvalor, almacenamiento analítico en Parquet,
Glue Data Catalog, Athena y visualización mediante Streamlit.
