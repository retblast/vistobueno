# VistoBueno

Web app de la **Facultad de Educación y Ciencias de la Comunicación (FECyC), Universidad Nacional de Trujillo (UNT)** para que estudiantes suban su tesis (DOCX o PDF) y reciban validación automática contra las directivas de formato de la universidad, antes de la entrega formal.

El nombre viene directo del corazón del producto: el semáforo verde ("visto bueno") que le dice al estudiante que puede entregar, sin depender de que un asesor revise el formato a mano.

## Objetivo

- El usuario sube un archivo DOCX (máximo 10 MB).
- El backend analiza el archivo contra un conjunto de reglas de formato (márgenes, tipografía, interlineado, estructura, numeración, etc.).
- Si todo pasa: luz verde, el usuario puede entregar.
- Si algo falla: se muestra un cartel simple (si es poco) o un reporte detallado (si hay varios problemas).
- El operador puede indicar (opcional) el correo del estudiante y solicitar el envío de las observaciones; el reporte informa el estado del envío (`enviado`, `fallo` con detalle técnico, `sin_correo`, `no_solicitado`, `sin_observaciones` y `deshabilitado` con nota de configuración para administradores; sin badge en los dos últimos cuando no hay detalle).
- El reporte incluye una sección **"Cómo preguntar a una IA"**: por cada problema detectado, un prompt ya armado que el estudiante puede copiar y pegar en cualquier LLM externo (ChatGPT, Claude, etc.) para corregirlo, incluyendo el fragmento de la directiva relevante como contexto. Además, un **prompt único** reúne todos los prompts visibles en una sola instrucción numerada (con su categoría) y se copia al portapapeles de una vez, con vista previa desplegable.
- El **encargado** (operador del repositorio) puede, opcionalmente, pedir a un **módulo de IA local** que **explique y priorice** los fallos del reporte. Es advisory: nunca cambia el semáforo (ver "Módulo de IA").

## Validación determinista + asistente de IA (advisory)

El **semáforo** y las reglas de formato son **100% deterministas**: medibles
directamente desde el archivo (número, booleano, string exacto), sin "juicio" de
un modelo. Eso no cambia.

Sobre esa base existe un **módulo de IA local y opt-in**, que es un asistente
**del encargado** (no del estudiante):

- Corre **bajo demanda** (botón), nunca dentro de `POST /validar`.
- LLM **local** (Ollama): las tesis no salen del servidor.
- Su salida es **advisory**: se modela con tipos propios y **jamás** toca el
  semáforo ni produce `RuleResult`.
- Sin `OLLAMA_URL` el módulo queda **deshabilitado** (la API responde 503 y el
  frontend muestra el botón apagado), igual que la notificación SMTP.

El LLM **externo** sigue usándose **en tiempo de diseño** (convertir el manual
de formato a YAML). La sección "Cómo preguntar a una IA" del reporte sigue
siendo **generada por template**, no por un LLM en el momento.

Ver `docs/diseno/16_modulo_ia.md` (diseño) y `docs/HANDOVER_API_IA.md`
(contrato de la API).

## Arquitectura

```
┌─────────────┐     ┌────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│   Archivo   │ --> │   Extractor     │ --> │  Motor de reglas  │ --> │  Agregador de     │
│  DOCX/PDF   │     │ (normaliza el   │     │  (determinista,   │     │  reporte + prompts │
│             │     │  documento)     │     │  YAML/JSON)       │     │  "cómo preguntar"  │
└─────────────┘     └────────────────┘     └──────────────────┘     └──────────────────┘
```

### 1. Extractor

Convierte el archivo subido en una representación normalizada e independiente del formato de entrada (DOCX o PDF), con datos como: fuente y tamaño por párrafo, interlineado, márgenes de página, alineación, estructura de secciones/capítulos, presencia de portada/índice/numeración.

- **DOCX**: `python-docx` para estilos y estructura semántica; XML crudo (`lxml`) para detalles que `python-docx` no expone directamente (ej. numeración de página).
- **PDF**: `PyMuPDF` (fitz) para posición, fuente y tamaño de cada span de texto, y cálculo de márgenes reales a partir del bounding box del contenido contra el tamaño de página.

### 2. Esquema de reglas (YAML/JSON)

Las directivas de formato viven en un archivo de configuración separado del código (no hardcodeadas). Ver `unt_format_rules_schema.yaml` para el esquema real y completo (44 reglas, 32 con mecanismo verificable ejecutable).

### 3. Motor de reglas

Cada regla es una función pura: recibe el documento normalizado y el parámetro de la regla, devuelve un resultado estructurado (`RuleResult`: rule_id, passed, severity, message, expected, found, location).

### 4. Agregador de reporte

- Si todos los `RuleResult` con `severity="error"` pasan → luz verde.
- Si no → reporte agrupado por categoría (márgenes, tipografía, estructura, citas, etc.), con opción de vista simple (cartel) o detallada.
- Por cada `RuleResult` fallido, genera un bloque "cómo preguntar a la IA" con el prompt armado y la referencia a la directiva aplicable. La etiqueta distingue la procedencia declarada (cita literal, paráfrasis, localizador, plantilla institucional, calidad técnica, matriz interna o norma institucional); el origen es interno del motor y no se expone en la API.

## Generación del esquema de reglas a partir del reglamento oficial (tiempo de diseño)

Proceso puntual, no parte del flujo de producción:

1. Se le pasa el PDF/DOCX del reglamento oficial de formato de tesis de la universidad a un LLM externo.
2. Se le pide que proponga un borrador de reglas en el formato YAML de este proyecto, citando de qué parte del reglamento sale cada una.
3. Un humano revisa, corrige y confirma el YAML final.
4. Ese YAML pasa a ser la fuente de verdad que consume el motor de reglas.

Este proceso se puede repetir cada vez que cambie el reglamento, sin tocar el código del backend.

## Reglas generadas a partir del reglamento real (UNT — FECyC)

Se generó `unt_format_rules_schema.yaml` a partir de: `MANUAL REVISADO TERCERA VERSION OBSERVACIONES 11-07-2025.docx` y las 5 plantillas oficiales por programa. La comparación entre plantillas confirmó que **el formato es idéntico entre todos los programas** (mismos márgenes, fuente, interlineado, estructura de secciones); solo varía texto de carátula dependiente del programa (nombre de escuela/programa, mención, texto de "optar título"). Esto significa que el validador puede usar un **esquema de reglas único**, no uno por programa.

Cubre: papel/márgenes, fuente y tamaños (cuerpo y carátula), interlineado, alineación, numeración de página (romanos en preliminares, arábigos desde Introducción), sangría, estructura obligatoria de secciones para los tres tipos de trabajo (Cuantitativo, Cualitativo, Revisión de la Literatura) más Proyecto de Investigación y Suficiencia Profesional, y la validación de la línea de investigación de la carátula contra el catálogo oficial del RCU-N°220-2022/UNT.

La regla de autores de carátula (`caratula_autores_mayusculas_sin_negrita`) revisa **todos** los nombres hasta «ASESOR(A):», excluye las líneas ORCID (con o sin la palabra `orcid` cuando el código va entre paréntesis) y decide la capitalidad sobre el nombre completo aunque Word lo parta en varios runs. La negrita se mide run por run. Límite conocido: si el ORCID va pegado al nombre en el mismo párrafo, ese párrafo se descarta entero; la captura `ficha_autores` sí sabe recortarlo. Se mantiene el criterio `EVALUADO` de mayúsculas y minúsculas (no «todo en mayúsculas») hasta que biblioteca resuelva la discrepancia con el manual.

Las 32 reglas con mecanismo verificable fueron evaluadas end-to-end contra las 5 plantillas oficiales: **27/32 PASS** (idéntico en las 5). Los 5 FAIL restantes son desvíos reales documentados (no bugs del evaluador): tamaños de fuente en carátula, aplicabilidad de estructura por tipo de trabajo (cuantitativo/cualitativo/revisión), y los 3 índices separados que el manual exige pero ninguna plantilla implementa.

### Fuera de alcance del MVP (decisión explícita, no olvido)

- **Mínimo de referencias bibliográficas según tipo de investigación** (20 para Cuantitativo/Revisión, 30 para Cualitativo): requiere saber el tipo de trabajo, y aún no se definió cómo determinarlo (¿lo declara el usuario al subir?, ¿se detecta por encabezados únicos de sección?). Queda pendiente para después del MVP.
- **Anexos obligatorios por tipo de trabajo** (matriz de consistencia, consentimiento informado, declaración jurada, etc.): depende de la misma decisión de tipo de investigación que el punto anterior. Fuera del MVP por ahora.
- **Validación de texto de carátula dependiente del programa** (ej. "AUTORA" vs "AUTOR(A)", línea de "Mención" solo en Tecnología Educativa): detectado en la comparación de plantillas pero sin regla formal aún — necesitaría una tabla programa → texto esperado, no una regla genérica.
- **Sangría de primera línea (1.27 cm)**: el manual la exige; las plantillas usan 708/709 twips (~1.25 cm), no 720. Desde 2026-10-12 la regla admite una `tolerancia: 12` twips (acepta 1.25 cm). Ver decisión de severidad abajo.
- **Márgenes en twips**: 2.5 cm son 1417.32 twips y 3.0 cm son 1700.79. Word guarda el entero próximo (1418 y 1701) o el truncado (1417 y 1700). La regla compara contra el valor exacto con `tolerancia: 1` twip: acepta esos enteros y rechaza un valor fuera de la cuantización. Si dos valores distintos redondean al mismo «2.50 cm», el reporte muestra ambos en twips para que el error no parezca una contradicción.

### Decisión tomada (2026-09-01): 3 reglas bajadas de `error` a `warning`

`caratula_titulo_trabajo_tamano` (14pt manual vs 13pt plantillas), `caratula_optar_grado_tamano` (13pt manual vs 12pt plantillas) y `sangria_parrafo` (720 twips manual vs 708/709 twips plantillas): las 5 plantillas oficiales de la universidad se desvían del texto del manual de forma unánime en estos tres puntos. Hasta que la universidad confirme cuál valor es el correcto, el validador no bloquea la entrega por esto — el reporte lo sigue mostrando como advertencia. Cambio aplicado en `unt_format_rules_schema.yaml`. (Desde 2026-10-12 `sangria_parrafo` además admite `tolerancia: 12` twips, así que los 708/709 de las plantillas ya no se reportan; sigue en `warning`.)

### Reglamentos RCU leídos vía OCR (2026-09-02)

Ambos reglamentos en PDF escaneado estaban pendientes de OCR (ver README anterior y anotaciones obsoletas del YAML). Ya se les extrajo texto con el script `scripts/ocr_pdfs.py` (motor híbrido PyMuPDF + tesseract), y el resultado quedó en `recursos/ocr/*.txt`:

- `RCU-N-274-2022-UNT.txt` — Reglamento N° 007-2022-UNT/URA (Reglamento General de Otorgamiento de Grados Académicos y Títulos Profesionales). Es un reglamento de **procedimientos administrativos** de graduación/titulación, no de formato DOCX. Su único aporte a la validación es el **Anexo 5** (esquemas de proyecto/informe de investigación y de artículo científico), que se registró como **no determinista** (ver `unt_format_rules_schema.yaml` → `no_deterministas`).
- `RCU-N-220-2022-UNT-LINEAS DE INVESTIGACION.txt` — catálogo de líneas de investigación (Tablas 1, 2 y 3: consolidadas, por consolidar y emergentes). La hipótesis previa de estructura **"código - nombre" quedó descartada**: las líneas van por número correlativo + nombre, sin código alfanumérico. La lista oficial alimenta la nueva regla `caratula_linea_investigacion`, que valida que la línea declarada en la carátula sea una de las aprobadas por el RCU-220. El catálogo se coteja con el **párrafo completo** del valor, así que una línea válida partida en varios runs no da falso rojo; la exigencia de letras mayúsculas y minúsculas (manual, párr. 181) se sigue midiendo por run. Desde 2026-11-26 la misma regla exige además ese patrón mixto, y `alineacion_caratula_todos_elementos` comprueba el centrado de su etiqueta y su valor; `caratula_ciudad_pais_negrita` mide la línea de ciudad real con el mismo patrón mixto.

## Motor de reglas (re-arquitecturado — reemplaza al prototipo `eval_checks2.py`)

> **Dos formatos de reglas coexisten (ver [`docs/DSL.md`](docs/DSL.md)):**
> - `unt_format_rules_schema.yaml` — formato **legacy** (checks con
>   `mecanismo_verificable`). Es la fuente histórica (Semana 2); la API ya no lo
>   carga.
> - `reglas_unt.yaml` — formato **DSL** (autómatas/analizadores), **56 reglas**:
>   las 32 legacy migradas (F1) + 9 reglas antes no-deterministas mecanizadas
>   a mano en la F3 (tokenizer + analizadores de conteo/lista/hipervínculo)
>   + `indice_paginas_separadas` (paginación real por `w:lastRenderedPageBreak`)
>   + encabezados/pies, notas al pie (F2 ítems 1-3) + `indice_apunta_secciones`
>   e `indice_numeracion_jerarquica` (F2 ítems 11-12, índice de contenidos)
>   + `track_changes_sin_resolver` (control de cambios pendiente, `w:ins`/`w:del`).
>   **Es el que carga la API** (`validator/api.py`, desde la **F5**, Semana 4).
>   `fuente_principal` comprueba Times New Roman en la prosa de la carátula,
>   los preliminares, el cuerpo, las referencias y los anexos. Excluye las
>   tablas, los títulos de sección, los captions y las entradas del índice.
>   El motor legacy comprueba la fuente del cuerpo.
>   Las reglas del índice comprueban títulos en los preliminares y leen
>   las entradas guardadas por el índice automático de Word.
> - `reglas_unt_pendientes.yaml` — las **5 estructuras que faltan** (proyecto
>   cuantitativo/cualitativo, informe cuantitativo/cualitativo y trabajo de
>   suficiencia profesional), con `deteccion_tipo_documento` incluida.
>   **La API no lo carga**: están implementadas pero sin probar contra
>   documentos reales, porque la facultad no tiene plantillas de esos 5 tipos.
>   Meterlas en producción haría que la suite midiera algo que nadie verificó.

```
validator/
  __init__.py         # Docstring del paquete
  models.py           # RuleResult (dataclass), Severity (Enum)
  extractor.py        # Abre .docx, extrae XML (ExtractedDocx)
  checks.py           # Checks individuales (xpath, atributos, regex)
  engine.py           # Carga YAML, corre reglas, arma reporte
  prompts.py          # Generador de prompts "cómo preguntar a una IA"
  llm.py              # Cliente LLM local (OllamaClient + StubLLM)
  asistente.py        # Módulo de IA: explicar/priorizar (advisory, Funcionalidad 2)
  cli.py              # CLI de referencia
  exportador.py       # Exporta el reporte a Markdown y PDF
  api.py              # FastAPI endpoint POST /validar
  api_models.py       # Pydantic DTOs (ValidarResponse, etc.)
  tokenizer.py        # Análisis léxico DSL (TITULO, PARRAFO, etc.)
  analizadores.py     # Analizadores de hoja (XML, regex, lista, imagen)
  automata.py         # DFA, GramaticaEstructura, PDA
  compilador.py       # CompilerDSL: YAML → analizadores → RuleResult
  dsl_check.py        # Linter del DSL (valida config al cargar)

tests/
  test_api_contract.py      # Tests de contrato para la API
  test_dsl.py               # Tests del DSL (DFA, gramática, compilador)
  test_f2_automatas.py      # Tests F2: tokenizer, PDA, automata_pila
  test_f3_mecanizacion.py   # Tests F3: reglas no deterministas
  test_f4_ingenieria.py     # Tests F4: linter, cache, traza
  test_t2_linter.py         # Tests T2: endurecimiento del linter (pruebas "antes" y nuevos controles)
  test_paridad_formatos.py  # Paridad legacy vs DSL
  test_propiedad.py         # Tests de propiedad (factory + mutaciones)
  test_exportador.py        # Tests de exportación a Markdown/PDF
  test_llm.py               # Tests del cliente LLM (StubLLM + MockTransport)
  test_asistente.py         # Tests del asistente IA (Funcionalidad 2)
  docx_factory.py           # Factory determinista de DOCX
  _docx_builder.py          # Builder interno de DOCX
  _mutations.py             # Mutaciones sincronizadas con reglas_unt.yaml
  _xml_constants.py         # Constantes XML para el builder

scripts/
  eval_contra_plantillas.py       # Evaluación batch contra plantillas
  generate_openapi.py             # Genera la especificación OpenAPI (docs/openapi_spec.json)
  evaluar_paridad_plantillas.py   # Paridad legacy vs DSL (recursos/)
  migrar_legacy_a_dsl.py          # Migra YAML legacy → DSL
  ocr_pdfs.py                     # OCR de reglamentos escaneados

reglas_unt.yaml            # Reglas en formato DSL (56 reglas) - lo carga la API
reglas_unt_pendientes.yaml # 5 estructuras implementadas y sin probar (no lo carga la API)
reglas_dsl_ejemplo.yaml    # Ejemplo de reglas DSL
```

**Filtro de severidad**: `engine.build_report(resultados, severities=["error"])` filtra el reporte detallado por severidad, pero el semáforo SIEMPRE se calcula sobre todos los `error` sin filtrar — un filtro de visualización nunca puede ocultar un bloqueo real de la entrega.

### Cómo correrlo

En Windows 11, instala Ubuntu en WSL2 y sigue la
[guía para la biblioteca](docs/INSTALACION.md#3-windows-11-con-ubuntu-en-wsl2).
La guía explica cómo crear el acceso directo, copiar el Modelo B que ya
tiene el operador y guardar la firma. También incluye un camino nativo
para comprobaciones técnicas.

```bash
nix develop   # entorno con todas las dependencias

# Requisito de versión: Python 3.14 o superior. El motor y los scripts usan
# la sintaxis `except Tipo, Tipo:` sin paréntesis (PEP 758), que solo es
# válida desde Python 3.14. El flake y la CI ya fijan esa versión; si
# ejecutas el paquete fuera de Nix, usa Python 3.14+.

# tests (vía nix run — recomendado)
nix run .#test -- tests/ -v

# tests (directo, requiere nix develop activo)
pytest tests/ -v

# API en desarrollo
nix run .#serve -- validator.api:app --reload
# Swagger UI: http://localhost:8000/docs

# API (directo). --no-proxy-headers: un X-Forwarded-For no puede
# falsificar el peer y saltar el control de loopback.
uvicorn validator.api:app --reload --no-proxy-headers

# validar un DOCX desde CLI (mismo YAML que usa la API)
python -m validator.cli tesis.docx reglas_unt.yaml

# solo errores bloqueantes
python -m validator.cli tesis.docx reglas_unt.yaml --severity error

# reporte completo en JSON (incluye "como_preguntar_a_una_ia")
python -m validator.cli tesis.docx reglas_unt.yaml --json

# `unt_format_rules_schema.yaml` es el esquema legacy: sirve para comparar
# con la versión histórica, pero NO reproduce lo que responde la API.

# exportar el reporte a Markdown o PDF (para la bitácora/entrega)
python -m validator.cli tesis.docx reglas_unt.yaml --formato markdown --salida reporte.md
python -m validator.cli tesis.docx reglas_unt.yaml --formato pdf --salida reporte.pdf

# exportar un reporte JSON preexistente
python -m validator.exportador reporte.json reporte.md
python -m validator.exportador reporte.json reporte.pdf

# evaluar un lote de plantillas/tesis de prueba
python scripts/eval_contra_plantillas.py unt_format_rules_schema.yaml ruta/a/plantillas/

# regenerar la especificación OpenAPI (docs/openapi_spec.json)
python scripts/generate_openapi.py

# calidad de ingeniería (lint, tipos y medición de cobertura)
ruff check validator/ scripts/ tests/
ruff format --check validator/ scripts/ tests/
mypy validator/ scripts/
pytest tests/ --cov=validator --cov-report=term-missing

# verificación completa (tests + lint del flake + tipos + cobertura)
nix flake check
```

La suite termina **en verde** (referencia en CI sobre `5dda06d`, sin
`recursos/`: `1083 passed, 9 skipped`; los `skipped` son tests que
necesitan esas carpetas, no fallos; ya no quedan `xfail` de la ficha) e
incluye los **tests de propiedad** (F6): un factory
determinista de DOCX (`tests/docx_factory.py`, descompuesto en
`tests/_xml_constants.py`, `tests/_docx_builder.py` y `tests/_mutations.py`;
este último **sincroniza sus mutaciones con `reglas_unt.yaml` al importar`)
genera un documento "bueno" (45 de 56 reglas evaluadas, 11 no aplicables) y
mutaciones de una sola propiedad
(`tests/test_propiedad.py`), verificando que un desvío mínimo invalida solo
su regla. Sobre eso, las **mejoras de ingeniería F4** agregaron: un **linter
del DSL** (`validator/dsl_check.py`) que valida la configuración al cargar
(regex inválida, comparaciones sin `esperado`, estados inalcanzables,
ciclos épsilon, **XPath no evaluable**, **claves de regla desconocidas**,
secciones mal escritas y **centinelas de tipo** `sin_determinar` /
`contradictorio`), **cache de consultas XPath** por documento y la
**traza del autómata** (`ruta_estados` / `ultima_ruta`).

## Stack técnico

- **Backend**: Python, FastAPI (validación de tipos vía Pydantic, encaja bien porque el trabajo es CPU-bound, no I/O-bound).
- **Frontend**: React.
- **Parsing DOCX**: `python-docx`, `lxml` para casos borde.
- **Parsing PDF**: `PyMuPDF` (fitz).
- **Config de reglas**: YAML (`pyyaml`).
- **Hosting**: on-premise en infraestructura de la universidad. Sin dependencias de servicios externos: el único LLM es **local y opt-in** (Ollama vía `OLLAMA_URL`), advisory y fuera del semáforo.
- **Frontend tooling**: Vite + React (`frontend/`).
- **Entorno de desarrollo**: Nix flake (`flake.nix`) — Python 3.14 + dependencias del motor + toolchain de OCR (`ocrmypdf`, `tesseract` con español, `poppler_utils`) + Node.js LTS (build del frontend) + tooling de calidad (ruff, mypy, pre-commit) y de exportación (markdown, WeasyPrint). Incluye `nix run .#test` (pytest), `nix run .#serve` (uvicorn) y `nix flake check` para verificación completa (tests + ruff + mypy + cobertura).

### Despliegue del frontend (`VITE_API_URL` y proxy)

El frontend llama a `POST /validar` con `API_BASE_URL = import.meta.env.VITE_API_URL || ''` (`frontend/src/App.jsx`).

| Entorno | Cómo llega al backend |
|---------|----------------------|
| **`npm run dev`** (desarrollo) | Proxy de Vite en `vite.config.js` enruta `/validar` → `http://localhost:8000`. El default `VITE_API_URL=''` (mismo origen) funciona sin configurar nada. |
| **`npm run preview` / build estático** | **No existe el proxy de Vite.** Hay que: (1) definir `VITE_API_URL` en tiempo de build hacia el origen de la API, o (2) servir el build detrás de un **reverse proxy** (nginx, Caddy, etc.) que enroute `/validar` al backend FastAPI. |
| **Build servido por FastAPI** | Si existe `frontend/dist/index.html` al arrancar, la API monta la SPA en `/` y comparte origen con `/validar`. Es el modo del lanzador de Windows (`docs/INSTALACION.md` §3.7). |
| **Build con API en otro origen** | `VITE_API_URL=https://api.tudominio.com npm run build` (o variable en CI). Ver `frontend/.env.example`. |

Con `VITE_API_URL` vacío, el build funciona si la SPA se sirve desde la misma API (**Build servido por FastAPI**) o desde un reverse proxy. En un despliegue estático sin proxy, las llamadas a `/validar` fallan con error de red y el UI muestra el error real con opción de reintentar. El reporte mock solo existe en desarrollo (`import.meta.env.DEV`); en producción nunca sustituye un fallo del backend. Errores HTTP con cuerpo JSON (`detail`) se muestran al usuario y tampoco se sustituyen por mocks.

## Operación en la biblioteca (flujo de ficha de depósito)

El flujo de depósito corre en la PC del operador contra la API local
(`uvicorn` hace bind a `127.0.0.1` por defecto: el loopback ES el control
de acceso del MVP; la frontera de confianza es el usuario del sistema
operativo). La app nunca escribe a la API de DSpace: el formulario
oficial construye todas las peticiones; el userscript solo teclea.

El flujo completo es:

1. El operador sube la tesis en la SPA y la API devuelve el reporte con la
   **ficha de depósito** (valores capturados del DOCX: título, autores,
   asesor, resumen, resumen en inglés, palabras clave, palabras clave en
   inglés, índice de contenidos, año, escuela y ORCID del asesor). Un campo
   solo viaja como `detectado=true` si su valor es utilizable: la API
   degrada a `detectado=false, valor=null` las capturas vacías o con la
   forma equivocada (por ejemplo, el asesor vacío o la línea de ciudad en
   vez del año) para que el operador las teclee.
2. En la pantalla de ficha el operador corrige los valores y completa los
   campos manuales (matrícula y DNI). Comprueba el ORCID del asesor y lo
   escribe si hace falta.
3. "Preparar depósito" publica la ficha en el **buzón** (una ranura en
   memoria, "última gana"). El trámite tiene dos ventanas: 1 hora para el
   **autorrelleno** (`VISTOBUENO_TTL_AUTORRELLENO_SEG`) y 24 horas de
   **retención** del trámite completo (`VISTOBUENO_TTL_TRAMITE_SEG`).
   Antes de publicar, VistoBueno verifica que la firma y el Modelo B estén
   listos. Durante la retención del trámite, puede volver a abrir la ficha
   del mismo DOCX en el mismo navegador para continuar. Si el buzón
   conserva un ítem archivado, reemplazarlo exige una confirmación.
4. En la pestaña de DSpace, el botón del userscript rellena el formulario
   oficial con los metadatos de la ficha. El resumen y las palabras clave
   en español y en inglés van en filas repetidas, cada una con su selector
   de idioma: el userscript fija `spa` o `eng` solo cuando el selector
   está vacío (la elección del operador no se pisa).
5. El **encargado adjunta el `.docx`** en ese formulario (el userscript no
   toca el selector de archivos).
6. El clic en **Depositar** queda registrado como hora del envío. No
   prueba que el ítem exista.
7. En la página del ítem (`/items/<uuid>`), el userscript muestra un panel
   de confirmación con el handle, el título y los autores observados. El
   operador lo revisa y pulsa **"Confirmar depósito archivado"**: esa
   atestación explícita es lo que habilita el papeleo. Si el título o los
   autores no coinciden con la ficha, el panel bloquea la confirmación y
   ofrece reportar la inconsistencia.
8. La SPA arma la constancia y la fila del registro con el estado canónico
   del servidor (ficha, handle y hora confirmados).

> El estado "archivado" es una **atestación del operador**, no un estado
> verificado por el servidor: la API no consulta DSpace. El click en
> "Depositar" y la confirmación son dos hechos distintos.

> El camino REST automático (`POST /validar` con `depositar=true`) queda
> **deprecado** desde la decisión del 2026-10-28: ya no abre ninguna
> conexión con DSpace. El módulo `validator/dspace.py` se conserva como
> evidencia de la Actividad 10, pero no se usa en producción.

### Requisitos

Para el uso diario, abra **Configuración** desde la pantalla de carga.
Allí puede guardar la firma, cargar el Modelo B y revisar los ajustes
avanzados. Vea la [guía de instalación](docs/INSTALACION.md#35-preparar-la-constancia-y-el-registro).

- Use la copia oficial del Modelo B que ya tiene el operador. También
  puede copiarla a `recursos/TESIS DIGITAL MODELO B-2026.docx`. Esta carpeta
  queda fuera de Git. Las plantillas de tesis se usan en pruebas técnicas.
- **Un solo worker**: el buzón de ficha vive en la memoria del proceso.
  Con varios workers, la ficha se publica en uno y se lee en otro → `404`
  silencioso. `uvicorn` sin `--workers` ya cumple (el default es 1).
- Variables de entorno:
  - `VISTOBUENO_FIRMA` — nombre del responsable para la columna **FIRMA**
    del registro. La API lo exige para generar el registro y la constancia.
    Las instalaciones anteriores pueden conservar `recursos/firma.txt`.
  - `VISTOBUENO_PLANTILLA_CONSTANCIA` — opcional, si la plantilla vive
    fuera de `recursos/`.
  - `VISTOBUENO_RATE_LIMIT_MAX` / `VISTOBUENO_RATE_LIMIT_VENTANA_SEG` —
    opcionales. Por defecto rige un cupo adaptativo por CPU (5 s de
    trabajo por minuto, medido en cada equipo). Al definir
    `VISTOBUENO_RATE_LIMIT_MAX` vuelve la ventana fija por IP
    (`0` la desactiva).
  - `VISTOBUENO_HOST` / `VISTOBUENO_HOSTS` — bind y hosts admitidos.
    Por defecto `127.0.0.1` y solo loopback/`localhost`; para exponer la
    API hay que definir `VISTOBUENO_HOST`, un token y el host del peer.
  - `VISTOBUENO_API_TOKEN` — opcional. Si se define, toda la API exige
    el header `X-VistoBueno-Token` a los peers remotos. Solo hace falta
    si la API se expone fuera de la máquina del operador.
  - `VISTOBUENO_RATE_LIMIT_CPU_SEG` /
    `VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG` — opcionales. Presupuestos de
    CPU por ventana (validación y papeleo). `0` desactiva el cupo.
- Userscript en Tampermonkey: crear un script nuevo y pegar el contenido
  de `tools/dspace-fill/dist/vistobueno-dspace-fill.user.js`. El script
  solo se conecta a `localhost` (`@connect localhost`) y **no necesita
  token**: siempre habla con `127.0.0.1`. Desde la versión 1.1.0 declara
  `@updateURL`/`@downloadURL`: Tampermonkey ofrece la actualización sola.
  Si el script se pegó a mano en una versión anterior, hay que pegarlo de
  nuevo (ver `docs/HANDOVER_DESPLIEGUE_MAQUINA_OPERADOR.md`).

### Control de acceso (toda la API)

La API maneja datos personales (DNI, ORCID, resumen), documentos
oficiales (constancias) y trabajo de CPU (validación). Por eso **todos
los endpoints rechazan con `403` toda petición que no venga de la
máquina local** (`127.0.0.0/8` o `::1`; auditoría 2026-10-26, AUD-09):
sin ese control, un `curl` desde otro equipo de la red podía validar,
leer la ficha o generar constancias. La SPA y el userscript corren en la
misma máquina, así que el flujo normal no cambia.

Además, se rechaza con `400` cualquier petición cuyo header `Host` no
sea `127.0.0.1`, `localhost` o `::1` (se ignora el puerto). Ese chequeo
cierra el **DNS rebinding** en todos los navegadores. `VISTOBUENO_HOSTS`
suma dominios propios si la API vive detrás de un reverse proxy local;
`*` desactiva el chequeo (no recomendado). El procedimiento de prueba
está en `docs/HANDOVER_DESPLIEGUE_MAQUINA_OPERADOR.md`.

Si algún día la API se expone fuera de la máquina (`VISTOBUENO_HOST` con
un bind no-loopback o un reverse proxy en otro host), el peer remoto
necesita **las dos cosas**:

1. `VISTOBUENO_API_TOKEN` definido, y el header `X-VistoBueno-Token` en
   cada petición (comparación en tiempo constante).
2. Su dirección o dominio en `VISTOBUENO_HOSTS`, para que el chequeo del
   `Host` lo acepte.

El chequeo del `Host` corre antes que el del token: un peer con token
válido pero `Host` no listado recibe `400`, no `200`. El loopback no
necesita ni el header ni la lista.

`python -m validator.api` arranca con `proxy_headers=False` y la app
`nix run .#serve` agrega `--no-proxy-headers`: un `X-Forwarded-For`
falso no puede reescribir el peer y saltar el control.

### Límite de peticiones de validación

`POST /validar` usa un **cupo adaptativo por CPU**: acumula los segundos
reales de trabajo de cada validación y los libera a razón de `5` s por
minuto. Una petición entra si la deuda está por debajo del presupuesto;
si no, responde `429` con `Retry-After`. El mismo presupuesto rinde ~83
validaciones seguidas en un equipo de 60 ms y ~20 en uno de 250 ms: se
ajusta solo, sin calibrar por hardware.

El presupuesto cubre **una tesis completa**: con las tesis reales del
corpus, una validación consume entre **1.5 y 3.8 s de CPU** (el coste
depende del documento y del estado del proceso), así que **una tesis y
dos consecutivas responden `200` siempre**, y una tercera recibe `429`
cuando las dos anteriores consumieron más de 5 s (lo normal). La carga
siguiente no queda bloqueada por la anterior, pero una ráfaga de tesis sí
se corta. `POST /asistente/explicar` consume el mismo cupo: valida el
DOCX con el mismo motor.

El coste que se cobra es **CPU del hilo que validó**, no la latencia: con
varias peticiones a la vez, la espera no cuenta como trabajo.

Como el cupo se consulta antes de validar, hay además una **cota de dos
validaciones simultáneas**: las peticiones que no caben reciben `429` con
`Retry-After`. Sin esa cota, una ráfaga paralela entraba entera (medido
con las tesis reales: 4 en paralelo consumieron 14.2 s de CPU y
bloquearon la carga siguiente 102 s). El papeleo tiene su propia cota,
también de dos operaciones a la vez.

El hueco de la cota cubre **solo el trabajo de CPU**: la espera al SMTP
del correo y la espera al LLM de `POST /asistente/explicar` no lo
retienen (las explicaciones con IA tienen su propia cota de dos). Por
eso una explicación en curso no deja `/validar` sin servicio.

`POST /constancia` y `POST /fila-registro` tienen su propio cupo (1 s por
minuto), porque generar DOCX/XLSX es más caro que validar. Se sube con
`VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG` y se desactiva con `0`: es la
salida de emergencia para el operador que necesita papelar sin cortes.

Se puede volver al límite anterior de ventana fija por IP definiendo
`VISTOBUENO_RATE_LIMIT_MAX` (peticiones por IP y ventana; `0` lo
desactiva), con `VISTOBUENO_RATE_LIMIT_VENTANA_SEG` para la ventana. En
ese modo el cupo de CPU no se cobra. En el despliegue local **el límite
es por máquina, no por persona**: todos los clientes locales comparten
`127.0.0.1` y, por lo tanto, el mismo cupo. Para una sesión de validación
por lotes, por ejemplo:

```bash
VISTOBUENO_RATE_LIMIT_MAX=300 nix run .#serve -- validator.api:app --reload
```

Ese modo legacy cubre `POST /validar`, no el papeleo: para un lote que
también genera constancias, sube el cupo de CPU en vez de usar el modo
legacy:

```bash
VISTOBUENO_RATE_LIMIT_CPU_SEG=20 \
VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG=20 \
  nix run .#serve -- validator.api:app --reload
```

El límite real de la red sigue siendo del reverse proxy: este control
protege el CPU del motor, no la red.

### Ejemplos de demostración (material de la actividad 14)

Hay un par de documentos de ejemplo **reproducibles** —uno conforme y
otro que incumple el formato— con las respuestas del validador
versionadas:

| Artefacto | Qué es |
|-----------|--------|
| `docs/ejemplos/doc_bueno.docx` | Documento conforme: `POST /validar` devuelve semáforo verde, 0 fallos |
| `docs/ejemplos/doc_malo.docx` | Documento con incumplimientos: semáforo rojo, 4 errores y 1 warning |
| `docs/ejemplos/respuesta_doc_bueno.json` · `respuesta_doc_malo.json` | Las dos respuestas, tal cual |
| `docs/ejemplos/GUIA_EJEMPLOS.md` | Qué se revisó en cada documento y qué resultado produce |
| `scripts/ejemplo_bueno_malo.py` | Generador del par (misma fábrica determinista que los tests) |
| `docs/REGISTRO_DOCUMENTOS_SEDE.md` | Propuesta de estructura para registrar los documentos que entregue la sede en el piloto: campos, estados, regla de privacidad y criterio de cierre |
| `docs/PILOTO_OPERADOR.md` | Kit del piloto: precondiciones, checklist de 11 pasos contra la instancia real, limitaciones conocidas, tabla de hallazgos y reversión |
| `docs/PLAN_LOTES_PRE_PILOTO.md` | Plan de trabajo previo al piloto por lotes, con el estado de cada uno y su compuerta |

El par es sintético: no hay datos de personas ni tesis reales, y se
regenera en cualquier máquina:

```
nix develop --command python3 scripts/ejemplo_bueno_malo.py
```

### Ensayo general (sin tocar la instancia real)

De un solo comando (revisión del PR #55, hallazgo 10):

```
nix run .#test-ficha-deposito
```

Valida el doc bueno del factory, publica la ficha, corre el userscript
real contra el mock de DSpace, confirma el depósito con la atestación del
operador en la página del ítem y genera constancia + registro
descargables. Salida esperada: "✅ FLUJO COMPLETO OK". La evidencia
(logs, archivos generados) queda en un tmp que el propio comando imprime.

Los dos comandos de ensayo (`nix run .#test-ficha-deposito` y `nix run
.#test-local`) levantan su propia API y su propio dev server, así que
necesitan puertos libres. Antes de arrancar, comprueban que lo estén y
**se detienen con un mensaje claro si no lo están**: nunca se reaprovechan
una API ajena por error. Para correrlos junto a otra instancia, se eligen
otros puertos:

```
VISTOBUENO_API_PUERTO=8020 VISTOBUENO_MOCK_PUERTO=8021 nix run .#test-ficha-deposito
VISTOBUENO_API_PUERTO=8020 VISTOBUENO_FRONTEND_PUERTO=5174 nix run .#test-local
```

Manual, para recorrerlo con calma: `nix run .#serve --
validator.api:app --port 8000` en una terminal, `nix run .#mock-dspace`
en otra (mock de las páginas de DSpace en `http://127.0.0.1:8080`) y el
checklist de 13 pasos de `tools/dspace-fill/dev/mock-dspace/README.md`.
El mock imita el DOM del formulario oficial; los comportamientos del
Angular real se validan en el piloto (borrador descartable, con el
operador presente). El kit del piloto está en `docs/PILOTO_OPERADOR.md`.

### Flujo real (contrato v1.14.0)

1. Validar el DOCX: con semáforo verde, la respuesta trae la ficha
   (`ficha_deposito`) con los valores detectados.
2. El operador revisa la ficha, completa los manuales (matrícula, DNIs,
   ORCID) y la publica al buzón (`POST /ficha-pendiente`). La API
   devuelve `tramite_id`, `revision`, `autofill_hasta` y `retenido_hasta`;
   la SPA conserva el `tramite_id` y la revisión para distinguir el
   trámite en vuelo.
3. En DSpace, el userscript pre-llena el formulario (toast con el
   resumen: lleno / a mano / sin dato) y corrige el nivel de acceso
   ("Acceso abierto"). Las filas repetibles se agregan y se quitan con
   los controles del propio widget de DSpace.
4. El operador arrastra el .docx, marca "Confirmo la licencia" y pulsa
   Depositar; el clic queda registrado como timestamp (hora de Perú).
5. En la página del ítem (`/items/<uuid>`), el panel del userscript
   muestra el handle, el título y los autores observados. El operador
   pulsa **"Confirmar depósito archivado"** y el userscript envía
   `POST /deposito` con `atestacion: "operador"`, la `revision_esperada`
   y la hora del clic. Sin esa atestación, la API responde `422`.
6. Con `tramite_id` + ficha + handle + timestamp:
   `POST /fila-registro` (filas TSV para pegar en el XLSX oficial — la
   app JAMÁS escribe el registro) y `POST /constancia` (una descarga por
   autor). La API comprueba que el depósito esté **confirmado y vigente**,
   que la ficha sea exactamente la canónica y que no haya una
   inconsistencia pendiente; el papeleo usa esos valores canónicos. Con
   `?formato=tsv | csv | xlsx`, `/fila-registro` devuelve el archivo
   descargable directo.

La API publica el ORCID del asesor como campo extraído y editable. Si falta
o no supera la validación del dígito de control, el operador puede completarlo
en la ficha.

Nota de seguridad operativa: los `.har` exportados del navegador traen
cookies, tokens y cuerpos POST completos (incluso con el export
"sanitized" de Chrome). Se manejan como secretos: canal privado,
extracción fuera del repo, destrucción posterior.

## Módulo de IA (asistente del encargado)

Módulo **local y opt-in** que ayuda al encargado a revisar, decidir y comunicar
el reporte. **Nunca toca el semáforo** ni produce `RuleResult`. Funcionalidades en alcance
(orden de implementación 2 → 3 → 5 → 1):

1. **Explicación y priorización** de los fallos del reporte.
2. Clasificación asistida del tipo documental (con confirmación humana).
3. Redacción de la observación para el estudiante (editable).
4. Validación semántica advisory (coherencia resumen↔contenido, etc.).

**Implementado (motor, rama `semana8-modulo-ia`)**: `validator/llm.py`
(`LLMClient` + `OllamaClient` + `StubLLM`) y `validator/asistente.py` (Funcionalidad 2:
`explicar_y_priorizar`), con tests sin red ni GPU. Los endpoints
`GET /asistente/estado` y `POST /asistente/explicar` están implementados
en `validator/api.py` (contrato v1.15.0 en `docs/CONTRATO_API.md`).
**Pendiente**: los botones del frontend (contrato en `docs/HANDOVER_API_IA.md`;
el botón de explicación necesita un plazo mayor que los 2 minutos de la
validación y debe reintentar ante un `429` leyendo `Retry-After`).

Configuración: `OLLAMA_URL` (habilita el módulo), `OLLAMA_MODEL` (por defecto
`qwen2.5:3b`; en GPU `qwen2.5:7b`) y `OLLAMA_TIMEOUT` (segundos). Sin
`OLLAMA_URL`, el módulo queda deshabilitado.

## Extensiones futuras (fuera de alcance por ahora)

- Checks semánticos con el mismo LLM local para lo que las reglas deterministas
  no capturan: coherencia del resumen, consistencia del estilo de citas,
  correspondencia índice↔títulos de capítulo.
- **RAG del reglamento** (consulta en lenguaje natural con cita textual) y
  **auto-fix** del DOCX: descartados por ahora (ver
  `docs/discusion_modelo_ia.md`).

## Estado actual

Motor de reglas de producción implementado y probado end-to-end (extractor + checks + engine + filtro de severidad + generador de prompts), validado contra un DOCX de prueba. La auditoría de comportamiento del 2026-10-26 encontró que las 5 plantillas oficiales fallan hoy por `palabras_clave_minimo` (rojo deliberado, decisión del 2026-11-08) y que los tests no replican su estructura real: el estado abierto y su criterio de aceptación están en `docs/HANDOVER_AUDITORIA_2026-10-26.md`. Los dos RCU escaneados fueron leídos vía OCR (2026-09-02) y quedaron reflejados en el YAML: la lista de líneas de investigación del RCU-220 alimenta la regla `caratula_linea_investigacion` y el aporte del RCU-274 (Anexo 5) se registró como no determinista.

**API FastAPI** implementada (`POST /validar`) con validación de entrada, manejo de errores, DTOs Pydantic y suite de tests de contrato (ver `docs/CONTRATO_API.md`). **Frontend React** integrado con el backend (`Upload.jsx`, `Report.jsx`, proxy de desarrollo y manejo de errores HTTP), con campo opcional de correo del estudiante y **opt-in de notificación por correo** (casilla `notificar` + badge de estado `notificacion` en el reporte, 6 estados incluido `deshabilitado` con nota de configuración para administradores), **depósito en el repositorio institucional DSpace deprecado** (decisión 2026-10-28: la app no escribe en la API de DSpace; el campo `depositar` se conserva pero ya no abre ninguna conexión — decisión vigente en el contrato v1.14.0, ver `docs/CONTRATO_API.md` y `docs/DSPACE_API.md`), **ficha de depósito y buzón de una ranura** (contrato v1.14.0: objeto `ficha_deposito` en la respuesta solo con semáforo verde —valores detectados del DOCX vía el diseño 17 + campos manuales del operador— y endpoints `POST/GET /ficha-pendiente` con trámite, revisión y dos ventanas —1 h de autorrelleno y 24 h de retención del trámite— · `GET /tramite` con la ficha canónica · `POST /deposito` que exige la atestación explícita del operador (`atestacion: "operador"`) y la `revision_esperada` · `POST /ficha-pendiente/reconciliar` y `POST /ficha-pendiente/inconsistencia`; el userscript 1.3.0 pre-llena el formulario oficial de DSpace (con el idioma por fila y el índice de contenidos), registra la hora del clic en Depositar y pide al operador confirmar el ítem en la página `/items/<uuid>`; plan congelado en `docs/PLAN_FICHA_DEPOSITO.md`), **constancia de depósito y fila de registro** (endpoints `POST /constancia` —Modelo B oficial lleno, una constancia por autor, MERGEFIELD reemplazados por texto plano— y `POST /fila-registro` —filas TSV en el orden de columnas del registro de la biblioteca; el XLSX oficial jamás se escribe desde la app), **pantalla de ficha de depósito en la SPA** (`FichaDeposito.jsx`: datos extraídos editables + matrícula y DNI alineados por autor, resguardo en `localStorage`, «Preparar depósito» al buzón, panel de espera con sondeo de `GET /tramite`, cotejo del título reportado contra la ficha —nunca se usa un handle a ciegas— y descargas de la constancia por autor, del paquete `.zip` y de la fila del registro en `.tsv`/`.csv`/`.xlsx`), **zona de carga con estados explícitos** (vacío, seleccionado, inválido, procesando y error de servidor) y **botón principal «Validar documento» siempre visible a todo el ancho** (deshabilitado con ayuda contextual si no hay archivo válido), **prompt único en «Cómo preguntar a una IA»** que junta todos los prompts en una sola instrucción copiable, **límite de error con pantalla de recuperación** (un fallo de render muestra un aviso anunciado con `role="alert"`, con el foco en el encabezado y salida a la pantalla de carga, en vez de una pantalla en blanco) y **envío del formulario con Enter** (el card de carga es un `<form noValidate>`; con el formulario completo, Enter valida el documento y, si falta el archivo o el correo es inválido, lleva el foco al campo pendiente), primeros **tests automatizados del frontend con vitest** (`npm test`) y **tests de componente con jsdom y `@testing-library/react`** (límite de error, envío con Enter, toggle de tema, detalle completo de una regla fallida y el flujo completo de la pantalla de ficha de depósito), mejoras de usabilidad IHC, auditoría UX integral (C1–C41: modo oscuro persistente, `aria-live` con debounce acertado a la vista, contraste AA (`--ambar` corregido en dark + `color-scheme`), barra de cumplimiento calculada solo sobre las reglas evaluadas (contrato v1.5: las no aplicables al tipo de documento detectado no se listan como cumplidas), metadatos del archivo y del tipo de documento en el encabezado del reporte, y búsqueda de reglas del wireframe —la búsqueda filtra también los prompts de IA—, ESLint configurado cubriendo `.js`/`.jsx`, favicon, mock de demo **solo en desarrollo** (en el build de producción, si el backend no responde se muestra el error real, nunca un reporte de ejemplo — decisión AUD-18 del 2026-10-28), re-elección del mismo archivo con retorno de foco, y script E2E del flujo completo versionado en `scripts/e2e_flujo_completo.sh`, 11 verificaciones) y mockups de las pantallas de carga y reporte (`mockups/`). **Motor DSL** consolidado (F1–F6): 49 reglas mecanizadas (incluye paginación real `indice_paginas_separadas`, ubicación por página, encabezados/pies, notas al pie, control de cambios, e índice de contenidos con `indice_apunta_secciones`/`indice_numeracion_jerarquica`), linter, cache XPath, traza de autómata y tests de propiedad con factory determinista de DOCX. **Calidad de ingeniería** (ruff, mypy, coverage, pre-commit, CI con Nix: tests del backend y build, lint y tests del frontend en cada push/PR) y **exportación del reporte a Markdown/PDF** implementada en la CLI (tareas 15 y 16 del `docs/PLAN_BACKLOG_FUTURO.md`); la API sigue devolviendo **solo JSON** y `formato` no se expone en `POST /validar` (decisión del 2026-11-08: si se retoma, va en un `POST /reporte` aparte). **Módulo de IA (asistente del encargado)** con la Funcionalidad 2 de explicación/priorización: cliente LLM local (`validator/llm.py`, con `StubLLM` para CI), motor advisory (`validator/asistente.py`, nunca toca el semáforo) y **wiring de la API** (`GET /asistente/estado` y `POST /asistente/explicar`, contrato v1.15.0 en `docs/CONTRATO_API.md`); faltan los botones del frontend (`docs/HANDOVER_API_IA.md`). **Userscript del formulario de depósito** (`tools/dspace-fill/`): núcleo puro testeado en node con jsdom, artefacto instalable en `dist/` (el CI verifica el drift) y ensayo general con `nix run .#mock-dspace` (mock local de las páginas de DSpace con checklist de 13 pasos).
