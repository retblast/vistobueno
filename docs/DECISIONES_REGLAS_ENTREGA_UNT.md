# Decisiones de las reglas de entrega UNT

Fecha: 2026-12-01. Base: `origin/master`, `7b41c17`. Este documento registra
las decisiones de política que no se deducen del manual ni del código. Acompaña
a [`HANDOVER_REGLAS_ENTREGA_UNT.md`](HANDOVER_REGLAS_ENTREGA_UNT.md) y a
[`BASELINE_TESIS_APROBADA_2026.md`](BASELINE_TESIS_APROBADA_2026.md).

## Criterio de aceptación

La tesis aprobada por la biblioteca es práctica aceptada. El modo normal acepta
esa práctica y mantiene el semáforo como compuerta del depósito. El modo
estricto aplica el manual literal, explica cada diferencia y no habilita el
depósito.

Una decisión puede quedar en estado `decidido` sin estar implementada. El
handover indica el estado de cada RN.

## RN-01 · Folio de carátula

**Decisión:** aceptar la portada numerada como práctica institucional y
reportarla como aviso. El manual pide contar la carátula sin mostrar el número.

**Implementación:** resolver el pie efectivo de la primera sección. Si la
sección declara `titlePg`, el pie efectivo es `first`; si no, es `default`. Un
campo `PAGE` en el pie efectivo imprime un número. La marca `titlePg` de una
sección posterior no satisface la condición.

**Evidencia:** la primera sección de la tesis aprobada no declara `titlePg` y su
pie `default` contiene `PAGE`. La marca aparece en la segunda sección.

**Severidad:** `warning`. La tesis aprobada sigue verde.

**Estado:** implementado. Nueva regla `folio_caratula` (severidad `warning`) en `reglas_unt.yaml`, analizador `pie_efectivo` en `validator/analizadores.py`, registrado en `validator/compilador.py` y `validator/dsl_check.py`. La tesis aprobada sigue verde porque el aviso no bloquea.

## RN-04 · Márgenes

**Decisión:** comparar contra el valor exacto en twips con una tolerancia de
1 twip. Aceptar 1417 y 1418 para 2.5 cm, y 1700 y 1701 para 3.0 cm.

**Motivo:** 2.5 cm son 1417.32 twips y 3.0 cm son 1700.79. Word guarda el entero
más próximo o el truncado. La diferencia no es un desvío de formato.

**Implementación:** `tolerancia: 1` en las cuatro reglas de margen. El detalle
muestra la tolerancia en twips cuando en centímetros redondearía a `0.00 cm`.

**Aceptación:** 1417, 1418, 1700 y 1701 pasan. 1416, 1419, 1699 y 1702 fallan
por quedar a más de 1 twip del valor exacto. 567 twips falla como desvío
visible de 1.00 cm. Ver `tests/test_rn04_diagnostico_margen.py`.

**Estado:** implementado en el PR #138, pendiente de integración.

## RN-05 · Palabras clave duplicadas

**Decisión:** contar términos distintos después de normalizar mayúsculas,
minúsculas y tildes. Tres copias de un término no satisfacen el mínimo de tres.

**Política de etiquetas:** se aceptan `Palabras clave` y `Keywords` en cada
sección. El intercambio de etiquetas entre Resumen y Abstract no invalida el
conteo por sección.

**Límite:** la comprobación contra tesauros requiere un catálogo validado o
revisión humana. No se automatiza.

**Estado:** decidido. Implementación pendiente.

## RN-08 · Índice

**Decisión:** agregar una regla `warning` de números de página con tres
invariantes:

1. Cada entrada que imprime página usa un romano minúsculo o un arábigo.
2. El orden no es decreciente y no vuelve a romanos después de un arábigo.
3. La primera arábiga es la última romana más uno.

Si ninguna entrada imprime página, la regla no aplica. Si solo algunas
imprimen, la regla falla.

**Alcance:** una página incorrecta en la última entrada no se detecta desde el
texto. La comprobación final del folio se hace en Word después de actualizar
campos.

**Títulos del índice:** `indice_subdivisiones` exige entradas con estilo de
título en la región de preliminares. Una mención en prosa no satisface la
regla.

**Estado:** secuencia integrada en el PR #140. El seguimiento añade títulos
exactos en preliminares y lee las entradas dentro de un índice automático
de Word. La tesis aprobada pasa con 48 entradas. Las cinco plantillas
pasan la secuencia con 46 entradas cada una. La verificación de cada
folio contra la página final se hace en Word.

## RN-13 · Anexos

**Decisión:** distinguir el título de un anexo de una mención en prosa. Los
archivos externos no se evalúan en el DOCX: quedan en el checklist del
operador. El reporte informa títulos reconocidos, faltantes y candidatos
escaneados.

**Severidad:** `warning`. La autenticidad, la firma y el porcentaje del reporte
de similitud son controles humanos.

**Estado:** decidido. Implementación pendiente.

## RN-15 · Fuente del documento

**Decisión:** Times New Roman rige toda la prosa del manuscrito: carátula,
preliminares, cuerpo, referencias y prosa de anexos. El contenido de tablas
queda fuera del control tipográfico.

**Evidencia:** la medición de la tesis aprobada no encuentra prosa con otra
fuente. Las únicas excepciones están dentro de tablas del anexo de base de
datos: Arial 8 pt y Calibri 11 pt. Un run Arial insertado en Dedicatoria falla
en la página 3 y uno insertado en Referencias falla en la página 78.

**Implementación:** `fuente_principal` conserva la severidad `error` y
evalúa los runs con texto en el contexto `manuscrito`. Este contexto incluye
listas y excluye tablas, títulos de sección, captions y entradas del índice.
La tesis aprobada sigue verde. Las cinco plantillas pasan la regla de fuente.

**Estado:** implementado. La excepción de tablas queda registrada para
ratificación de biblioteca.

## Detección del tipo de documento

**Decisión:** diferir la corrección a un lote futuro. El lote incluye:

1. Corregir `SITUACIÓN PROBLEMATIZADA` por `SITUACIÓN PROBLEMÁTICA`.
2. Rediseñar la firma del informe cualitativo antes de aplicar la corrección.
3. Agregar un selector manual de tipo como respaldo.
4. Mantener un aviso de estructura sin cargar para los informes. No promover
   todavía una gramática tolerante del informe.

**Precedencia del selector:** operador, luego Anexo 10, luego firmas. La
inferencia se publica junto al tipo declarado.

**Evidencia:** el detector actual clasifica las cinco plantillas oficiales y la
tesis aprobada como `tinv_cuantitativo`. Con la forma corregida, los seis
documentos se clasifican como `informe_cuantitativo`. La firma cualitativa
puede absorber documentos del Trabajo de Investigación, así que no se aplica
sola.

**Estado:** diferido.

## Modo estricto

**Decisión de política:** el conjunto estricto tiene cuatro reglas:
`caratula_titulo_trabajo_tamano`, `caratula_optar_grado_tamano`,
`caratula_logotipo_tamano` y `sangria_parrafo`. El modo normal acepta 13 pt en
el título y 12 pt en la línea de grado, porque la plantilla oficial y los
documentos aprobados los usan. El modo estricto aplica 14 pt y 13 pt del manual
y explica la diferencia.

**Compuerta:** el semáforo normal sigue habilitando el depósito. El modo
estricto no lo habilita. La ficha de depósito se oculta cuando el reporte
mostrado está en rojo estricto y vuelve al modo normal.

**Forma de la respuesta:** pendiente de ratificación. La recomendación es un
bloque `estricto` en la misma respuesta de `POST /validar`, con semáforo,
resumen, resultados y explicación por regla.

**Estado:** política decidida. Forma de respuesta pendiente.

## Hallazgos sin decisión

Los siguientes hallazgos del handover siguen abiertos y no tienen decisión de
política en este documento: RN-06, RN-09, RN-10, RN-11, RN-12 y RN-14. La
biblioteca debe ratificar RN-11 a RN-14 antes de anunciar cobertura completa.
