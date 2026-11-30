# Validación y resultados

## Metodología Data Quality

El script utils/validar_extracciones.py realiza una evaluación
determinista e independiente del modelo generativo.

Controles implementados:

- Integridad y lectura de documentos.
- Validación de ISIN mediante algoritmo Luhn.
- Detección de duplicados.
- Tipos y rangos de valores.
- Tratamiento de campos nulos.
- Correspondencia textual de evidencias.
- Normalización Unicode, HTML y espacios.
- Advertencias sobre costes condicionados.

Ejecución local:

```powershell
python utils/validar_extracciones.py --json-dir RUTA_JSON --markdown-dir RUTA_MD --salida informe.json
```

## Resultados Data Quality

| Indicador | 27/11/2026 | 30/11/2026 |
|---|---:|---:|
| PDF | 37 | 37 |
| KID | 22 | 22 |
| Extracciones | 22 | 22 |
| Documentos con errores detectados | 0 | 0 |
| Documentos con advertencias | 3 | 3 |
| ISIN válidos y únicos | 22 | 22 |
| Campos evaluados | 220 | 220 |
| Campos informados | 206 | 206 |
| Campos nulos | 14 | 14 |
| Evidencias verificadas | 206 | 206 |
| Evidencias recuperadas por normalización | 1 | 2 |
| Costes condicionados | 6 | 6 |

Los valores nulos corresponden exclusivamente al nombre de la clase.

Los costes condicionados no deben interpretarse como comisiones
incondicionales vigentes. En Bonos Institucional III, el periodo
documentado había vencido en la fecha de ambas capturas.

## Pruebas unitarias

Seis pruebas superadas:

- Reutilización de JSON existente.
- Extracción de JSON nuevo.
- Sobrescritura explícita.
- Markdown inexistente.
- Error de Bedrock.
- Reutilización de la instancia del modelo.

## Pruebas funcionales AWS

| Prueba | Escenario | Resultado |
|---|---|---|
| P1 | Modo inválido | OK: fallo controlado |
| P2 | Entrada incompleta | OK: fallo controlado |
| P3 | Markdown existente | OK |
| P4 | PDF existente | OK |
| P5 | Reutilización de 22 KID | OK |
| P6 | Markdown inexistente | OK: fallo controlado |
| P7 | Pipeline completo desde cero | OK |

Resultado: 7/7 escenarios superados.

## Rendimiento

| Ejecución | Documentos | Duración |
|---|---:|---:|
| Pipeline completo P7 | 22 KID | 503,096 s |
| Reutilización desde PDF P5 | 22 KID | 3,572 s |

P7 generó 22 nuevas extracciones sin fallos.
P5 reutilizó 22 resultados sin nuevas inferencias.

La reducción de tiempo observada fue del 99,29 %.
Los recorridos no son equivalentes, por lo que la comparación
no constituye un benchmark controlado.

## Estabilidad de las extracciones

Se compararon dos capturas independientes de los mismos 22 KID.

Los 22 pares de Markdown presentaron hashes SHA-256 idénticos.

| Indicador | Resultado |
|---|---:|
| Coincidencia exacta de campos | 219/220 (99,55 %) |
| Coincidencia ignorando capitalización | 220/220 (100 %) |
| Coincidencia de valores numéricos | 110/110 (100 %) |
| Valores nulos coincidentes | 14/14 |
| Coincidencia exacta de evidencias | 202/206 (98,06 %) |
| Documentos con campos idénticos | 21/22 |

La única discrepancia de valores fue CLASE B frente a Clase B.

Las cuatro diferencias entre evidencias correspondieron a la selección
de fragmentos distintos del mismo texto, sin modificar el valor extraído.

Todas las evidencias superaron los controles textuales de Data Quality.

## Limitaciones

La evaluación demuestra consistencia observada y trazabilidad textual,
pero no certifica exactitud semántica absoluta.

No se dispone de un ground truth humano exhaustivo.
La muestra comprende dos capturas y una gestora.

Data Quality se ejecuta de forma independiente de Step Functions.
