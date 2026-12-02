# Handoff de reglas para la entrega a la UNT

**Base examinada:** `origin/master`, `7b41c17`. Revisión de estado: 2026-12-01. Esta revisión complementa el [handoff de auditoría](HANDOVER_AUDITORIA_2026-10-26.md) y el [kit del operador](PILOTO_OPERADOR.md). Los IDs RN identifican hallazgos de esta revisión. Los IDs NM y REQ conservan su significado original. Las decisiones de política están en [`DECISIONES_REGLAS_ENTREGA_UNT.md`](DECISIONES_REGLAS_ENTREGA_UNT.md) y las mediciones en [`BASELINE_TESIS_APROBADA_2026.md`](BASELINE_TESIS_APROBADA_2026.md).

**Conclusión:** el motor distingue las dos versiones probadas de una tesis cuantitativa. El resultado verde significa que pasaron los controles bloqueantes que el motor evaluó. Hay defectos reproducidos de selección, redondeo y conteo que afectan ese resultado. La validación académica y la comprobación de material externo corresponden al encargado.

**Revisión adversarial.** Las mutaciones demuestran el comportamiento del sistema sobre entradas concretas. La regla de márgenes aplicaba la igualdad exacta que declaraba el YAML; ahora compara contra el valor exacto con una tolerancia de 1 twip. La prueba del índice demuestra un límite de cobertura: las dos reglas se comprometen a comprobar títulos y jerarquía. En fuentes, la regla se limita al cuerpo; la extensión a preliminares, referencias y prosa de anexos está decidida y pendiente de implementación. La publicación del ORCID es la segunda etapa del contrato ya documentado. La selección de pies se confirmó en el XML y sigue pendiente la verificación visual en Word.

| Control de contraste | Resultado |
|---|---|
| Negrita en el primer autor, negrita en el segundo, mayúsculas en el segundo | La regla falla en los tres casos desde el PR #134. La decisión normativa sobre mayúsculas sigue en RN-11. |
| Línea de investigación dividida dentro de una palabra, sin alterar espacios, texto ni formato | La regla falla y el documento queda rojo. |
| Margen superior de 1418, 1417 y 567 twips | Pasan 1418 y 1417. Falla 567 con «1.00 cm». La tolerancia es de 1 twip. |
| Dos términos distintos frente a tres copias de uno | Fallan dos términos y pasan las tres copias. El manual da el intervalo. La política de normalización de duplicados y las etiquetas por idioma requieren criterios explícitos. |
| 19 referencias frente a 30 copias de una | Con 19 falla la regla como aviso. Con 30 copias pasa. Los dos documentos quedan verdes. |
| Eliminar el título de similitud frente a sustituirlo por una mención negativa | Al eliminarlo aparece un aviso. Con la mención negativa el aviso desaparece. |

## Fuentes y método

- Manual local, tercera versión revisada del 11 de julio de 2025. Se consultaron los párrafos del DOCX original para formato, carátula, numeración, índices, resumen, referencias y anexos. Las referencias pN siguen el índice de párrafos directos desde cero de la [auditoría normativa](AUDITORIA_NORMATIVA_2026-11-12.md).
- RCU-220 y RCU-274 de 2022. Se usaron las copias locales y sus extractos para distinguir el catálogo de líneas, los esquemas por modalidad y el ejemplo de artículo. La vigencia de las resoluciones y la precedencia de modificaciones posteriores deben ser confirmadas por la UNT.
- Cinco plantillas oficiales por programa, dos versiones de una tesis, Modelo B y registro local. Modelo B y registro son fuentes para papeleo. La evidencia de formato proviene del manual y las plantillas.
- Ejecución de `POST /validar` con el catálogo de producción en una copia aislada de master. Se usó el límite fijo por cantidad para completar el lote. Las mutaciones se ejecutaron sobre copias temporales de la tesis aprobada y sobre el factory. Las tesis y sus datos personales quedan fuera del repositorio.
- **La revisión excluye el render de LibreOffice como evidencia de conformidad.** La evidencia de foliación de este documento se limita a relaciones y campos OOXML. La vista final del documento se comprueba en Word.

| Caso | HTTP | Semáforo | Evaluadas / catálogo | Errores | Avisos |
|---|---:|---|---:|---:|---:|
| Tesis aprobada, copia con `(1)` | 200 | Verde | 42 / 54 | 0 | 5 |
| Versión anterior | 200 | Rojo | 42 / 54 | 4 | 5 |
| Plantilla de Educación Inicial | 200 | Rojo | 40 / 54 | 2 | 9 |
| Otras cuatro plantillas cuantitativas | 200 cada una | Rojo | 40 / 54 | 4 cada una | 9 cada una |

La versión anterior falló tamaño de cuerpo, interlineado, alineación y estructura cuantitativa. La aprobada avisó título a 13 pt en vez de 14, línea de grado a 12 pt en vez de 13, logo de 6.56 × 4.21 cm en vez de 6.73 × 4.84 cm, cuatro sangrías fuera de tolerancia y cuatro anexos sin reconocimiento por texto. Las cinco plantillas fallaron por título de relleno y palabras clave. Cuatro también fallaron las dos reglas de facultad y escuela.

## Int3 · Defectos confirmados del motor

| ID | Evidencia | Criterio de cierre | Estado |
|---|---|---|---|
| RN-01 · P1 · Folio de carátula | En la tesis aprobada, el primer `sectPr` carece de `titlePg` y su pie predeterminado referencia un campo `PAGE`. El `titlePg` activo aparece en un `sectPr` posterior. La regla da por satisfecha la condición al encontrar esa marca posterior. Una prueba existente fija ese pase como resultado esperado. El manual p139 y p184 pide contar la carátula sin mostrar número. [Regla](../reglas_unt.yaml) · [Regresión actual](../tests/test_m12a_numeracion.py) | Resolver sección inicial y pie efectivo, incluidos variantes primera/par, referencias heredadas y el campo `PAGE`. Probar pie con campo, pie vacío, cambio en sección posterior y carátula sin sección propia. Confirmar el aspecto final de la tesis en Word. | decidido |
| RN-02 · P1 · Solo se controla el primer autor | En una copia de la tesis verde, el segundo autor se puso en negrita y todo en mayúsculas. Se mantuvieron el verde y sus cinco avisos. `caratula_autores_mayusculas_sin_negrita` selecciona el primer párrafo después de la etiqueta. La regla de tamaño y la captura ya recorren más de un párrafo. [Reglas](../reglas_unt.yaml) | Reusar una delimitación coherente del bloque y comprobar autor 1 y 2 de manera independiente. Comprobar capitalización del nombre completo y negrita por run; conservar la separación del ORCID. Aplicar la política acordada en RN-11. | cerrado — PR #134 |
| RN-03 · P1 · Una línea válida cambia a rojo al partir un run | En la tesis aprobada se dividió el texto de la línea de investigación en dos runs con el mismo formato y los mismos caracteres. Solo falló `caratula_linea_investigacion`: comparó los dos fragmentos por separado con el catálogo. RCU-220 valida el nombre de la línea como unidad. [Regla](../reglas_unt.yaml) | Unir el texto de los runs del valor, buscarlo en la carátula y cotejar la línea completa con el catálogo. Probar texto idéntico partido, una línea no autorizada y una línea válida fuera de la carátula. Conservar el control tipográfico por separado. | cerrado — PR #134 |
| RN-04 · P1 · Márgenes correctos a la precisión del informe producen rojo | En el factory verde se cambiaron los márgenes superior, inferior y derecho a 1417 twips. Las tres reglas bloquearon con «2.50 cm; esperado 2.50 cm». 2.5 cm son aproximadamente 1417.32 twips. El YAML solo acepta 1418. Cambiar el izquierdo de la sección evaluada a 567 twips sí se detectó correctamente. [Reglas](../reglas_unt.yaml) | Aceptar la cuantización acordada para 2.5 cm, cubrir 1417 y 1418 y rechazar desvíos significativos. Alinear unidad, tolerancia y precisión que muestra el reporte. | cerrado — commit `956f368`, PR #138 |
| RN-05 · P2 · El mínimo de palabras clave cuenta duplicados | El factory pasó `palabras_clave_minimo` al repetir la misma palabra tres veces en el Resumen. En la tesis real también pasó la comprobación al intercambiar las etiquetas «Keywords» y «Palabras clave» entre las dos secciones. El código suma entradas separadas por coma o punto y coma. El manual p201 pide de tres a cinco términos y referencia tesauros. [Analizador](../validator/analizadores.py) | Contar términos distintos tras normalización, probar 2/3/5/6 y duplicados. Mantener una política explícita para etiquetas alternativas. La comprobación del tesauro requiere un catálogo validado o revisión humana. | decidido |
| RN-06 · P2 · El mínimo de referencias admite copias idénticas | En el factory se reemplazaron 30 entradas por 30 copias de una misma entrada autor-año. `referencias_minimo_cuantitativo` siguió pasando. El patrón cuenta entradas de texto y el manual p271 habla de fuentes. [Analizador](../validator/analizadores.py) | Contar fuentes distintas con un criterio documentado, probar una duplicación exacta y preservar obras diferentes del mismo autor y año. Mantener por separado APA, sangría francesa y correspondencia cita–referencia. | abierto |
| RN-07 · P2 · La mención de un anexo cuenta como evidencia | En el factory se cambió el título del anexo de similitud por «No se adjuntó el reporte de similitud». `anexos_minimos_cuantitativo` siguió pasando. El analizador compara subcadenas de todo el texto desde Anexos. [Regla](../reglas_unt.yaml) · [Analizador](../validator/analizadores.py) | Distinguir título de anexo y mención en prosa. Añadir estados para reconocible por texto, candidato escaneado y requiere revisión manual. Probar mención negativa, título alternativo y anexo como imagen. Mantener separado el control del porcentaje, firma y autenticidad. | decidido |
| RN-08 · P2 · El control del índice tiene alcance menor que su presentación | En la tesis aprobada se cambió solo el número de página guardado de una entrada a 9999. Siguieron pasando correspondencia y jerarquía del índice. El comparador descarta números de página. Por inspección, `indice_subdivisiones` admite menciones de «tablas» y «figuras» fuera de los encabezados. Otra regla busca encabezados completos y estima separación. [Reglas](../reglas_unt.yaml) · [Analizador](../validator/analizadores.py) | Exigir los encabezados en la región de preliminares. Distinguir correspondencia del título, jerarquía y número de página. Verificar el número final en Word tras actualizar campos o comunicar que requiere comprobación manual. | decidido |
| RN-15 · P2 · Times New Roman solo se comprueba en parte del documento | Tres copias de la tesis aprobada cambiaron un run a Arial. La del cuerpo quedó roja. Las de texto preliminar y referencias quedaron verdes y `fuente_principal` siguió pasando. El selector se limita al rango entre Introducción y Referencias; excluye también encabezados y párrafos dentro de tablas. El manual p127 indica Times New Roman en formato general. [Regla](../reglas_unt.yaml) · [Selector](../validator/extractor.py) | Confirmar con biblioteca qué partes y excepciones tipográficas rigen. Incluir texto preliminar y bibliografía si aplican. Probar cada región y diferenciar texto de títulos, tablas y notas con formato propio. | decidido |

## Int1 e Int2 · Contrato y presentación

| ID | Evidencia | Criterio de cierre | Estado |
|---|---|---|---|
| RN-09 · P2 · El ORCID capturado no llega como dato extraído | El motor detectó el ORCID del asesor en la tesis aprobada y en el fixture. La ficha de API lo dejó como manual con valor null en ambos casos. El mapeador del userscript también lee la parte manual. [API](../validator/api.py) · [Reparto ORCID](HANDOVER_MOTOR_FICHA_DEPOSITO.md) | Acordar juntos el contrato de publicación. Un fixture con ORCID válido debe atravesar motor, `/validar`, ficha editada, buzón y userscript. Cubrir ORCID ausente, inválido, del autor, y edición del asesor por el operador. | abierto |
| RN-10 · P1 · Verde comunica aprobación más amplia que la cobertura | En la SPA, verde muestra «Documento listo para entregar» y habilita la ficha cuando existe. Una copia verde puede tener avisos de anexos o Abstract sin prosa. Los tipos proyecto, informe y TSP conservan verificaciones generales y avisos de estructura sin evaluar. [Reporte](../frontend/src/components/Report.jsx) · [Centinelas](../validator/compilador.py) | Mostrar «Sin errores bloqueantes en las reglas evaluadas», tipo detectado y qué requiere revisión. Probar un verde con avisos y un tipo con esquema sin cargar. La biblioteca decide cuándo corresponde habilitar el flujo de depósito. | abierto |

## Encargado de biblioteca e Int3 · Decisiones y alcance

| ID | Pendiente | Evidencia y aceptación | Estado |
|---|---|---|---|
| RN-11 · Política de carátula | Confirmar mayúsculas de los autores, 14/13 pt para título, 13/12 pt para línea de grado, dimensiones del logo, criterio de año en REQ-27 y tratamiento de portadas de especialidad sin bloque literal de escuela. | El manual y el material aprobado divergen en varios puntos. Registrar por escrito qué fuente y excepción rigen para cada modalidad. Separar los avisos aceptados de los defectos RN-01 a RN-04. | pendiente de biblioteca |
| RN-12 · Longitud y orden de autores, NM-04 | Ratificar mínimo/máximo por modalidad y orden de autores. | Hay rúbricas de 15–20 palabras. Un título de dos palabras en la tesis aprobada mantuvo el verde. La prosa de proyectos expresa máximo 20. Revisar la vigencia y ámbito de los límites de autoría antes de aplicarlos. Probar 14/15/20/21 una vez decidida la política. [Matriz de rúbricas](MATRIZ_RUBRICAS_2026-11-12.csv) | pendiente de biblioteca |
| RN-13 · Anexos y avisos, NM-06 | Acordar cuáles deben estar en el DOCX, cuáles se entregan por separado y cuáles bloquean. Revisar también Abstract sin prosa. | La aprobada reconoció 5/9 anexos por texto. Un factory sin prosa en Abstract mantuvo verde y emitió el aviso previsto. Los avisos son políticas de severidad actuales. La disponibilidad de un archivo externo debe quedar en el checklist del operador. | decidido |
| RN-14 · Modalidades, NM-03 | Limitar la primera entrega al prechequeo cuantitativo verificado. | Los cinco programas no son cinco modalidades. Revisar la gramática cuantitativa contra el esquema completo, la cobertura parcial cualitativa y de revisión, y obtener originales autorizados de proyecto, informe y TSP antes de anunciar cobertura estructural. Las referencias por modalidad no equivalen a una gramática activa. [Matriz de requisitos](MATRIZ_REQUISITOS_2026-11-12.csv) | pendiente de biblioteca |

Estados: `decidido` significa que la política está cerrada y la implementación
queda en un PR posterior. `cerrado` agrega el PR o el commit. `abierto` indica
que el hallazgo no tiene decisión. `pendiente de biblioteca` requiere
ratificación del encargado.

## Cobertura del catálogo y trabajo de cierre

Se recorrió el catálogo de 54 reglas por familia. Las pruebas nuevas son dirigidas a los comportamientos descritos arriba. Los controles restantes conservan su cobertura en la suite y en las matrices de requisitos. Las 226 filas de rúbricas son controles académicos completos de revisión humana, aunque varios admiten subcontroles como longitud o conteo.

La suite de Python de la copia aislada dio **1298 pasadas y 14 omitidas** (2026-12-01). Las mutaciones de esta auditoría se ejecutaron aparte. Los resultados de la API, la prueba de márgenes y las mutaciones no dependen de un render.

| Familia | Qué cubre | Límite por verificar o decidir |
|---|---|---|
| Formato físico y cuerpo | A4, fuente, tamaño, espaciado, alineación, sangría, márgenes | Alcance de tablas, preliminares, anexos y secciones con formato especial. Los márgenes selectivos no prueban todas las secciones. |
| Carátula | Bloques de universidad, facultad, escuela, título, grado, autor, asesor, ciudad, año, logo, ORCID y línea | Identidad gráfica del logo, identidad del titular ORCID, convenciones por programa y RN-01 a RN-04. |
| Preliminares | Numeración, índices, extensión del resumen, palabras clave y Abstract | Render final en Word, tesauros, traducción y adecuación del contenido. |
| Estructura y bibliografía | Detección, tres esquemas TINV, referencias por modalidad, anexos de cuantitativo y cualitativo | Esquemas pendientes, anexos de revisión, referencias duplicadas, APA y relación cita–fuente. |
| Otras comprobaciones | Encabezados, pies, notas, cambios con seguimiento, carátula de proyecto | Distinguir reglas del manual, requisitos de plantilla y avisos técnicos. Los encabezados no aplicaron a la tesis aprobada. |

1. **Int3** cerró los falsos rojos de RN-03 y el falso pase de RN-02 en el PR #134. RN-04 queda cerrado en este PR. Queda RN-01 (folio de carátula), decidido y pendiente. Si una corrección cambia el color de la tesis aprobada, mostrar la regla y el hecho comprobado a la biblioteca antes de definir severidad.
2. **Int1 e Int2** resuelven RN-09/RN-10 y mantienen el checklist de depósito. Antes de la entrega diaria, comprobar los criterios de ficha, vigencia y `Acceso abierto` sobre la versión exacta que reciba el operador.
3. **Encargado e Int3** ratifican RN-11 a RN-14. Cada excepción acordada requiere fuente, modalidad, severidad y un ejemplo de aceptación. Un aviso conserva visibilidad en el reporte.
4. **Equipo y biblioteca** repiten los dos DOCX, las cinco plantillas y los fixtures de regresión. En Word, revisar portada, correlativo preliminar/cuerpo, índice actualizado y constancia. El semáforo del piloto debe conservar el significado comunicado al operador.
