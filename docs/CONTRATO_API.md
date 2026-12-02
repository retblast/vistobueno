# Contrato de API — VistoBueno

**Versión**: 1.16.0 (2026-11-30 — resumen e índice en inglés y en la ficha de depósito)<br>
**Fecha**: 2026-11-30<br>
**Estado**: Implementado

> **Nota de lectura**: los títulos de sección con versión (por ejemplo,
> «v1.7.0») indican cuándo entró cada bloque. El contrato vigente es la
> versión de este encabezado; el changelog al final tiene la historia completa.

---

## Endpoint principal

### `POST /validar`

Recibe un archivo DOCX de tesis y devuelve un reporte de validación estructurado contra las reglas de formato de la UNT.

---

## Requisitos de la solicitud

| Campo | Tipo | Requerido | Descripción |
|-------|------|-----------|-------------|
| `archivo` | `file` | Sí | Archivo `.docx` a validar |
| `correo` | `string` (form) | No | Correo electrónico del estudiante. Si se envía, debe tener formato válido (`usuario@dominio`); es el destinatario del correo de observaciones cuando el operador lo solicita (campo `notificar`). Cadena vacía se trata como ausente. |
| `notificar` | `bool` (form) | No (default: `false`) | Opt-in del operador para enviar el correo de observaciones al estudiante. El envío solo se intenta si además hay `correo` válido y semáforo `rojo`. |
| `depositar` | `bool` (form) | No (default: `false`) | **DEPRECADO** (decisión 2026-10-28). El depósito automático en DSpace quedó fuera del flujo: la app no escribe en la API de DSpace. Si se envía `true`, la respuesta lo refleja en `deposito.estado = "deshabilitado"` y **no** se abre ninguna conexión. |
| `titulo` | `string` (form) | No | **DEPRECADO**: metadato `dc.title` que usaba el depósito automático. El título lo captura el motor del DOCX. |
| `autores` | `string` (form) | No | **DEPRECADO**: metadato `dc.contributor.author` que usaba el depósito automático. Los autores los captura el motor y el operador los corrige en la pantalla de ficha. |
| `asesor` | `string` (form) | No | **DEPRECADO**: metadato `dc.contributor.advisor` que usaba el depósito automático. |
| `resumen` | `string` (form) | No | **DEPRECADO**: metadato `dc.description.abstract` que usaba el depósito automático. |
| `palabras_clave` | `string` (form) | No | **DEPRECADO**: metadato `dc.subject` que usaba el depósito automático. |
| `incluir_prompts_ia` | `bool` (query) | No (default: `true`) | Incluir la sección "Cómo preguntar a una IA" en la respuesta |

### Content-Type

```
multipart/form-data
```

### Tipos de archivo aceptados

| Extensión | MIME Type |
|-----------|-----------|
| `.docx` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `.docx` | `application/octet-stream` (algunos navegadores envían este MIME type) |
| `.docx` | `application/zip` (un DOCX es un paquete ZIP; algunos clientes lo envían así) |

El MIME es **advisory**: la puerta real es la extensión `.docx` más la firma
ZIP del contenido (ver la sección siguiente). Un MIME distinto de los de la
tabla da `415`; un MIME de la tabla con contenido que no es ZIP da `422`.

### Validación de cabecera (magic bytes)

El archivo debe comenzar con la firma ZIP local `PK\x03\x04` (todo DOCX es un
paquete OPC comprimido). Archivos renombrados a `.docx` sin cabecera ZIP se
rechazan con `422` antes de intentar abrirlos.

### Tamaño máximo

10 MB

---

## Respuestas

### 200 OK — Validación exitosa

El archivo se procesó correctamente y se evaluaron las reglas.

En `resultados`, `fuente_principal` evalúa Times New Roman en la prosa
de la carátula, los preliminares, el cuerpo, las referencias y los anexos.
La regla excluye tablas, títulos de sección, captions y entradas del índice.

`indice_subdivisiones` comprueba los títulos de los índices en los
preliminares. Las reglas de contenidos también leen las entradas de un
índice automático de Word. La comprobación de la secuencia usa los
números guardados en el DOCX.

```json
{
  "semaforo": "verde",
  "notificacion": {
    "estado": "sin_correo",
    "detalle": null
  },
  "deposito": {
    "estado": "sin_solicitud",
    "detalle": null
  },
  "ficha_deposito": {
    "extraidos": [
      {"campo": "dc.title", "valor": "Taller de dramatización de títeres…", "pagina": 1, "detectado": true},
      {"campo": "dc.contributor.author", "valor": ["Br. Apellido, Nombre"], "pagina": 1, "detectado": true},
      {"campo": "dc.date.issued", "valor": null, "pagina": null, "detectado": false},
      {"campo": "renati.advisor.orcid", "valor": "0000-0002-1694-233X", "pagina": 1, "detectado": true}
    ],
    "manuales": [
      {"campo": "matricula", "valor": null},
      {"campo": "renati.author.dni", "valor": null},
      {"campo": "renati.advisor.dni", "valor": null}
    ]
  },
  "resumen": {
    "total": 50,
    "total_evaluadas": 44,
    "reglas_no_aplicables": 6,
    "fallidos_error": 0,
    "fallidos_warning": 2
  },
  "resultados": [
    {
      "rule_id": "papel_tamano",
      "paso": true,
      "severidad": "error",
      "mensaje": "El tamaño del papel debe ser A4",
      "esperado": "210 x 297 mm",
      "encontrado": "cumple",
      "ubicacion": "Sección \"Formato general\" (párr. 124-125)",
      "fuente": "MANUAL REVISADO TERCERA VERSION OBSERVACIONES 11-07-2025.docx",
      "cita": "\"Tamaño A4/papel (210x297 cm)\"",
      "aplicable": true
    },
    {
      "rule_id": "estructura_tinv_cualitativo",
      "paso": true,
      "severidad": "error",
      "mensaje": "Estructura obligatoria del Trabajo de Investigación (Cualitativo)",
      "esperado": "secciones obligatorias del esquema cualitativo",
      "encontrado": "no aplica a este documento",
      "ubicacion": "Esquema del Trabajo de Investigación Cualitativo (párr. 380-420)",
      "fuente": "MANUAL REVISADO TERCERA VERSION OBSERVACIONES 11-07-2025.docx",
      "cita": "Esquema enumerado en párr. 381-420 del manual",
      "aplicable": false
    }
  ],
  "como_preguntar_a_una_ia": [
    {
      "rule_id": "caratula_titulo_trabajo_tamano",
      "prompt": "Tengo un documento de tesis en Word (Universidad Nacional de Trujillo). Detecté un problema de formato:\n\n- Regla incumplida: Tamaño de letra del título del trabajo en carátula\n- Valor esperado según el reglamento: 14pt\n- Lo que encontró el validador: @w:val: 1 valores evaluados, 1 incumplen: #1=13 pt (pág. 1); esperado=14 pt\n- Cita del reglamento: \"Título del Trabajo...\"\n\n¿Puedes darme instrucciones paso a paso para corregir esto en Microsoft Word, sin afectar el resto del formato del documento?"
    }
  ],
  "metadatos": {
    "archivo_nombre": "tesis.docx",
    "archivo_tamano_bytes": 123456,
    "reglas_evaluadas": 44,
    "reglas_totales": 50,
    "version_esquema": "2026-09-01",
    "tipo_documento_declarado": null,
    "tipo_documento_inferido": "tinv_cuantitativo",
    "tipo_documento_estado": "vigente"
  }
}
```

> **Nota sobre los conteos**: el ejemplo muestra un plan cuantitativo conforme,
> donde las 10 reglas de otros tipos de documento no aplican. Por eso
> `total` (50) ≠ `total_evaluadas` (44) y `reglas_no_aplicables` = 6.

### ORCID del asesor

Cada ficha verde incluye `renati.advisor.orcid` en `extraidos`. La API
normaliza la captura del motor y comprueba el dígito de control. Si falta o es
inválido, devuelve `valor: null`, `pagina: null` y `detectado: false`.

La publicación y la conciliación conservan la ficha enviada. El userscript
usa el valor de `extraidos` si existe la clave, incluidos `null` y texto vacío.
Solo consulta `manuales` en fichas que carecen de esa clave extraída. El
indicador `detectado` describe la detección inicial y no impide usar un valor
editado. Un valor vacío omite el autorrelleno del campo. Un valor no vacío e
inválido genera un aviso y los demás campos se rellenan. En ambos casos se
conserva el valor que el operador ya ingresó en DSpace.

### Descripción de campos de respuesta

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `semaforo` | `string` | `"verde"` si todas las reglas de severidad `error` pasan; `"rojo"` si alguna falla |
| `notificacion.estado` | `string` | Veredicto del envío del correo de observaciones (ver sección siguiente) |
| `notificacion.detalle` | `string?` | Motivo técnico cuando `estado` es `"fallo"`; nota de configuración cuando es `"deshabilitado"`; `null` en el resto de casos |
| `deposito.estado` | `string` | Veredicto del depósito en DSpace (ver sección "Depósito en DSpace") |
| `deposito.detalle` | `string?` | Nota de seguimiento cuando se depositó (cola de aprobación); motivo técnico cuando `"fallo"`; nota de configuración cuando `"deshabilitado"`; `null` en el resto de casos |
| `ficha_deposito` | `object?` | Ficha de depósito (v1.7.0). **Solo con semáforo `"verde"`; `null` en cualquier otro caso**. Valores detectados del DOCX listos para que el operador los corrija (ver sección "Ficha de depósito") |
| `ficha_deposito.extraidos[].campo` | `string` | Clave acordada: `dc.title`, `dc.contributor.author`, `dc.contributor.advisor`, `dc.description.abstract`, `dc.description.abstract.en`, `dc.subject`, `dc.subject.en`, `dc.description.tableofcontents`, `dc.date.issued`, `escuela`, `renati.juror`, `renati.advisor.orcid` |
| `ficha_deposito.extraidos[].valor` | `string \| array \| null` | Texto completo o lista de textos (autores, palabras clave); `null` si no detectado |
| `ficha_deposito.extraidos[].pagina` | `int?` | Página de origen en el DOCX, si el motor la conoce |
| `ficha_deposito.extraidos[].detectado` | `bool` | `true` si el motor encontró el elemento **y el valor es utilizable** (publicación vía `reglas_ficha.yaml`, diseño 17; `renati.juror` viaja `false`). Un valor vacío o con la forma equivocada viaja `false` con `valor=null` (v1.10.0) |
| `ficha_deposito.manuales[].campo` | `string` | Clave acordada: `matricula`, `renati.author.dni`, `renati.advisor.dni`. Se admite el ORCID del asesor en fichas anteriores. |
| `ficha_deposito.manuales[].valor` | `string?` | Valor tecleado por el operador en pantalla; `null` desde el servidor |
| `resumen.total` | `int` | Total de reglas presentes en el YAML de reglas |
| `resumen.total_evaluadas` | `int` | Reglas realmente evaluadas sobre el documento |
| `resumen.reglas_no_aplicables` | `int` | Reglas omitidas porque no aplican al tipo de documento detectado |
| `resumen.fallidos_error` | `int` | Reglas con severidad `error` que no pasaron |
| `resumen.fallidos_warning` | `int` | Reglas con severidad `warning` que no pasaron |
| `resultados` | `array` | Lista de resultados individuales por regla. Incluye las no aplicables, distinguibles por `aplicable=false` |
| `resultados[].rule_id` | `string` | Identificador único de la regla |
| `resultados[].paso` | `bool` | `true` si la regla se cumplió. En una regla no aplicable vale `true` porque no falló: no se evaluó |
| `resultados[].severidad` | `string` | `"error"` o `"warning"` |
| `resultados[].mensaje` | `string` | Descripción de la regla en lenguaje natural |
| `resultados[].esperado` | `string` | Valor esperado según el reglamento |
| `resultados[].encontrado` | `string` | Lo que encontró el validador (`"cumple"` si pasó; `"no aplica a este documento"` si no aplicó). Si la regla falló, enumera **todos** los incumplimientos con su posición (`#1`, `#2`, …), su valor y su página (AUD-03), con los valores en cm o puntos cuando la unidad es conocida; no se trunca la lista en silencio y el conteo de incumplimientos nunca contradice al veredicto |
| `resultados[].ubicacion` | `string?` | Referencia al documento del reglamento |
| `resultados[].fuente` | `string` | Archivo fuente del que se extrajo la regla |
| `resultados[].cita` | `string` | Cita textual del reglamento |
| `resultados[].aplicable` | `bool` | `true` si la regla se evaluó. `false` = la regla no aplica al tipo de documento (p. ej. la estructura de otro tipo de tesis) |
| `como_preguntar_a_una_ia` | `array` | Bloques de prompts listos para copiar/pegar en una IA |
| `como_preguntar_a_una_ia[].rule_id` | `string` | ID de la regla fallida |
| `como_preguntar_a_una_ia[].prompt` | `string` | Prompt completo en español |
| `metadatos.archivo_nombre` | `string` | Nombre original del archivo subido |
| `metadatos.archivo_tamano_bytes` | `int` | Tamaño en bytes del archivo |
| `metadatos.reglas_evaluadas` | `int` | Reglas realmente ejecutadas (= `resumen.total_evaluadas`) |
| `metadatos.reglas_totales` | `int` | Total de reglas presentes en el YAML (= `resumen.total`) |
| `metadatos.version_esquema` | `string` | Versión del esquema YAML de reglas |
| `metadatos.tipo_documento_declarado` | `string?` | Tipo declarado en el Anexo 10 del documento; `null` si no declaró |
| `metadatos.tipo_documento_inferido` | `string?` | Tipo deducido de las firmas estructurales; `null` si no se pudo inferir |
| `metadatos.tipo_documento_estado` | `string` | `"vigente"`, `"sin_determinar"` o `"contradictorio"` |

### 422 Unprocessable Entity — Sin archivo (validación de FastAPI)

FastAPI valida automáticamente que el campo `archivo` esté presente. Si no se envía, devuelve su propio 422 con un mensaje de validación:

```json
{
  "detail": [
    {
      "type": "missing",
      "loc": ["body", "archivo"],
      "msg": "Field required",
      "input": null
    }
  ]
}
```

### 400 Bad Request — Sin nombre de archivo

Si el campo `archivo` está presente pero el nombre está vacío:

```json
{
  "detail": "Campo 'archivo' requerido. Envíe un archivo .docx en el campo 'archivo' del formulario multipart."
}
```

### 415 Unsupported Media Type — Tipo incorrecto

El endpoint valida primero la extensión del archivo y luego el Content-Type. Dependiendo de cuál falle, devuelve un mensaje diferente:

**Extensión incorrecta** (ej. enviar un `.txt`):

```json
{
  "detail": "Tipo de archivo no soportado: 'documento.txt'. Solo se aceptan archivos .docx (.docx)."
}
```

**Content-Type no soportado** (extensión correcta pero MIME type inválido):

```json
{
  "detail": "Content-Type no soportado: 'text/plain'. Solo se aceptan archivos .docx."
}
```

### 413 Request Entity Too Large — Archivo muy grande

Para evitar cargar uploads arbitrariamente grandes en memoria, el servidor
lee a lo sumo 10 MB + 1 byte del body. Por eso el mensaje **no** reporta el
tamaño exacto recibido:

```json
{
  "detail": "El archivo excede el tamaño máximo permitido (10 MB)."
}
```

### 422 Unprocessable Entity — Archivo corrupto o inválido

```json
{
  "detail": "No se pudo procesar el archivo DOCX: archivo corrupto o no es un DOCX válido."
}
```

### 422 Unprocessable Entity — Cabecera ZIP inválida (magic bytes)

El archivo no comienza con la firma `PK\x03\x04` (no es un ZIP/DOCX):

```json
{
  "detail": "El archivo no es un ZIP/DOCX válido: cabecera incorrecta (se esperaba la firma 'PK')."
}
```

### 422 Unprocessable Entity — ZIP válido pero sin `word/document.xml`

El archivo es un ZIP pero no contiene la parte esencial `word/document.xml`.
La API lo comprueba antes de ejecutar las reglas:

```json
{
  "detail": "El archivo no contiene un documento Word válido: archivo interno faltante ('word/document.xml')."
}
```

### 422 Unprocessable Entity — Estructura DOCX inválida

El paquete ZIP contiene `word/document.xml`, pero el extractor no puede
procesarlo como documento Word. La causa puede ser XML mal formado, una raíz
distinta de `w:document` o la ausencia de `w:body`. El extractor lanza
`InvalidDocumentError` y la API devuelve:

```json
{
  "detail": "El archivo no contiene un documento Word válido: <detalle del extractor>."
}
```

La respuesta no incluye una traza de la excepción.

### 422 Unprocessable Entity — Correo electrónico inválido

Si el campo `correo` se envía pero no tiene formato válido:

```json
{
  "detail": "Correo electrónico inválido: 'no-es-un-correo'. Formato esperado: usuario@dominio."
}
```

### 422 Unprocessable Entity — Archivo vacío

```json
{
  "detail": "El archivo está vacío."
}
```

### 500 Internal Server Error — Error interno

```json
{
  "detail": "Error interno del validador: ExceptionType: mensaje de error"
}
```

Una configuración de reglas inválida también devuelve `500`. La API da un
mensaje específico para `DSLValidationError`. Otros errores internos del
motor, como `ValueError` o `KeyError`, también llegan al `500` exterior; no
se presentan como un documento inválido del estudiante.

> **Nota**: El detalle incluye el tipo de excepción y el mensaje para facilitar
> el diagnóstico en desarrollo. En producción podría omitirse por seguridad.

---

## Notificación de observaciones por correo (Actividad 6)

La herramienta es de **uso interno** (personal del repositorio): el correo
se envía al **estudiante**, pero quien opera la validación y decide el envío
es el personal del repositorio.

### Comportamiento

- El envío es **opt-in por solicitud**: requiere `notificar=true`,
  un `correo` válido y semáforo `rojo`. Sin `notificar`, jamás se abre una
  conexión SMTP (el estado es `no_solicitado`).
- Es **best-effort**: un fallo de SMTP (conexión rechazada, credenciales,
  timeout) nunca cambia el código HTTP de la respuesta; el fallo queda
  expuesto en `notificacion.detalle` para que el operador reintente o envíe
  el correo manualmente.
- Deshabilitado por defecto en el servidor: el envío además exige que la
  configuración SMTP esté presente (ver abajo).

### Estados de `notificacion.estado`

| Estado | Significado | Sugerencia de UI (personal del repositorio) |
|--------|-------------|---------------------------------------------|
| `enviado` | El servidor SMTP aceptó el correo | "Enviamos las observaciones al correo del estudiante." |
| `fallo` | Se intentó enviar y falló | Mostrar `detalle` (motivo técnico) para reintentar o enviar manualmente |
| `no_solicitado` | Había correo, pero no se pidió el envío | Ofrecer el checkbox de envío |
| `sin_correo` | No se envió `correo` (aunque haya `notificar`) | Pedir el correo del estudiante |
| `sin_observaciones` | Se pidió el envío, pero el semáforo no es `rojo` | Nada que notificar |
| `deshabilitado` | Se pidió el envío, pero el servidor no tiene la notificación habilitada | Mostrar `detalle` como nota de configuración para administradores |

### Configuración del servidor (variables de entorno)

| Variable | Default | Descripción |
|----------|---------|-------------|
| `VISTOBUENO_NOTIFICACIONES` | (vacío) | `1`/`true`/`yes` habilitan el envío (mismo criterio que `VISTOBUENO_SMTP_STARTTLS`) |
| `VISTOBUENO_SMTP_HOST` | (vacío) | Servidor SMTP institucional |
| `VISTOBUENO_SMTP_PORT` | `587` | Puerto SMTP |
| `VISTOBUENO_SMTP_USER` | (vacío) | Usuario SMTP (vacío = sin autenticación) |
| `VISTOBUENO_SMTP_PASSWORD` | (vacío) | Contraseña SMTP. **Nunca se commitea** (bloqueada por pre-commit y CI) |
| `VISTOBUENO_SMTP_STARTTLS` | `true` | Negociar STARTTLS tras conectar |
| `VISTOBUENO_CORREO_REMITENTE` | `no-responder@unitru.edu.pe` | Buzón institucional que figura como From |

El correo incluye una tabla HTML con las observaciones (severidad,
mensaje, valores esperado/encontrado, referencia normativa y `rule_id`),
una versión en texto plano y encabezados `Date`/`Message-ID` exigidos por
los servidores reales.

---

## Depósito en DSpace (Actividad 10) — DEPRECADO

> **Decisión del equipo (2026-10-28, auditoría de comportamiento):** la app
> **no escribe en la API de DSpace**. El flujo vigente es la ficha (SPA) →
> buzón → userscript, que rellena el formulario oficial de DSpace; el
> archivo lo adjunta el **encargado** en ese formulario (el userscript no
> toca el `input[type=file]`). El camino REST queda **deprecado**: el campo
> `depositar` se conserva para no romper el contrato, pero **no dispara
> ninguna llamada** y responde `deposito.estado = "deshabilitado"` con una
> nota que explica el flujo vigente.

El módulo `validator/dspace.py` **se conserva** (es la evidencia de la
Actividad 10 y del análisis del contrato HAL en `docs/DSPACE_API.md`), pero
no se usa desde `POST /validar`.

El semáforo verde no publica nada por sí solo: el depósito en el
repositorio institucional DSpace era un **opt-in del operador** (campo
`depositar`) que solo procedía cuando el documento estaba apto
(`semaforo: "verde"`). El resultado se expone en `deposito` con la misma
forma que `notificacion`.

El ítem NO se publica directo: entra al workflow de aprobación de DSpace
de la colección destino (las colecciones de tesis FECyC tienen flujo de
revisión), de modo que una persona de la sede queda en el circuito.

### Comportamiento actual

- Sin `depositar`: el estado es `sin_solicitud` y jamás se abre una
  conexión al repositorio.
- Con `depositar=true`: el estado es `deshabilitado` y el `detalle` indica
  que el flujo oficial es el formulario de DSpace + el userscript, y que el
  archivo lo adjunta el encargado. **No hay conexión a DSpace**, con
  semáforo verde o rojo.

> **Histórico**: el módulo implementaba el flujo REST completo de DSpace 7/8
> (login JWT + par CSRF, workspaceitem, JSON Patch de metadatos, licencia,
> workflow) verificado contra un stub local del contrato. La validación
> contra la instancia institucional real quedó pendiente (ver
> `docs/DSPACE_API.md` §7) y no se retomó: el flujo oficial es el formulario
> oficial más el userscript.

### Estados de `deposito.estado`

| Estado | Significado | Sugerencia de UI (personal del repositorio) |
|--------|-------------|---------------------------------------------|
| `deshabilitado` | El depósito automático está deprecado (o el servidor no lo tiene configurado) | Mostrar `detalle`: el archivo lo adjunta el encargado en el formulario oficial de DSpace |
| `sin_solicitud` | No se pidió el depósito | Nada que mostrar |
| `enviado` | *(histórico)* DSpace aceptó el ítem; quedó en cola de aprobación de la sede | — |
| `fallo` | *(histórico)* Se intentó depositar y falló | — |
| `no_apto` | *(histórico)* Se pidió, pero el semáforo no era verde | — |

### Configuración del servidor (variables de entorno)

> **Obsoleto**: desde la decisión del 2026-10-28 el depósito automático no
> se usa y estas variables no tienen efecto. Se conservan porque
> `validator/dspace.py` sigue siendo invocable a mano.

| Variable | Default | Descripción |
|----------|---------|-------------|
| `VISTOBUENO_DSPACE` | (vacío) | `1`/`true`/`yes` habilitan el depósito |
| `VISTOBUENO_DSPACE_URL` | (vacío) | Base de la API REST (p. ej. `https://repositorio.unitru.edu.pe/server/api`) |
| `VISTOBUENO_DSPACE_USER` | (vacío) | Cuenta de servicio con permiso de envío. **Nunca se commitea** (bloqueada por pre-commit y CI) |
| `VISTOBUENO_DSPACE_PASSWORD` | (vacío) | Contraseña de la cuenta de servicio. **Nunca se commitea** (bloqueada por pre-commit y CI) |
| `VISTOBUENO_DSPACE_COLECCION` | (vacío) | UUID de la colección destino (confirmar con la sede) |
| `VISTOBUENO_DSPACE_SECCION` | `traditionalPeruOne` | Sección del formulario donde viven los metadatos (confirmada en la instancia de la UNT; `traditionalpageone` no aplica) |
| `VISTOBUENO_DSPACE_TIMEOUT` | `30` | Timeout por solicitud HTTP, en segundos |

---

## Ejemplo de solicitud curl

```bash
curl -X POST "http://localhost:8000/validar?incluir_prompts_ia=true" \
  -F "archivo=@mi_tesis.docx"
```

---

## Ejemplo con correo del estudiante

```bash
curl -X POST "http://localhost:8000/validar?incluir_prompts_ia=true" \
  -F "archivo=@mi_tesis.docx" \
  -F "correo=estudiante@unitru.edu.pe" \
  -F "notificar=true"
```

Sin `notificar=true` el correo **no** se envía: la respuesta devolvería
`notificacion.estado = "no_solicitado"`.

---

## Ejemplo con depósito en DSpace (deprecado)

> El depósito automático está **deprecado** (decisión 2026-10-28). El
> ejemplo se conserva como referencia histórica: el comando ya **no**
> deposita nada y responde `deposito.estado = "deshabilitado"` con la nota
> del flujo vigente. Para depositar, el encargado usa el formulario
> oficial de DSpace con el userscript y adjunta el archivo a mano.

```bash
curl -X POST "http://localhost:8000/validar?incluir_prompts_ia=true" \
  -F "archivo=@mi_tesis.docx" \
  -F "depositar=true" \
  -F "titulo=Taller de dramatización de títeres" \
  -F "autores=Linares A, Angie Lizeth; Morales, Víctor" \
  -F "asesor=Dr. Pérez" \
  -F "resumen=El resumen del trabajo..." \
  -F "palabras_clave=títeres; preescolar"
```

---

## Ejemplo de solicitud sin prompts IA

```bash
curl -X POST "http://localhost:8000/validar?incluir_prompts_ia=false" \
  -F "archivo=@mi_tesis.docx"
```

---

## Códigos de estado

| Código | Significado |
|--------|-------------|
| `200` | Validación exitosa, conciliación aplicada o papeleo generado |
| `201` | Ficha publicada en el buzón (`POST /ficha-pendiente`) |
| `204` | Depósito confirmado, inconsistencia registrada o conciliación aplicada sin cuerpo |
| `400` | Campo `archivo` presente pero sin nombre |
| `403` | Petición al buzón desde otro equipo o sin token válido (solo en los endpoints del buzón) |
| `404` | Ficha fuera de la ventana de autorrelleno, o trámite/depósito fuera de la ventana de retención |
| `409` | Revisión, título, autores o estado canónico en conflicto: no se cambia nada |
| `413` | Archivo excede 10 MB |
| `415` | Tipo de archivo no soportado (no es `.docx`) |
| `422` | Solicitud mal formada (sin campo `archivo`) / Cabecera ZIP inválida / Archivo vacío / DOCX corrupto o sin estructura válida / Correo inválido / Falta la atestación del operador o la revisión esperada / Handle no institucional |
| `429` | Se superó el límite de peticiones de validación o la cota de validaciones simultáneas (header `Retry-After`) |
| `500` | Error interno del servidor (el detalle no incluye la excepción; el diagnóstico queda en el log del servidor) |

---

## Mapeo del motor interno → API

El motor interno (`validator.engine`) devuelve `RuleResult` (dataclass) y `build_report()` devuelve un diccionario. La API mapea estos a los modelos Pydantic DTO:

| Motor interno | API (JSON) | Notas |
|---------------|------------|-------|
| `RuleResult.rule_id` | `resultados[].rule_id` | Sin cambio |
| `RuleResult.passed` | `resultados[].paso` | Renombrado a español |
| `RuleResult.severity` | `resultados[].severidad` | `"error"` o `"warning"` |
| `RuleResult.message` | `resultados[].mensaje` | Renombrado a español |
| `RuleResult.expected` | `resultados[].esperado` | Renombrado a español |
| `RuleResult.found` | `resultados[].encontrado` | Renombrado a español |
| `RuleResult.location` | `resultados[].ubicacion` | Renombrado a español |
| `RuleResult.fuente` | `resultados[].fuente` | Sin cambio |
| `RuleResult.cita` | `resultados[].cita` | Sin cambio |
| `RuleResult.aplicable` | `resultados[].aplicable` | Sin cambio de nombre; `false` = regla omitida por tipo de documento |
| `build_report()["semaforo"]` | `semaforo` | Sin cambio |
| `build_report()["resumen"]` | `resumen` | Mapeado campo a campo (incluye `total_evaluadas` y `reglas_no_aplicables`) |
| `build_report()["resultados"]` | `resultados` | Mapeado a DTO (la API envía TODOS los resultados, también los no aplicables) |
| `build_ai_help_section()` | `como_preguntar_a_una_ia` | Solo si `incluir_prompts_ia=true` |
| regla `deteccion_tipo_documento` (su `found`) | `metadatos.tipo_documento_declarado/inferido/estado` | Derivado por la API de la salida de la regla de detección |
| — | `metadatos` | Agregado por la API: nombre, tamaño, conteos, tipo de documento y versión del esquema |

---

## Ficha de depósito (Semana 8, v1.7.0)

Objeto `ficha_deposito` en la respuesta de `POST /validar`, **solo con
semáforo `"verde"`** (invariante: con `"rojo"` el campo es `null` — un
documento con errores bloqueantes no se deposita y no hay nada que
pre-llenar).

### Comportamiento

- Contiene los valores que el operador necesita para el depósito:
  **extraídos** del DOCX por el motor (título, autores, asesor, resumen,
  resumen en inglés, palabras clave, palabras clave en inglés, índice de
  contenidos, año de emisión, escuela y jurado opcional) y
  **manuales** (matrícula, DNI del autor, DNI del asesor, ORCID), que
  viajan vacíos y el operador llena en pantalla.
- Los extraídos los publica el motor vía la sección DSL `extraccion`
  (`reglas_ficha.yaml`, diseño 17): 11 campos capturados sobre el mismo
  árbol del documento, sin afectar el semáforo ni el resumen.
  `renati.juror` viaja con `detectado=false` (viabilidad negativa
  documentada en el diseño 17: la sección de firmas no es confiable);
  el operador lo teclea. Un despliegue sin `reglas_ficha.yaml` responde
  la ficha completa con todos los extraídos en `detectado=false`.
- Un extraído solo viaja con `detectado=true` si su valor es
  **utilizable**: la API degrada a `detectado=false`, `valor=null` y
  `pagina=null` las capturas vacías y las que no tienen la forma que
  espera el campo (`dc.date.issued` debe contener un año). El operador
  teclea esos datos en la pantalla de ficha (v1.10.0).
- 16 campos del formulario oficial de DSpace no viajan en la ficha: el
  servidor de DSpace los pre-llena según la colección destino
  (`docs/DSPACE_API.md` §11 y `docs/PLAN_FICHA_DEPOSITO.md` §4.1).
- La SPA edita la ficha y la publica al buzón (endpoint
  `POST /ficha-pendiente`) para que el userscript la lea y rellene el
  formulario oficial. Ver la sección siguiente.

## Buzón del trámite de depósito (v1.14.0)

Mecanismo de intercambio entre la SPA y el userscript que corre sobre
las páginas de DSpace en el navegador del operador. Sin archivos, sin
pegar, sin sesiones: **una ranura en memoria del proceso, "última gana"**.
Supuesto documentado: un operador, una tesis en vuelo.

La v1.14.0 separa tres estados que antes se confundían:

| Estado | Qué lo prueba | Quién lo registra |
|--------|---------------|-------------------|
| Rellenado | la ficha se copió al formulario | el userscript (lectura del buzón) |
| Enviado | hubo un clic en "Depositar" | el userscript (`timestamp`) |
| Archivado | el operador confirmó el ítem | el operador (atestación explícita) |

El clic en "Depositar" **no** prueba que el ítem exista. El estado
archivado es una **atestación del operador**, no un estado verificado por
el servidor: el servidor no consulta DSpace.

### Endpoints

| Endpoint | Método | Quién llama | Qué hace |
|----------|--------|-------------|----------|
| `/ficha-pendiente` | `POST` (201) | la SPA | Publica la ficha. Si el trámite vigente tiene un ítem archivado, requiere `reemplazar_tramite_id` en la consulta |
| `/ficha-pendiente` | `GET` → `{ficha, tramite_id, revision, …}` | el userscript | Lee la ficha a rellenar; `404` si la ranura está vacía o venció la ventana de autorelleno |
| `/tramite` | `GET` → `{ficha, tramite_id, revision, inconsistencia, deposito, …}` | la SPA y el userscript | Lee el trámite retenido completo, aunque el autorelleno ya venció |
| `/deposito` | `POST` (204) | el userscript (tras el clic del operador) | Confirma el depósito archivado: `{tramite_id, handle, titulo_observado, autores_observados?, timestamp, revision_esperada, atestacion}` |
| `/deposito` | `GET` → `DepositoRecibido` | clientes del buzón | Lee la confirmación; `404` si no hay o venció la retención |
| `/ficha-pendiente/inconsistencia` | `POST` (204) | el userscript | Marca una divergencia entre el ítem y la ficha; bloquea el papeleo hasta conciliar |
| `/ficha-pendiente/reconciliar` | `POST` → `ReconciliacionResponse` | la SPA | Reemplaza la ficha canónica por una corrección revisada; incrementa la revisión |

### Dos ventanas de tiempo

| Ventana | Variable | Por defecto | Qué vence |
|---------|----------|-------------|-----------|
| Autorrelleno | `VISTOBUENO_TTL_AUTORRELLENO_SEG` | 1 hora | la ficha deja de servirse en `GET /ficha-pendiente` |
| Retención del trámite | `VISTOBUENO_TTL_TRAMITE_SEG` | 24 horas | el trámite completo desaparece (ficha, depósito y estado) |

La retención se ajusta al alza si el valor de autorrelleno es mayor
(`retencion = max(retencion, autorrelleno)`). **Vencer el autorrelleno no
borra nada**: la ficha canónica, la identidad del trámite, la evidencia
de depósito y la confirmación siguen disponibles en `GET /tramite` hasta
que vence la retención. Solo se corta la ventana de relleno.

La SPA consulta `GET /tramite` durante la espera. El servidor aplica
`retenido_hasta`. `vence_en` conserva el mismo valor que `autofill_hasta`
por compatibilidad. La SPA muestra la ficha y la revisión de la misma
respuesta. Si la revisión cambia antes de aceptar el depósito, pide
revisar la ficha actualizada. Una conciliación de otro trámite devuelve
409 aunque coincida el número de revisión.
Si se reporta una inconsistencia antes de la primera confirmación,
`GET /tramite` devuelve `item_pendiente` con el handle y la hora original
del clic. El trámite deja de ofrecer autorrelleno cuando registra un
ítem observado o confirmado. La conciliación
conserva el ítem y su hora, y la confirmación sigue siendo explícita.
Al confirmar una ficha corregida, el servidor exige el handle y la hora
retenidos. La misma revisión admite un reintento con el mismo handle y
hora. El servidor conserva la confirmación original y rechaza reintentos
con otro handle o con otra hora. La API conserva el handle en su forma
canónica, sin la barra final.

Si ya hay un ítem observado o confirmado, publicar devuelve 409 con
`detail.codigo = "tramite_protegido"`, `tramite_id` y `handle`.
El operador puede autorizar el reemplazo con el identificador indicado.
El API devuelve 409 si ese trámite ya cambió.

### Confirmación explícita del depósito

`POST /deposito` es un contrato de escritura **quebrado** respecto de
v1.13.0: el payload automático de la versión anterior recibe `422` y no
crea evidencia ni habilita papeleo.

```json
{
  "tramite_id": "a1b2c3",
  "handle": "https://hdl.handle.net/20.500.14414/27871",
  "titulo_observado": "Taller de dramatización de títeres",
  "autores_observados": ["Cerna Vidal Kassiel"],
  "timestamp": "2026-11-16T09:30:00-05:00",
  "revision_esperada": 0,
  "atestacion": "operador"
}
```

Reglas del servidor:

- `atestacion` debe ser exactamente `"operador"`. Sin ese campo, la
  respuesta es `422`.
- `revision_esperada` debe ser igual a la revisión vigente. Si no, la
  respuesta es `409` y **no cambia nada**: un panel viejo no confirma
  datos nuevos. El servidor guarda la revisión exacta que se confirmó.
- `handle` debe tener la forma institucional exacta
  `https://hdl.handle.net/20.500.14414/<número>`; otra cosa es `422`.
- El título observado se compara por **igualdad normalizada** (sin
  acentos, sin diferencias de caja) con el título canónico. Si la ficha
  canónica no trae título, no hay nada que comparar: la confirmación se
  registra con `titulo_verificado=false`. Si el título canónico existe y
  difiere, la respuesta es `409` y el operador debe conciliar.
- `autores_observados` es **opcional**: son la evidencia publicada por la
  página del ítem. Si vienen, se comparan por conjunto normalizado con
  los autores canónicos; si difieren, la respuesta es `409`. Si no
  vienen, la confirmación se registra con `autores_verificados=false` y
  la interfaz dice "autores no verificados" (nunca "coinciden").
- `timestamp` es el momento del clic en "Depositar" (hora de Perú) y
  sigue alimentando la columna HORA del registro y de la constancia. El
  servidor genera `confirmado_en`, que es **solo auditoría**.

Respuestas:

| Código | Cuándo |
|--------|--------|
| `204` | confirmación aceptada |
| `404` | no hay trámite retenido |
| `409` | el trámite, la revisión, el título o los autores no coinciden |
| `422` | falta la atestación, falta la revisión esperada o el handle no es institucional |

### Conciliación e inconsistencia

- `POST /ficha-pendiente/reconciliar` exige `revision_esperada`, `motivo`
  y un `handle` válido. Con una revisión obsoleta devuelve `409` y no
  escribe nada. **Funciona sin depósito**: no crea evidencia de depósito
  ni habilita papeleo. Con un depósito confirmado exige el mismo handle,
  conserva la evidencia e **invalida la confirmación**: la revisión
  nueva exige una reconfirmación. El handle nunca aprueba datos por sí
  solo.
- `POST /ficha-pendiente/inconsistencia` exige `revision_esperada` y al
  menos un motivo. Marca la divergencia y bloquea el papeleo hasta la
  conciliación. Una revisión obsoleta devuelve `409` y no cambia nada.

### Condiciones para generar papeleo

`POST /fila-registro` y `POST /constancia` devuelven `409` si falta
alguna de estas condiciones:

1. hay un depósito confirmado del `tramite_id` de la solicitud;
2. el `handle` y el `timestamp` de la solicitud coinciden con los del
   depósito;
3. `revision_confirmada` del depósito es igual a la revisión vigente;
4. no hay inconsistencia pendiente de conciliar;
5. la ficha de la solicitud es **exactamente** igual a la ficha canónica.

El papeleo usa los valores del servidor (ficha canónica, handle y
timestamp del depósito). El cliente no puede sustituirlos.

### Seguridad

- **El buzón no emite cabeceras CORS** (invariante con test): una página
  web cualquiera del navegador del operador no puede leer la ficha, que
  contiene datos personales del estudiante. El userscript lo lee por
  `GM_xmlhttpRequest`, que corre en el contexto de la extensión.
- **Control de acceso a toda la API** (auditoría 2026-10-26, AUD-09;
  ampliado en v1.11.0): **todos** los endpoints —validación, buzón y
  papeleo— rechazan con `403` cualquier petición que no venga de la
  máquina local (`127.0.0.0/8` o `::1`). La app se despliega en la PC
  del operador (`uvicorn` hace bind a `127.0.0.1`), así que el loopback
  **es** la frontera de confianza; sin este control, un `curl` desde
  otro equipo de la red podía validar, leer la ficha (DNI, ORCID,
  resumen), pisar la ranura en vuelo o generar constancias oficiales.
- **Header `Host` validado** (AUD-28): se rechaza con `400` cualquier
  petición cuyo `Host` no sea `127.0.0.1`, `localhost` o `::1` (se
  ignora el puerto y se acepta un IPv6 literal). `VISTOBUENO_HOSTS`
  suma dominios propios (lista separada por comas) para un reverse
  proxy local; `*` desactiva el chequeo (no recomendado). Cada entrada
  de la lista se normaliza igual que el header: el puerto se ignora.
- **Token compartido (opt-in)**: si la API se expone fuera de la máquina
  (bind a `0.0.0.0` o un reverse proxy en otro host), se define
  `VISTOBUENO_API_TOKEN` y el cliente remoto debe enviar el header
  `X-VistoBueno-Token` con ese valor (comparación en tiempo constante).
  Sin token configurado, el header no se exige y el remoto recibe `403`.
  El chequeo del `Host` corre **antes** que el del token: un peer
  remoto necesita **las dos cosas** (token válido y `Host` en
  `VISTOBUENO_HOSTS`). Con token correcto pero `Host` no listado, la
  respuesta es `400`, no `200`.
- **El loopback no necesita el token**: la SPA y el userscript hablan con
  `127.0.0.1` y nunca envían el header, así que el flujo local no se
  rompe cuando se define `VISTOBUENO_API_TOKEN`.
- Peor caso de un `POST` ciego desde una página maliciosa: basura
  visible en el botón/toast del userscript, recuperable publicando de
  nuevo. No hay ruta de exfiltración.
- El buzón es la única pieza de estado del servidor: un reinicio del
  proceso lo vacía (el operador re-valida y re-prepara).
- **Un solo worker**: el buzón vive en la memoria del proceso. Con varios
  workers, la ficha se publica en uno y se lee en otro → `404` silencioso
  (AUD-10). El despliegue documentado usa **exactamente un worker**
  (`uvicorn` sin `--workers`).

#### Limitaciones conocidas: DNS rebinding

La ausencia de cabeceras CORS no cubre el *DNS rebinding*: una página
servida desde `http://dominio-malicioso` puede hacer que su DNS resuelva
a `127.0.0.1` y quedar en el mismo origen que la API. El chequeo del
header `Host` (arriba) cierra ese vector en todos los navegadores porque
el navegador conserva el dominio en el `Host`. Chrome suma Private
Network Access (la API no responde
`Access-Control-Allow-Private-Network`), pero Firefox y WebKit no lo
implementan: sin el chequeo de `Host` quedarían expuestos. La prueba
manual está en `docs/HANDOVER_DESPLIEGUE_MAQUINA_OPERADOR.md`.

### Límite de peticiones (AUD-12)

`POST /validar` recompila el DSL en cada request: el recurso a proteger es
el CPU del proceso. Por defecto rige un **cupo adaptativo por CPU**: la
API acumula los segundos reales de trabajo de cada validación y los
"fuga" a `5.0` s por ventana de `60` s. Una petición entra si la deuda
está por debajo del presupuesto; si no, responde `429` con
`Retry-After`.

El presupuesto es el mismo en cualquier equipo; lo que cambia es cuántas
peticiones caben: ~83 seguidas en un equipo de 60 ms por validación,
~20 en uno de 250 ms. La tasa sostenida también se ajusta sola (5 s de
CPU por minuto). No hay que calibrar nada por hardware.

El presupuesto cubre **una tesis completa**. Medido con las dos tesis
reales del corpus (después de RI-07, PR #126), una validación consume
entre **1.5 y 3.8 s de CPU**: el coste depende del documento y del estado
del proceso (la compilación del DSL y la caché de expresiones regulares
se recalculan en cada petición). Con el valor predeterminado:

- **una tesis SIEMPRE entra** (la más cara medida cuesta 3.8 s < 5 s): el
  operador nunca queda bloqueado por un documento;
- **dos tesis consecutivas SIEMPRE entran**: la segunda se admite
  mientras la deuda de la primera sigue por debajo de 5 s;
- **la tercera espera** cuando las dos anteriores consumieron más de 5 s
  en total (lo normal: 2 × 3.6 s = 7.2 s). Si la máquina valida más
  rápido, entra una tercera.

Ese es el criterio de cierre de RI-01: la carga siguiente no queda
bloqueada por la anterior, pero una ráfaga de tesis sí se corta. El
presupuesto es un límite de **trabajo por minuto**, no un contador de
tesis: por eso la espera del `429` se calcula con la deuda medida (entre
12 y 31 s según el coste real de la validación y el tiempo transcurrido)
y no es un valor fijo.

`POST /asistente/explicar` consume el mismo cupo: valida el DOCX con el
mismo motor, así que cobra el mismo trabajo.

Si se define `VISTOBUENO_RATE_LIMIT_MAX`, vuelve el límite de **ventana
fija por IP** (comportamiento previo) y el modo adaptativo queda
desactivado.

| Variable | Default | Descripción |
|----------|---------|-------------|
| `VISTOBUENO_RATE_LIMIT_VENTANA_SEG` | `60` | Ventana en segundos (ambos modos). |
| `VISTOBUENO_RATE_LIMIT_MAX` | — | Si se define, activa la ventana fija por IP. `0` la desactiva. |
| `VISTOBUENO_RATE_LIMIT_CPU_SEG` | `5.0` | Presupuesto de CPU por ventana del modo adaptativo. `0` lo desactiva. |
| `VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG` | `1.0` | Presupuesto de CPU por ventana del papeleo. `0` lo desactiva. |

Desactivar el presupuesto (`0`) no desactiva la **cota de
simultaneidad**: esa cota protege la máquina (no deja que varias
validaciones pesadas corran a la vez), no la contabilidad del cupo.

El coste que se cobra es **CPU del hilo que hizo el trabajo**, no la
latencia: con varias peticiones a la vez, la espera del GIL no es trabajo
y no se cobra. En el modo legacy (`VISTOBUENO_RATE_LIMIT_MAX` definido) el
cupo de CPU no se cobra: ese modo cuenta peticiones por IP.

### Cota de operaciones pesadas simultáneas

El cupo se consulta **antes** del trabajo pesado: el coste real solo se
conoce al terminar. Sin una cota de simultaneidad, una ráfaga paralela
entra entera y carga el equipo por encima del presupuesto. Medido con
las tesis reales del corpus: 4 tesis en paralelo entraron las cuatro
(14.2 s de CPU) y la carga siguiente quedó bloqueada 102 s.

Por eso hay además una **cota de dos operaciones pesadas a la vez**
(`MAX_VALIDACIONES_CONCURRENTES`): como máximo dos peticiones pesadas a
la vez; las demás reciben `429` con `Retry-After` y una espera estimada a
partir del último coste medido. La cota no depende del entorno.

El hueco cubre **solo el trabajo de CPU**: se toma dentro del hilo que
valida y se suelta cuando ese trabajo acaba. Por eso una espera externa
no retiene la capacidad de la API:

- la notificación por correo (`notificar=true`) espera al SMTP **fuera**
  del hueco;
- `POST /asistente/explicar` espera al LLM **fuera** del hueco (tiene su
  propia cota, `MAX_IA_CONCURRENTES`, también de dos: si la espera al LLM
  retuviera un hueco de validación, dos explicaciones en curso dejarían
  `/validar` sin servicio aunque la máquina estuviera ociosa).

Si la tarea se cancela (el cliente se desconecta), el hilo sigue
trabajando: suelta el hueco y cobra su coste real cuando termina. El
margen es el mismo de la política de cupos: una tesis entra y dos
seguidas también; la tercera espera cuando las dos anteriores pasaron el
presupuesto.

El papeleo tiene su propia cota (`MAX_PAPELES_CONCURRENTES`, también dos):
generar un DOCX/XLSX es más caro que validar.

`POST /constancia` y `POST /fila-registro` tienen su propio cupo
adaptativo (`1.0` s por ventana): generar DOCX/XLSX es más caro que
validar. Se sube con `VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG` y se
desactiva con `0`: es la salida de emergencia para el operador que
necesita papelar sin cortes.

El cupo vive en memoria (sin base de datos): se reinicia con el proceso
y no se comparte entre workers (el despliegue es de uno). Si algún día la
API se expone fuera de la máquina, el límite real va en el reverse proxy
(esta mitigación es la red de seguridad local).

## Constancia de depósito (Semana 8, v1.7.0)

Los dos endpoints que producen el papeleo del registro a partir de la
ficha publicada y del reporte del buzón. Entrada común
(`FilaRegistroRequest`): `ficha` (extraídos corregidos + manuales
llenos), `tramite_id`, `handle` y `timestamp` (ISO 8601; alimenta
DD/MM/AA, HORA, AÑO y la fecha del documento).

La API compara los cuatro campos con una instantánea atómica del buzón.
Si el trámite, la ficha, el handle o el timestamp no coinciden, responde
`409`. El papeleo se genera con la ficha publicada y el depósito vigente
del servidor; el cliente no puede sustituirlos. El timestamp canónico se
normaliza a `America/Lima`: sin offset se interpreta como hora peruana,
con offset se convierte. Así el papeleo no cambia según la zona horaria
del navegador o del servidor (AUD-32).

**Convención por autor** (evidencia del registro oficial): una fila y
una constancia POR ESTUDIANTE. `matricula` y `renati.author.dni`
aceptan una lista alineada por posición con los autores; las tesis con
dos autores generan dos constancias y dos filas con el mismo handle.

### `POST /constancia` → descarga binaria (o paquete zip)

- Cuerpo: `FilaRegistroRequest` + `indice_autor` (`int`, 0-based).
- Respuesta 200: el `.docx` del Modelo B con los 11 MERGEFIELD
  reemplazados por texto plano (título, autor, matrícula, fecha, hora,
  handle, escuela, fecha del documento). La plantilla oficial vive en
  `recursos/` (ruta configurable por
  `VISTOBUENO_PLANTILLA_CONSTANCIA`); se llena en copia.
- **`?formato=zip`** (revisión del PR #55: "la constancia podría
  incluirlo"): un paquete por autor con la constancia .docx y SU fila
  del registro como `registro.csv` (BOM UTF-8, separador `;`). Una
  descarga = todo el papeleo del estudiante.
- 409: no hay depósito vigente o alguno de `tramite_id`, `ficha`,
  `handle` o `timestamp` no coincide con el estado canónico.
- 422: timestamp canónico inválido, falta un dato de la ficha (título,
  autores, matrículas alineadas) o `indice_autor` fuera de rango.
- 500: configuración del servidor — `VISTOBUENO_FIRMA` (columna FIRMA)
  o plantilla ausente; el `detail` nombra exactamente qué falta.

### `POST /fila-registro` → `{"filas": […]}` o archivo descargable

- Por defecto (`formato=json`, retrocompatible): una fila TSV por autor,
  en el orden exacto de columnas del registro oficial: N°, TESIS/TSP,
  BACHILLER/LICENCIADO, N° MATRIC., DD, MM, AA, HORA, DIRECCION URL,
  FIRMA, FECHA DEL DOC., ESCUELAS, AÑO.
- `?formato=tsv|csv|xlsx` (hallazgo 11 de la revisión del PR #55):
  devuelve un **archivo descargable** listo para abrir en
  Excel/LibreOffice — elimina los errores de pegado (encoding, tabs
  perdidos, columnas desalineadas):
  - `tsv`: `text/tab-separated-values` con BOM UTF-8.
  - `csv`: `text/csv` con BOM UTF-8, separador `;` (regional español)
    y citas RFC 4180 para los campos que contienen `;`.
  - `xlsx`: libro de una hoja con la fila de encabezado
    (`COLUMNAS_REGISTRO`, 13 columnas).
- 409: no hay depósito vigente o alguno de `tramite_id`, `ficha`,
  `handle` o `timestamp` no coincide con el estado canónico.
- 422: el timestamp canónico no es ISO 8601 o la ficha no tiene los
  datos obligatorios.
- La columna N° va vacía: la numeración pertenece al registro de la
  biblioteca. DD y MM llevan barra final ("20/", "01/") y HORA va en
  24 h, igual que las celdas existentes.
- La app JAMÁS escribe el XLSX oficial: el operador pega la fila o
  copia las celdas del archivo descargado.

## Módulo de IA del encargado (optín, advisory) — Funcionalidad 2

El módulo de IA es **opt-in** y **advisory**: nunca toca el semáforo ni
produce un `RuleResult`. Solo consume el reporte ya generado por el
motor determinista. Se habilita definiendo `OLLAMA_URL` en el entorno
del servidor (p. ej. `OLLAMA_URL=http://127.0.0.1:11434`). Sin ella, los
endpoints responden según se indica a continuación.

### `GET /asistente/estado`

Devuelve si el módulo de IA está disponible y el modelo en uso. Siempre
devuelve `200`: si no hay `OLLAMA_URL`, si el servicio no responde o si
la `OLLAMA_URL` está mal formada, responde con `disponible=false`. La
sonda espera como máximo 5 s (el plazo del cliente LLM es mayor): un
servicio que acepta la conexión pero no contesta no cuelga la SPA.

**Respuesta (200):**

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `disponible` | `bool` | `true` si el servicio de IA responde |
| `modelo` | `string` | Nombre del modelo en uso; vacío si no disponible |

Sin `OLLAMA_URL`: `{"disponible": false, "modelo": ""}`. Con una URL
mal formada, el mismo resultado (el error queda en el log del servidor).

### `POST /asistente/explicar`

Valida un DOCX con el motor determinista y le pide al LLM que explique
las reglas fallidas y las priorice por orden de corrección. Reutiliza la
misma validación de entrada que `POST /validar` (extensión, content-type,
tamaño y firma ZIP).

Es **advisory**: la salida de la IA es solo texto de apoyo para el
encargado, nunca modifica el semáforo ni el reporte de validación. Al LLM
se le envía solo el bloque de fallos (regla, severidad, esperado,
encontrado y cita), no el texto completo de la tesis.

**Cuerpo:** `multipart/form-data` con campo `archivo` (`.docx`).

**Respuestas:**

| Código | Significado |
|--------|-------------|
| `200` | Explicaciones y prioridades generadas por el LLM |
| `400` | Campo `archivo` presente pero sin nombre |
| `413` | Archivo excede el tamaño máximo (10 MB) |
| `415` | Tipo de archivo no soportado |
| `422` | Archivo ausente, corrupto o no es un DOCX válido **o** respuesta de IA no interpretable |
| `429` | Cupo de CPU agotado, cota de validaciones ocupada o cota de explicaciones con IA ocupada: la espera indicada en `Retry-After` y en el mensaje es la misma |
| `500` | Error interno del validador (por ejemplo, configuración de reglas inválida). El detalle no filtra internals |
| `503` | Módulo de IA no disponible (falta `OLLAMA_URL` o el servicio no responde) |

El endpoint consume el mismo **cupo de CPU** y la misma **cota de
validaciones simultáneas** que `POST /validar`: valida el DOCX con el
mismo motor y cobra ese trabajo. Un documento sin fallos devuelve `200`
con las listas vacías, sin llamar al LLM. La llamada al LLM no consume
CPU local (solo espera) y **no retiene el hueco de validación**: el hueco
se suelta al terminar la validación y la espera al LLM va con su propia
cota (`MAX_IA_CONCURRENTES`, dos explicaciones simultáneas). Con una
explicación en curso, `/validar` sigue entrando con normalidad.

Si el módulo de IA no está configurado, el endpoint responde `503` antes
de validar el archivo: el servicio no está disponible y el archivo no se
procesa.

**Ejemplo de respuesta (200):**

```json
{
  "explicaciones": [
    {"rule_id": "papel_tamano", "explicacion": "El papel debe ser A4"}
  ],
  "prioridades": [
    {"orden": 1, "rule_id": "papel_tamano", "razon": "Requisito fundamental del formato.", "esfuerzo": "bajo"}
  ],
  "modelo": "qwen2.5:3b"
}
```

## Changelog

### v1.16.0 (2026-11-30 — resumen en inglés, palabras clave en inglés e índice de contenidos)

**Cambio aditivo**: la ficha de depósito publica tres claves más. Ningún
campo existente desaparece ni cambia de tipo.

- **Tres capturas nuevas del motor** (`reglas_ficha.yaml`, diseño 17):
  - `dc.description.abstract.en`: el texto del «Abstract» del DOCX, sin
    la línea de palabras clave.
  - `dc.subject.en`: la lista de la línea «Keywords» del Abstract.
  - `dc.description.tableofcontents`: el índice de contenidos del DOCX,
    una línea por entrada (título y página).

  El motor las publica en `ficha_deposito.extraidos[]` con la misma forma
  de las demás (`valor`, `pagina`, `detectado`): si el documento no las
  trae, viajan con `detectado=false` y `valor=null`.
- **Nuevo modo de captura `extraccion.modo: indice`**: lee el índice de
  contenidos del DOCX y publica una línea por entrada. El linter del DSL
  rechaza un `modo` desconocido y las claves que el modo `indice` ignora.
- **Userscript 1.3.0**: el formulario oficial de DSpace lleva un selector
  de idioma por fila (`div.col-xs-2 select`). El rellenador fija el idioma
  de cada fila (español o inglés) SOLO cuando el selector está vacío: la
  elección del operador nunca se pisa. El resumen y las palabras clave en
  español e inglés van en la misma operación de filas: dos operaciones
  separadas se pisarían entre sí al conciliar las filas sobrantes.
- **Palabras clave editadas en la pantalla**: el campo es una lista, pero la
  pantalla lo muestra en un textarea con un valor por línea. Si el operador
  lo edita, el valor vuelve como texto con saltos de línea (el contrato
  admite `str | list[str]`); el userscript lo parte por línea y escribe una
  fila por palabra clave, con su idioma.
- **SPA**: la pantalla de ficha muestra los tres campos nuevos (índice de
  contenidos, resumen en inglés y palabras clave en inglés) y los deja
  editables antes de publicar la ficha.

### v1.15.0 (2026-11-25 — endpoints del asistente de IA y cupo de CPU)

**Cambio aditivo**: se exponen `GET /asistente/estado` y
`POST /asistente/explicar` (módulo de IA local, opt-in con `OLLAMA_URL`).
El reporte de `POST /validar` no cambia: la salida de la IA es advisory y
nunca toca el semáforo ni produce un `RuleResult`.

- `GET /asistente/estado` → `200 {"disponible": bool, "modelo": string}`.
  Nunca falla: sin `OLLAMA_URL`, con el servicio caído, con una URL
  malformada o si el servicio no responde en 5 s, responde
  `disponible=false`.
- `POST /asistente/explicar` (multipart con `archivo`) → `200` con
  `explicaciones`, `prioridades` y `modelo`. Un documento sin fallos
  devuelve las listas vacías sin llamar al LLM.

**Cupo de CPU**: el presupuesto por ventana de la validación sube de `2.0`
a `5.0` s de CPU (PR #127). El criterio es que una tesis normal entre
entera: medido con las tesis reales del corpus, una validación consume
entre 1.5 y 3.8 s de CPU, así que una tesis y dos consecutivas responden
`200` siempre, y una tercera recibe `429` cuando las dos anteriores
consumieron más de 5 s (lo normal).
`POST /asistente/explicar` consume el mismo cupo.

**Cota de validaciones simultáneas**: como máximo dos validaciones
pesadas a la vez (`MAX_VALIDACIONES_CONCURRENTES`). El cupo se consulta
antes del trabajo, así que sin esta cota una ráfaga paralela entraba
entera: medido con las tesis reales, 4 en paralelo consumieron 14.2 s de
CPU y bloquearon la carga siguiente 102 s. Las peticiones que no caben
reciben `429` con `Retry-After`.

**El hueco cubre solo el trabajo de CPU**: se toma dentro del hilo que
valida y se suelta cuando la validación acaba. La espera al LLM de
`POST /asistente/explicar` y la espera al SMTP de la notificación no
retienen el hueco; las explicaciones con IA tienen su propia cota
(`MAX_IA_CONCURRENTES`, dos). Si la tarea se cancela, el hilo sigue
trabajando y suelta el hueco y cobra su coste al terminar.

**Mensaje 429**: la espera del mensaje coincide con el header
`Retry-After`, siempre en segundos, con singular o plural según el
valor. La espera se calcula con la deuda medida, así que no es un valor
fijo (entre 12 y 31 s con las tesis reales del corpus).

**Detalle del 500**: el mensaje ya no incluye la excepción (puede
contener rutas del servidor o reglas internas). El diagnóstico completo
queda en el log del servidor.

### v1.14.0 (2026-11-16 — confirmación explícita del operador, revisión y dos ventanas)

**Cambio incompatible**: el userscript 1.2.0 es la única versión que
habla con este contrato. El estado guardado por la versión 1.1.0 se
descarta (no se migra): el protocolo 2 usa la clave `vb_envio` con
`protocolo: 2`.

- **`POST /deposito` exige atestación y revisión**: el payload debe
  incluir `atestacion: "operador"` y `revision_esperada`. El payload
  automático de v1.13.0 (sin atestación ni revisión) recibe `422` y no
  crea evidencia ni habilita papeleo.
- **Rellenar, enviar y archivar son estados distintos**: el clic en
  "Depositar" solo aporta la `timestamp` (hora del papeleo). El estado
  archivado requiere la confirmación explícita del operador en la página
  del ítem. Es una atestación del operador, no un estado verificado por
  el servidor.
- **Revisión de la ficha**: `POST /ficha-pendiente` devuelve `revision`;
  cada conciliación la incrementa. La confirmación guarda la revisión
  exacta (`revision_confirmada`). Una confirmación con revisión obsoleta
  devuelve `409` y no cambia nada.
- **Nueva conciliación**: `POST /ficha-pendiente/reconciliar` reemplaza
  la ficha canónica. Funciona sin depósito (no crea evidencia) y con
  depósito (exige el mismo handle e invalida la confirmación).
- **Nueva marca de inconsistencia**: `POST /ficha-pendiente/inconsistencia`
  bloquea el papeleo hasta la conciliación.
- **Nueva lectura del trámite**: `GET /tramite` devuelve la ficha
  canónica, la revisión, la inconsistencia y el depósito confirmado.
- **Dos ventanas**: `VISTOBUENO_TTL_AUTORRELLENO_SEG` (1 hora, solo el
  relleno) y `VISTOBUENO_TTL_TRAMITE_SEG` (24 horas, el trámite
  completo). Vencer el autorrelleno no borra la ficha, la identidad, la
  evidencia ni la confirmación.
- **Autores opcionales**: `autores_observados` es la evidencia publicada
  por la página del ítem. Si no viene, la confirmación se registra con
  `autores_verificados=false`; la interfaz dice "no verificados".
- **Título con comparación exacta**: `titulo_verificado` indica si el
  título canónico existía y coincidió. Si la ficha canónica no trae
  título, no hay nada que comparar y el valor es `false`.
- **Handle estricto**: solo se acepta la forma institucional
  `https://hdl.handle.net/20.500.14414/<número>`.
- **El papeleo exige confirmación vigente**: `POST /fila-registro` y
  `POST /constancia` devuelven `409` sin depósito confirmado, con
  revisión invalidada, con inconsistencia pendiente o con una ficha que
  no sea exactamente la canónica.
- **`DepositoRecibido`** agrega `revision_confirmada`, `confirmado_en`,
  `confirmado_por`, `confirmacion_vigente`, `titulo_verificado` y
  `autores_verificados`. El alias `titulo` se conserva como
  deprecado.

### v1.13.0 (2026-11-16 — trámite del depósito, estado canónico y título observado)

- **Nuevo trámite `tramite_id` en el buzón de ficha y depósito** (v1.13.0):
  `POST /ficha-pendiente` ahora responde `201` con
  `{tramite_id, vence_en}` en vez de `204`. Cada publicación crea un
  trámite nuevo y descarta el depósito anterior, aunque el título sea
  igual.
- **Nuevo envelope `GET /ficha-pendiente`**:
  `{ficha, tramite_id, vence_en}`. El userscript lo usa para atar el
  depósito a la ficha correcta.
- **Nuevo payload `POST /deposito`** con `{tramite_id, handle,
  titulo_observado, timestamp}`. Falta el trámite o el título esperado,
  y no se reporta. El antiguo `{handle, titulo, timestamp}` responde
  `422` (cierre de contrato v1.12.0).
- **Nuevos códigos para papeleo**: `POST /constancia` y
  `POST /fila-registro` exigen el depósito vigente. Sin depósito o si
  `tramite_id`, `ficha`, `handle` o `timestamp` no coinciden con el estado
  canónico devuelven `409`.
- **Papeleo con estado canónico**: la API lee la ficha publicada y el
  depósito vigente en una instantánea atómica. Genera la constancia y la
  fila con esos valores; no usa los campos equivalentes del cliente.
- **SPA integrada con la identidad del trámite**: guarda el
  `tramite_id` y `vence_en` devueltos al publicar. Ignora depósitos de
  otro trámite, no habilita papeleo vencido o sin timestamp válido y
  limpia el handle y las filas al preparar un trámite nuevo.
- **Título observado**: `DepositoRecibido.titulo_observado` es el valor
  leído del ítem. El alias `titulo` se conserva una versión como
  deprecado; el input nuevo nunca acepta `titulo`.
- **Límite de papeleo**: `POST /deposito` responde `404` si no hay ficha
  vigente y `409` si el trámite no coincide.
- **Reporte del userscript fail-closed**: sin título esperado no reporta
  el handle. Los reintentos de red usan el mismo payload congelado y el
  mismo `tramite_id`, con un máximo de tres intentos.

### v1.12.0 (2026-10-30 — hora de Perú en el papeleo)

- **El timestamp se normaliza a `America/Lima`** (AUD-32): el userscript
  reporta hora de pared del Perú. Antes enviaba UTC, 5 horas adelantado y
  con cambio de día después de las 19:00. En la API, un timestamp sin
  offset se interpreta como Lima y uno con offset se convierte. HORA,
  DD/MM/AA, AÑO y la fecha del documento ya no dependen de la zona del
  navegador ni del servidor.
- Sin cambios de forma: solicitudes y respuestas conservan sus campos;
  solo cambia el valor que llega a las columnas de fecha y hora.

### v1.11.0 (2026-10-30 — endurecimiento del acceso y del cupo)

- **El control de acceso cubre toda la API** (antes solo el buzón): un
  peer fuera del loopback recibe `403` en `POST /validar`,
  `POST /constancia` y `POST /fila-registro` si no hay
  `VISTOBUENO_API_TOKEN` configurado o el header `X-VistoBueno-Token` no
  coincide. El despliegue local (SPA + userscript contra `127.0.0.1`)
  no cambia.
- **Chequeo del header `Host`** (AUD-28): `400` para cualquier `Host` que
  no sea de la máquina local. Cierra el DNS rebinding en todos los
  navegadores. `VISTOBUENO_HOSTS` permite sumar dominios.
- **Bind local por defecto**: `python -m validator.api` escucha en
  `127.0.0.1` (`VISTOBUENO_HOST` para exponerlo) y arranca con
  `proxy_headers=False`. La app `nix run .#serve` agrega
  `--no-proxy-headers`: un `X-Forwarded-For` ya no puede falsificar el
  peer.
- **Cupo adaptativo por CPU** (AUD-12): reemplaza la ventana fija de 60
  peticiones por un presupuesto de segundos de trabajo medidos. Se
  ajusta solo a la velocidad del equipo. `VISTOBUENO_RATE_LIMIT_MAX`
  reactiva el modo anterior.
- **La fila del registro se neutraliza en la fuente**
  (`DatosConstancia.fila_registro`): el formato `json` por defecto ya no
  devuelve un título con prefijo de fórmula crudo.
- Versión del endpoint: `1.10.0` → `1.11.0`. Un cliente remoto sin
  token ahora recibe `403` (cambio intencional de seguridad).

### v1.10.0 (2026-10-28 — auditoría de comportamiento: contrato de la ficha)

Endurecimiento del contrato de la ficha de depósito. La forma de las
respuestas no cambia.

- **`detectado=true` implica valor utilizable** (AUD-25, AUD-26): si el
  motor captura un valor vacío (`""`, `"   "`, `[]`) o un valor con la
  forma equivocada (`dc.date.issued` que no sea un año **desnudo**: un
  texto como "..., Trujillo 2024" no cuenta), la API lo degrada a
  `detectado=false`, `valor=null` y `pagina=null`. El operador lo
  teclea en la pantalla de ficha en vez de pre-llenar el formulario
  oficial de DSpace con un dato inservible.
- El motor (Int3) sigue siendo quien captura. AUD-24 a AUD-27 quedaron
  cerrados en el PR #75: el valor correcto viaja con `detectado=true` sin
  tocar la API.
- Criterios de aceptación de Int3 en `tests/test_captura_ficha.py` y en
  `tests/test_constancia.py` (`TestConstanciasConCapturaReal`); ya no
  tienen `xfail`.

### v1.9.0 (2026-10-28 — auditoría de comportamiento: acceso local y límite)

Endurecimiento del contrato, sin romper la forma de las respuestas.

- **El buzón solo se sirve desde el loopback** (AUD-09): los cuatro
  endpoints (`POST/GET /ficha-pendiente`, `POST/GET /deposito`) responden
  `403` a cualquier petición que no venga de `127.0.0.1`/`::1`. La ficha
  travela datos personales del estudiante y la ranura es de "última gana".
- **Token compartido opt-in**: con `VISTOBUENO_API_TOKEN` definido, un
  peer remoto entra al buzón solo si envía el header `X-VistoBueno-Token`
  (comparación en tiempo constante). El loopback no lo necesita: siempre
  habla con `127.0.0.1`, así que la SPA y el userscript funcionan sin
  cambios.
- **Límite de peticiones** sobre `POST /validar` (AUD-12): ventana fija
  por IP, `429` con `Retry-After`. Configurable con
  `VISTOBUENO_RATE_LIMIT_MAX` (default 60) y
  `VISTOBUENO_RATE_LIMIT_VENTANA_SEG` (default 60); `0` lo desactiva. En
  el despliegue local el límite es **por máquina**, no por persona:
  todos los clientes comparten `127.0.0.1`. Para una tanda de
  validaciones, sube `VISTOBUENO_RATE_LIMIT_MAX`.

### v1.8.0 (2026-10-28 — auditoría de comportamiento: contrato de upload)

Cambio de comportamiento, sin romper el contrato: ningún campo de la
respuesta desaparece ni cambia de tipo.

- **El depósito automático en DSpace queda deprecado** (decisión del
  equipo). `POST /validar` ya **no** abre ninguna conexión con DSpace: el
  campo `depositar=true` responde `deposito.estado = "deshabilitado"` con
  la nota del flujo vigente (ficha → buzón → userscript; el archivo lo
  adjunta el encargado). Los campos de metadatos `titulo`, `autores`,
  `asesor`, `resumen` y `palabras_clave` se conservan, ya no se usan y
  quedan marcados como deprecados. El módulo `validator/dspace.py` se
  conserva como evidencia de la Actividad 10, pero no se invoca desde la
  API.
- **Nuevo MIME aceptado**: `application/zip` para archivos `.docx` (un
  DOCX es un paquete ZIP y algunos clientes lo envían así; AUD-13). La
  puerta real sigue siendo la extensión `.docx` más la firma `PK`.

### v1.7.0 (2026-10-19 — Semana 8: ficha de depósito y buzón)

Ficha de depósito y mecanismo de comunicación con el userscript que
rellena el formulario oficial de DSpace. Cambio aditivo: ningún campo
existente desaparece ni cambia de tipo.

- **Nuevo objeto `ficha_deposito` en la respuesta** (`null` salvo con
  semáforo `verde`): `extraidos` (8 claves acordadas con el motor) +
  `manuales` (4 claves que el operador llena en pantalla; `matricula` y
  `renati.author.dni` aceptan lista alineada por autor). Los extraídos
  los publica el motor (`reglas_ficha.yaml`, diseño 17, entrega de
  Int3): 7 campos capturados; `renati.juror` viaja `detectado=false`
  (viabilidad negativa documentada).
- **Nuevos endpoints del buzón**: `POST/GET /ficha-pendiente` y
  `POST/GET /deposito` (una ranura, TTL de 1 hora, "última gana").
- **Nuevos endpoints del papeleo**: `POST /constancia` (descarga del
  Modelo B lleno, una por autor, índice 0-based) y `POST /fila-registro`
  (filas TSV en el orden de columnas del registro; con `?formato=tsv |
  csv | xlsx` devuelve un archivo descargable — revisión del PR #55,
  hallazgo 11). Configuran `VISTOBUENO_FIRMA` y opcionalmente
  `VISTOBUENO_PLANTILLA_CONSTANCIA`.
- **Ensayo general de un comando** (revisión del PR #55, hallazgo 10):
  `nix run .#test-ficha-deposito` corre el flujo completo contra el mock
  de DSpace y verifica el papeleo de punta a punta.
- **Invariante de seguridad**: el buzón no emite cabeceras CORS (con
  test que lo protege contra regresiones).
- Contexto y decisiones: `docs/PLAN_FICHA_DEPOSITO.md` (v0.2, congelado);
  hallazgos del formulario real en `docs/DSPACE_API.md` §11.
- `docs/openapi_spec.json` regenerado (el CI verifica el drift).

### v1.6.0 (2026-10-14 — Semana 7, actividad 10: depósito en DSpace)

Exposición del depósito en el repositorio institucional como opt-in del
operador. Cambio aditivo: ningún campo desaparece ni cambia de tipo.

- **Nuevo campo de formulario `depositar`** (`bool`, default `false`):
  opt-in del operador para depositar el documento validado en DSpace.
  Solo se intenta con semáforo `verde`; el ítem entra a la cola de
  aprobación de la sede (workflow de DSpace), nunca se publica directo.
- **Nuevos campos de formulario opcionales de metadatos**: `titulo`,
  `autores` (separados por `;` o saltos de línea), `asesor`, `resumen` y
  `palabras_clave` (separadas por `;` o `,`). Se envían como metadatos
  Dublin Core del ítem (`dc.title`, `dc.contributor.author`,
  `dc.contributor.advisor`, `dc.description.abstract`, `dc.subject`).
- **Nuevo objeto `deposito` en la respuesta** (`estado` + `detalle`),
  misma forma que `notificacion`. Estados: `enviado | fallo |
  sin_solicitud | no_apto | deshabilitado`, con sugerencias de UI en la
  sección "Depósito en DSpace".
- **Best-effort total**: un fallo del depósito (conexión, credenciales,
  `422` del formulario) nunca cambia el código HTTP; el motivo técnico
  viaja en `deposito.detalle` para el personal del repositorio.
- **Escáner de secretos ampliado** (pre-commit + CI): cubre
  `VISTOBUENO_DSPACE_PASSWORD` y `VISTOBUENO_DSPACE_USER`.
- `docs/openapi_spec.json` regenerado (el CI verifica el drift).
- Versión del endpoint: `1.5.0` → `1.6.0`.

### v1.5.0 (2026-10-09 — Semana 7, revisión integrada, hallazgos B3/B4)

Endurecimiento del flujo de notificación tras la auditoría de la Semana 7.
Cambio aditivo: ningún campo desaparece ni cambia de tipo.

- **`notificacion.detalle` ahora también se llena con `estado` `"deshabilitado"`**
  (hallazgo B3): nota de configuración que indica cómo habilitar el
  servidor (`VISTOBUENO_NOTIFICACIONES=1` y `VISTOBUENO_SMTP_HOST`). Antes
  el estado `deshabilitado` era el default real del servidor pero la
  respuesta no traía ningún dato: "casilla marcada → 200 OK → nada" era
  indistinguible de un envío silencioso.
- **`VISTOBUENO_NOTIFICACIONES` acepta `1`/`true`/`yes`** (hallazgo B4),
  igual que `VISTOBUENO_SMTP_STARTTLS`. Antes solo aceptaba el literal
  `1`: poner `true` dejaba el envío apagado sin error visible.
- **Best-effort total en el envío** (hallazgo B5, sin cambio de contrato):
  la plantilla y las cabeceras del correo se arman dentro del manejo de
  errores; ningún fallo del armado (p. ej. CR/LF en el nombre del archivo)
  puede romper la respuesta HTTP. El nombre se sanitiza en el Subject
  para impedir inyección de cabeceras.
- `docs/openapi_spec.json` regenerado (el CI verifica el drift).
- Versión del endpoint: `1.4.0` → `1.5.0`.

### v1.4.0 (2026-10-09 — Semana 7, paso 7 del plan de tipo de documento)

Refleja en el contrato los cambios del motor (pasos 1–6 del
`docs/PLAN_TIPO_DOCUMENTO.md`): aplicabilidad por tipo de documento y
detección del tipo. Antes de esta versión, una regla no aplicable salía
con `paso=true`, idéntica a una regla que pasó de verdad, y
`metadatos.reglas_evaluadas` reportaba el total del YAML (48) aunque solo
se evaluaran 46.

- **Nuevo campo `resultados[].aplicable`** (`bool`, default `true`):
  `false` marca reglas que no aplican al tipo de documento detectado
  (hoy, las estructuras de los otros tipos de tesis). No se excluyen de
  la respuesta: el frontend puede distinguir "aprobada" de "omitida".
- **Nuevos campos requeridos en `resumen`**: `total_evaluadas` y
  `reglas_no_aplicables`. `resumen.total` pasa a significar "reglas
  presentes en el YAML".
- **Cambio de semántica en `metadatos.reglas_evaluadas` (breaking)**:
  ahora vale las reglas realmente ejecutadas (p. ej. 46 para un plan
  cuantitativo), no el total del YAML. El nuevo campo
  `metadatos.reglas_totales` conserva el total (48).
- **Nuevos metadatos de tipo de documento** (derivados de la regla
  `deteccion_tipo_documento`): `tipo_documento_declarado`,
  `tipo_documento_inferido` y `tipo_documento_estado`
  (`vigente | sin_determinar | contradictorio`), para que el frontend no
  parsee texto libre.
- `docs/openapi_spec.json` regenerado (el CI verifica el drift).
- Versión del endpoint: `1.3.0` → `1.4.0`. **No es un cambio puramente
  aditivo**: `reglas_evaluadas` cambia de valor y `resumen`/`metadatos`
  ganan campos requeridos. El frontend actual no se rompe (sigue
  leyendo `resumen.total`, `paso` y `severidad`, que se conservan), pero
  los clientes que validen la forma del JSON de forma estricta deben
  actualizarse.

### v1.3.0 (2026-09-30 — Semana 5, Actividad 6)

- **Nuevo campo opcional `notificar`** (form, default `false`): opt-in del
  operador para el envío del correo de observaciones. Sin él no se abre
  conexión SMTP.
- **Nuevo campo en la respuesta `notificacion`**: `{estado, detalle}` con
  estados `enviado | fallo | no_solicitado | sin_correo | sin_observaciones
  | deshabilitado`. Con `fallo`, `detalle` expone el motivo técnico.
- **Envío best-effort cableado al flujo de validación**: requiere
  `notificar=true` + `correo` válido + semáforo `rojo` + notificaciones
  habilitadas en el servidor; un fallo SMTP jamás cambia el código HTTP.
- Nueva sección de documentación del comportamiento y de la configuración
  SMTP por variables de entorno.
- Ejemplo `curl` con `correo` + `notificar`.
- Versión del endpoint: `1.2.0` → `1.3.0` (cambio aditivo; el frontend
  existente no se rompe: `notificacion` tiene valor por defecto).

### v1.2.0 (2026-09-23 — Semana 4, cierre Actividad 5)

- **Nuevo campo opcional `correo`** (form field): formato validado con
  `email-validator`; inválido → `422` con mensaje en español. Vacío o
  ausente se trata como `None` (retrocompatible).
- **Validación de magic bytes**: el archivo debe comenzar con la firma ZIP
  `PK\x03\x04`; si no, `422` antes de procesarlo.
- **Documentación de errores 400 / 422** que faltaban: nombre de archivo
  vacío, cabecera ZIP inválida, ZIP sin `word/document.xml` (`KeyError`),
  estructura DOCX inválida (`ValueError`), correo inválido.
- **Tabla de códigos de estado** actualizada: agregado `400` y desglose de
  los distintos `422`.
- **Tipos MIME aceptados**: documentado `application/octet-stream` además
  del MIME oficial de OOXML.
- Ejemplo `curl` con campo `correo`.
- Lectura del upload limitada a 10 MB + 1 byte: el `413` ya no reporta
  "Tamaño recibido" (cambio solo del texto del mensaje).
- Ejemplos de respuesta sincronizados a 48 reglas (antes decían 31).
- Versión del endpoint: `1.1.0` → `1.2.0` (cambio aditivo, sin romper
  clientes existentes).

### v1.1.1 (2026-09-15 — Semana 4, nota F5)

- Sin cambios de campos en el contrato (las llamadas son idénticas).
- Fuente de reglas: la API carga `reglas_unt.yaml` (DSL, 48 reglas) desde la
  F5, en lugar del YAML legacy `unt_format_rules_schema.yaml`.

### v1.1.0 (2026-09-09 — Semana 3)

- Estado: **Implementado** (antes: Diseño)
- Corregido ejemplo 500 para reflejar comportamiento real (incluye tipo de excepción)
- Documentación del flujo completo en `docs/FLUJO_API.md`

### v1.0.0 (2026-09-02 — Semana 2)

- Estado: Diseño
- Contrato inicial del endpoint `POST /validar`
- Modelos Pydantic DTO con campos en español
- Ejemplos JSON para todos los códigos de respuesta


## Configuración local del operador

La pantalla de carga abre **Configuración** en el mismo origen de la API.
La API exige un cliente y un host locales y la cabecera
`X-VistoBueno-Configuracion: 1`. Las operaciones de escritura requieren
además un `Origin` que coincida con el de la aplicación.

| Operación | Comportamiento |
|---|---|
| `GET /configuracion` | Devuelve el catálogo `campos` y los estados `firma_lista`, `modelo_listo`, `requiere_recuperacion` y `reinicio_pendiente`. Incluye `vigencias_activas` en segundos. |
| `POST /configuracion/recuperar` | Respalda el archivo local dañado y restaura los valores predeterminados. Conserva el Modelo B cargado si sigue siendo válido. Si el archivo está sano, deja los ajustes intactos. |
| `PATCH /configuracion` | Guarda un objeto con nombres de ajustes y valores de texto. Envía `null` para quitar un valor guardado. |
| `POST /configuracion/modelo-b` | Recibe el Modelo B oficial como `archivo` en un formulario multipart. Verifica todos los campos que el generador debe poder rellenar y guarda una copia local. |

Los valores del entorno tienen prioridad. Los ajustes de vigencia se
aplican al reiniciar. La vigencia del trámite debe ser al menos igual a
la del autorrelleno. La dirección de Ollama debe tener un puerto válido
si especifica uno. El catálogo señala los ajustes de arranque,
compilación y DSpace REST retirado. Los valores de credenciales siempre
se omiten en la respuesta. Las cuatro operaciones devuelven el mismo
catálogo cuando terminan correctamente.
