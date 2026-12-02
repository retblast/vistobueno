# Ensayo general (mock-dspace)

Simulación local del flujo de depósito para ejercitar el userscript **sin
Tampermonkey y sin tocar la instancia real**. El mock imita el DOM del
formulario oficial: los mismos `name`/`id` y la misma estructura de campos
repetibles (contenedor `#N_array`, lista `cdk-drop-list` y botón
`ds-form-add-more`). La lógica Angular se reduce al mínimo indispensable
(filas repetibles, combobox, botón Depositar).

Qué SÍ cubre: la lógica del userscript (compuertas, mapeador, ejecutor,
buzón, timestamp, handle) y la mecánica DOM de relleno. Qué NO cubre: los
comportamientos del Angular real — esos quedan para el piloto con la
instancia real (borrador descartable).

## Requisitos

- VistoBueno corriendo: `nix run .#serve -- validator.api:app --port 8000`
- El mock: `nix run .#mock-dspace` (puerto 8080)
- Un DOCX de prueba (la plantilla de `recursos/` o el doc bueno del factory)
- El dist construido: `cd tools/dspace-fill && npm run build` (o `npm test`)

El puerto de la API a la que el mock reenvía el buzón se puede cambiar
con `VISTOBUENO_API_PUERTO` (por defecto 8000). El del mock, con
`MOCK_PORT` (por defecto 8080). El ensayo general
(`nix run .#test-ficha-deposito`) los usa para correr su propia API sin
chocar con otra instancia:

## Checklist (13 pasos)

1. Abre `http://127.0.0.1:8080/` — debe mostrar el índice con el flujo.
2. Entra a `http://127.0.0.1:8080/mock/submit` — el botón verde flotante
   dice "consultar buzón" y el panel dice "Sin ficha en el buzón".
3. Pulsa **"Publicar ficha de prueba"** (botón azul): publica una ficha
   completa (con manuales) en el buzón de la API real vía el proxy.
4. Pulsa el botón verde flotante **"Rellenar"**: consulta el buzón y
   rellena el formulario. El toast muestra el resumen (lleno / a mano /
   sin dato).
5. Verifica los campos: título, autores, asesor, resumen, palabras
   clave, índice de contenidos, año, DNI (tipo + número), ORCID.
6. Verifica los idiomas: el resumen y las palabras clave en español e
   inglés van en filas repetidas y cada fila debe quedar con su selector
   de idioma (`Español` / `Inglés`). El índice y el título quedan en
   español.
7. Verifica el combobox: "Acceso abierto" debe quedar seleccionado (el
   fix del bug dc.rights).
8. Con dos autores: pulsa **"Publicar ficha de prueba (2 autores)"**
   (botón morado) y recarga la página. El botón "+ Añadir" (el
   `ds-form-add-more` del formulario real) debe crear la fila extra y los
   dos nombres y los dos DNI deben quedar llenos y alineados.
9. Pulsa otra vez **"Rellenar"**: el formulario NO debe volver a
   llenarse (conserva lo que corregiste a mano) ni se pierde el
   timestamp del clic en Depositar.
10. Marca **"Confirmo la licencia"** y pulsa **Depositar** → navega a la
    página del ítem (`/items/mock-uuid-1`). **Todavía no hay depósito**:
    el clic solo registró la hora.
11. En la página del ítem aparece el panel del userscript con el handle,
    el título y los autores observados. Pulsa **"Confirmar depósito
    archivado"**. Solo entonces el indicador persistente de abajo muestra
    el handle y la hora del clic.
12. Verifica el buzón: el indicador del ítem ya lo hace (verde = OK);
    por terminal: `curl -s http://127.0.0.1:8000/deposito` debe traer
    `confirmado_en`, `revision_confirmada` y `confirmacion_vigente`.
13. Genera el papeleo con esa respuesta: `POST /fila-registro` (json,
    tsv, csv o xlsx) y `POST /constancia` (una descarga por autor; con
    `?formato=zip` incluye el registro del autor) con la ficha + handle
    + timestamp.

## Rutas del mock

| Ruta | Qué sirve |
|------|-----------|
| `/mock/submit` | formulario de envío (mismos `name`/`id` del real) |
| `/items/<uuid>` | página del ítem: aquí aparece el panel de confirmación |
| `/mock/item` | alias de la página del ítem |
| `/mydspace` | ruta que **no** es un ítem: el panel no debe aparecer |

## Notas

- El buzón viaja por el proxy `/api-proxy/*` (same-origin): la API real
  mantiene su invariante sin-CORS; solo Tampermonkey (producción) habla
  directo con `http://localhost:8000`. El proxy descarta query strings
  (`split("?")[0]`): si un endpoint futuro los necesita, actualizar
  `server.js`.
- Reiniciar la API vacía el buzón (memoria del proceso): re-publica la
  ficha (paso 3) y repite.
- Falla visible: si algo no se llena, el toast lo nombra en "a mano" —
  ese es el comportamiento correcto, no un bug.
