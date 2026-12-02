# Línea base de la tesis aprobada (2026-12-01)

**Documento:** copia aprobada para depósito, versión `(1)`.
**SHA-256:** `78b966623283a570e11d359a9547b70333e9cf0b741e0d494bfd7b7cb047b1fb`.
**Motor:** `origin/master`, `7b41c17`.
**Alcance:** mediciones estructurales sobre una copia aislada. Este documento no
copia nombres, ORCID, correo ni el nombre del archivo. El original queda en
`recursos/` y no se versiona.

Esta línea base es la evidencia de aceptación para las decisiones de
[`DECISIONES_REGLAS_ENTREGA_UNT.md`](DECISIONES_REGLAS_ENTREGA_UNT.md). El
detalle de los hallazgos está en
[`HANDOVER_REGLAS_ENTREGA_UNT.md`](HANDOVER_REGLAS_ENTREGA_UNT.md).

## Resultado del motor

| Métrica | Valor |
|---|---:|
| Semáforo | verde |
| Reglas del catálogo | 56 |
| Reglas evaluadas | 44 |
| Reglas no aplicables | 12 |
| Errores | 0 |
| Avisos | 6 |

Los seis avisos:

| Regla | Medición |
|---|---|
| `caratula_titulo_trabajo_tamano` | 13 de 13 valores a 13 pt; el manual pide 14 pt |
| `caratula_optar_grado_tamano` | 9 de 9 valores a 12 pt; el manual pide 13 pt |
| `caratula_logotipo_tamano` | logo de 6.56 × 4.21 cm; rango esperado 6.73 × 4.84 ± 0.10 cm |
| `sangria_parrafo` | 4 de 144 valores fuera de 1.27 cm: dos a 1.00 cm y dos a 0.50 cm, en las páginas 53 y 54 |
| `folio_caratula` | la primera sección no declara `titlePg` y su pie `default` imprime `PAGE`, así que la carátula muestra número |
| `anexos_minimos_cuantitativo` | 5 de 9 títulos reconocidos por texto; faltan reporte de similitud, carta de autorización institucional, declaración jurada y carta de autorización de publicación |

## Mediciones estructurales

### Márgenes

Las secciones que rigen el cuerpo usan `top`, `right` y `bottom` de 1418 twips,
y `left` de 1701 twips. El valor exacto de 2.5 cm es 1417.32 twips y el de
3.0 cm es 1700.79. Los dos enteros guardados son cuantizaciones válidas.

### Carátula

El título usa 13 pt y la línea «para optar» usa 12 pt. Las cinco plantillas
oficiales usan los mismos tamaños. El manual pide 14 pt y 13 pt.

El logo mide 6.56 × 4.21 cm. La regla espera 6.73 × 4.84 cm con tolerancia de
0.10 cm.

### Fuente

La regla de RN-15 evalúa 2863 runs con texto de la carátula, los
preliminares, el cuerpo, las referencias y los anexos. Todos pasan la
comprobación de Times New Roman. La tesis conserva el semáforo verde
con 0 errores y 6 avisos. Las cinco plantillas también pasan la regla.

Las únicas excepciones están dentro de tablas del anexo de base de datos:
1702 runs en Arial 8 pt y 214 en Calibri 11 pt. Son datos tabulados, no prosa.

### Folio de carátula

La primera sección no declara `titlePg`. Su pie `default` contiene un campo
`PAGE`. La marca `titlePg` aparece recién en la segunda sección. Por eso la
carátula imprime un número aunque el manual pide contarla sin mostrarla.

### Índice

| Medición | Valor |
|---|---:|
| Entradas del índice | 48 |
| Entradas sin número de página | 0 |
| Rango romano | 2 a 12 |
| Rango arábigo | 13 a 115 |
| Primera arábiga = última romana + 1 | sí |
| Orden no decreciente | sí |
| Última página física | 180 |

Las entradas no cubren todas las páginas: el índice omite páginas sin entrada.
La continuidad que importa es la transición entre sistemas de numeración.

La regla `numeracion_secuencia_paginas` (RN-08) aplica estas mediciones y la
tesis aprobada la pasa: las 48 entradas imprimen página, el orden no
decreciente y la primera arábiga (13) es la última romana (12) más uno.

Las cinco plantillas oficiales guardan el índice dentro de un `w:sdt`.
La regla evalúa las 46 entradas de cada plantilla. Todas cumplen la
secuencia, con romanos de ii a ix y arábigos de 10 a 24. La regla de
correspondencia señala la entrada «Específicos», cuyo título en el
manuscrito incluye una indicación para el asesor.

Las plantillas conservan sus 2 o 4 errores. Cada una tiene 10 avisos
y 41 reglas evaluadas. La tesis aprobada pasa las cinco reglas del índice.

## Detección del tipo de documento

El detector de producción clasifica las cinco plantillas oficiales y la tesis
aprobada como `tinv_cuantitativo` (6 de 6). La evidencia que encuentra es
`VARIABLE` e `INSTRUMENTO`.

La firma del informe usa `SITUACIÓN PROBLEMATIZADA`. El manual no usa esa
forma: `SITUACIÓN PROBLEMÁTICA` aparece 23 veces y `SITUACIÓN PROBLEMATIZADA`
aparece 0 veces.

Con una copia local del YAML que corrige la forma, los seis documentos se
clasifican como `informe_cuantitativo`. La evidencia es `SITUACIÓN
PROBLEMÁTICA` y `OPERACIONALIZACIÓN DE LAS VARIABLES`.

La tesis aprobada tiene Hipótesis, Discusión y Recomendaciones. Esas secciones
pertenecen al esquema del informe y no al del Trabajo de Investigación. La
estructura confirma la clasificación corregida.

La corrección no está en producción. Antes de aplicarla hay que rediseñar la
firma cualitativa, porque `SITUACIÓN PROBLEMÁTICA` también es una sección del
Trabajo de Investigación cualitativo.

## Reproducción

La copia se valida con el catálogo de producción:

```bash
uvicorn validator.api:app --reload --no-proxy-headers
curl -X POST "http://localhost:8000/validar" -F "archivo=@ruta/a/la/copia.docx"
```

Las mutaciones de esta línea base se ejecutan sobre copias temporales. No se
modifica el original.
