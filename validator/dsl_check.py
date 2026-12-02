"""Linter del DSL de reglas (F4).

Valida la configuración de las reglas en TIEMPO DE CARGA: un error de
configuración debe fallar al COMPILAR, no al ejecutar contra un documento.

Detecta:
- regex inválida en cualquier campo `patron`/`filtro`;
- `comparacion` de atributo (eq/all_eq/contains) sin `esperado` o sin
  `atributo`;
- estados inalcanzables en autómatas (`automata_pila`) y estados
  duplicados / esquema vacío en `automata_secuencia`;
- ciclos épsilon (transiciones que no consumen y forman un ciclo): riesgo
  de bucle infinito en el reconocedor greedy de DFA/PDA;
- contexto entre reglas: `aplicar_si` mal formado o apuntando a una clave
  que nadie expone, `expone` duplicado, y `expone` + `aplicar_si` en la
  misma regla;
- `aplicar_si` con un valor que no es un tipo documental declarado: la
  regla no aplicaría nunca y el semáforo quedaría verde sin comprobar;
- claves de regla desconocidas (sección mal escrita o campo inválido): la
  regla desaparecería del reporte en silencio;
- XPath no evaluables: prefijos de namespace desconocidos o sintaxis inválida;
- `severidad` fuera del catálogo, `id` de regla duplicado y `origen_cita`
  inválido o con elipsis en una cita declarada literal (NM-07).

El compilador invoca `linter_o_alzar` al principio de `compilar()`.
"""

from __future__ import annotations

import difflib
import re

from lxml import etree

from .extractor import NS
from .models import Severity

# Las mismas secciones que conoce el compilador (sin importarlo para
# evitar una dependencia circular: compilador -> dsl_check).
_SECCIONES = (
    "atributo_xml",
    "presencia_xml",
    "formato_efectivo",
    "patron_texto",
    "lista_texto",
    "imagen",
    "automata_secuencia",
    "gramatica_estructura",
    "automata_pila",
    "patron_cantidad",
    "conteo_nodos",
    "lista_obligatoria",
    "hipervinculo_texto",
    "paginacion",
    "nota_pie",
    "toc_apunta",
    "toc_numeracion",
    "deteccion_tipo",
    "extraccion",
    "numeracion_paginas",
    "pie_efectivo",
)

# Campos interpretados como expresiones regulares por los analizadores.
_CAMPOS_REGEX = (
    "patron",
    "filtro",
    "excluir",
    "regex_indice",
    "quitar_prefijo",
    "quitar_sufijo",
)

# Valores admitidos por `extraccion.seleccion`. Un typo desactiva la
# selección en silencio (el analizador se queda con la primera pieza), así
# que se valida al cargar el DSL.
_SELECCIONES_EXTRACCION = frozenset({"primero", "ultimo", "primero_no_vacio"})

# Modos admitidos por `extraccion.modo`. `indice` lee el índice de
# contenidos y rechaza cualquier otra clave de `extraccion`.
_MODOS_EXTRACCION = frozenset({"texto", "lista", "indice"})

# Claves que `extraccion.modo: indice` entiende. El resto se ignora en
# silencio (el analizador lee el índice y descarta el resto), así que una
# clave de más —un `filtro` o un `seccion` que el autor cree aplicar— se
# reporta al cargar el DSL.
_CLAVES_EXTRACCION_INDICE = frozenset({"campo", "modo", "regex_indice"})

# Claves de nivel de REGLA (no de sección) que el motor reconoce. Cualquier
# otra clave es o una sección mal escrita o un error de configuración.
_CLAVES_REGLA = frozenset(
    {
        "id",
        "tipo",
        "descripcion",
        "severidad",
        "valor_esperado",
        "ubicacion",
        "fuente",
        "cita",
        "origen_cita",
        "expone",
        "aplicar_si",
        "mecanismo_verificable",
    }
)

# Claves válidas a nivel de REGLA: secciones reconocidas + campos de regla.
# Cualquier otra clave la ignora el compilador y la regla desaparece.
_CLAVES_VALIDAS = frozenset(_SECCIONES) | _CLAVES_REGLA

# Severidades válidas: se derivan de `validator.models.Severity` para que no
# puedan divergir del catálogo que usa el motor.
_SEVERIDADES = frozenset(s.value for s in Severity)

# NM-07: naturaleza de la referencia declarada en `cita`. `literal` exige que
# el texto aparezca palabra por palabra en la fuente; los demás valores son
# formas honestas de presentar una paráfrasis, localizador o derivado.
_ORIGENES_CITA = frozenset(
    {
        "literal",
        "parafasis",
        "localizador",
        "plantilla",
        "calidad_tecnica",
        "matriz_interna",
        "norma_institucional",
    }
)

# Valores que publica `DeteccionTipo` cuando no hay tipo o hay contradicción
# (docs/DSL.md, sección 16). Se admiten siempre en `aplicar_si`, además de los
# tipos declarados en las firmas. Un test los sincroniza con `analizadores`.
_TIPOS_SENTINELA = frozenset({"sin_determinar", "contradictorio"})

# Literales entre comillas: se excluyen al buscar el prefijo culpable de un
# XPath, para no confundir `'Palabras clave:'` con un namespace.
_LITERAL_XPATH = re.compile(r"'[^']*'|\"[^\"]*\"")

# Prefijo de namespace (`w:`, `a:`, ...). El `(?!:)` descarta los ejes
# (`following-sibling::w:p`), que también llevan dos puntos y no son prefijos.
_PREFIJO_XPATH = re.compile(r"([A-Za-z_][\w.-]*):(?!:)")


class DSLValidationError(ValueError):
    """Error en tiempo de carga: el DSL no pasa el linter."""


def _regex_invalida(valor: str) -> str:
    try:
        re.compile(valor)
    except re.error as e:
        return str(e)
    return ""


def _escanear_regex(
    config: dict, hallazgos: list[str], rule_id: str, seccion: str, contexto: str = ""
) -> None:
    for clave in _CAMPOS_REGEX:
        valor = config.get(clave)
        if isinstance(valor, str) and valor:
            err = _regex_invalida(valor)
            if err:
                etiqueta = f"{seccion} ({contexto})" if contexto else seccion
                hallazgos.append(f"[{rule_id}] {etiqueta}: regex inválida en '{clave}': {err}")


def _lint_xml(config: dict, hallazgos: list[str], rule_id: str, seccion: str) -> None:
    comp = config.get("comparacion", "exists")
    if comp in ("eq", "all_eq", "contains"):
        if config.get("esperado") is None:
            hallazgos.append(f"[{rule_id}] {seccion}: 'comparacion: {comp}' requiere 'esperado'")
        if not config.get("atributo"):
            hallazgos.append(f"[{rule_id}] {seccion}: 'comparacion: {comp}' requiere 'atributo'")


# Claves que entiende la sub-configuración `seccion:` de `lista_obligatoria`.
# Se declaran aquí para que un typo (`hasta_fin`, `final`) falle en carga en
# vez de ignorarse en silencio.
_CLAVES_SECCION = frozenset({"inicio", "fin", "hasta_final"})

# Claves de cada `seccion`/`secciones[]` de `patron_cantidad`.
_CLAVES_SECCION_CANTIDAD = frozenset({"inicio", "fin", "hasta_final", "filtro", "nombre"})
_OPERACIONES_CANTIDAD = frozenset(
    {"count_words", "count_matches", "count_entries", "count_distinct_entries"}
)


def _validar_seccion_cantidad(
    seccion: object, hallazgos: list[str], rule_id: str, etiqueta: str
) -> None:
    if not isinstance(seccion, dict):
        hallazgos.append(f"[{rule_id}] patron_cantidad: '{etiqueta}' debe ser un mapa")
        return
    desconocidas = sorted(set(seccion) - _CLAVES_SECCION_CANTIDAD)
    if desconocidas:
        hallazgos.append(
            f"[{rule_id}] patron_cantidad: '{etiqueta}' tiene claves desconocidas "
            f"{desconocidas} (válidas: {sorted(_CLAVES_SECCION_CANTIDAD)})"
        )
    inicio = seccion.get("inicio")
    if not isinstance(inicio, str) or not inicio.strip():
        hallazgos.append(
            f"[{rule_id}] patron_cantidad: '{etiqueta}.inicio' debe ser un texto no vacío"
        )
    fin = seccion.get("fin")
    if fin is not None and (not isinstance(fin, str) or not fin.strip()):
        hallazgos.append(
            f"[{rule_id}] patron_cantidad: '{etiqueta}.fin' debe ser un texto no vacío"
        )
    if "hasta_final" in seccion and not isinstance(seccion.get("hasta_final"), bool):
        hallazgos.append(f"[{rule_id}] patron_cantidad: '{etiqueta}.hasta_final' debe ser booleano")
    nombre = seccion.get("nombre")
    if nombre is not None and (not isinstance(nombre, str) or not nombre.strip()):
        hallazgos.append(
            f"[{rule_id}] patron_cantidad: '{etiqueta}.nombre' debe ser un texto no vacío"
        )
    filtro = seccion.get("filtro")
    if filtro is not None:
        if not isinstance(filtro, str) or not filtro.strip():
            hallazgos.append(
                f"[{rule_id}] patron_cantidad: '{etiqueta}.filtro' debe ser un texto no vacío"
            )
        else:
            error = _regex_invalida(filtro)
            if error:
                hallazgos.append(
                    f"[{rule_id}] patron_cantidad: '{etiqueta}.filtro' regex inválida: {error}"
                )


def _lint_patron_cantidad(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida `patron_cantidad` y sus sub-configuraciones de sección.

    Un `secciones` mal escrito se ignoraría en silencio y la regla pasaría
    siempre; por eso la forma se comprueba al cargar, igual que el resto del
    DSL.
    """
    operacion = config.get("operacion", "count_words")
    if operacion not in _OPERACIONES_CANTIDAD:
        hallazgos.append(
            f"[{rule_id}] patron_cantidad: 'operacion' inválida '{operacion}' "
            f"(admitidas: {sorted(_OPERACIONES_CANTIDAD)})"
        )

    minimo = config.get("cantidad_minima", 1)
    maximo = config.get("cantidad_maxima")
    if not isinstance(minimo, int) or isinstance(minimo, bool) or minimo < 0:
        hallazgos.append(f"[{rule_id}] patron_cantidad: 'cantidad_minima' debe ser un entero >= 0")
    if maximo is not None and (
        not isinstance(maximo, int) or isinstance(maximo, bool) or maximo < 0
    ):
        hallazgos.append(f"[{rule_id}] patron_cantidad: 'cantidad_maxima' debe ser un entero >= 0")
    elif (
        isinstance(minimo, int)
        and not isinstance(minimo, bool)
        and isinstance(maximo, int)
        and maximo < minimo
    ):
        hallazgos.append(
            f"[{rule_id}] patron_cantidad: 'cantidad_maxima' ({maximo}) es menor que "
            f"'cantidad_minima' ({minimo})"
        )

    if "seccion" in config and "secciones" in config:
        hallazgos.append(f"[{rule_id}] patron_cantidad: 'seccion' y 'secciones' son excluyentes")

    seccion = config.get("seccion")
    if seccion is not None:
        _validar_seccion_cantidad(seccion, hallazgos, rule_id, "seccion")

    secciones = config.get("secciones")
    if secciones is not None:
        if not isinstance(secciones, list) or not secciones:
            hallazgos.append(
                f"[{rule_id}] patron_cantidad: 'secciones' debe ser una lista no vacía"
            )
        else:
            for i, sec in enumerate(secciones):
                _validar_seccion_cantidad(sec, hallazgos, rule_id, f"secciones[{i}]")


# Claves que entiende la sección `imagen`. `ancho_cm`/`alto_cm` activan la
# medición del `wp:extent` (M7/VA-15); sin ellas solo se cuenta la presencia.
_CLAVES_IMAGEN = frozenset(
    {
        "parte",
        "contexto",
        "xpath",
        "formato",
        "cantidad_minima",
        "cantidad_maxima",
        "ancho_cm",
        "alto_cm",
        "tolerancia_cm",
    }
)


# Claves que entiende `conteo_nodos`. `unidad=entrada` activa el conteo de
# entradas autor-año de NM-05; un typo dejaría contando párrafos en silencio.
_CLAVES_CONTEO_NODOS = frozenset(
    {
        "seccion",
        "parte",
        "contexto",
        "xpath",
        "label",
        "cantidad_minima",
        "cantidad_maxima",
        "cantidades_multiples",
        "unidad",
    }
)
_UNIDADES_CONTEO = frozenset({"parrafo", "entrada"})


def _lint_conteo_nodos(config: dict, hallazgos: list[str], rule_id: str) -> None:
    desconocidas = set(config) - _CLAVES_CONTEO_NODOS
    if desconocidas:
        hallazgos.append(
            f"[{rule_id}] conteo_nodos: claves desconocidas {sorted(desconocidas)} "
            f"(admitidas: {sorted(_CLAVES_CONTEO_NODOS)})"
        )
    unidad = config.get("unidad", "parrafo")
    if unidad not in _UNIDADES_CONTEO:
        hallazgos.append(
            f"[{rule_id}] conteo_nodos: 'unidad' inválida '{unidad}' "
            f"(admitidas: {sorted(_UNIDADES_CONTEO)})"
        )


# `patron_texto` mide `run` por defecto (semántica legacy). `nodo` reúne el
# texto completo del nodo para propiedades del bloque, como el nombre del
# autor partido en varios runs (RN-02). Un typo caería en `run` en silencio.
_UNIDADES_REGEX = frozenset({"run", "nodo"})

# Claves que entiende `patron_texto`. Un error de tecleo en `unidad`
# (`unidade: nodo`) pasaba desapercibido: el analizador seguía midiendo por
# run y la regla daba verde/rojo por el motivo equivocado (revisión PR #134).
_CLAVES_PATRON_TEXTO = frozenset(
    {
        "parte",
        "contexto",
        "xpath",
        "patron",
        "comparacion",
        "coincidencia",
        "ignore_case",
        "unidad",
    }
)


def _lint_patron_texto(config: dict, hallazgos: list[str], rule_id: str) -> None:
    desconocidas = sorted(set(config) - _CLAVES_PATRON_TEXTO)
    if desconocidas:
        hallazgos.append(
            f"[{rule_id}] patron_texto: claves desconocidas {desconocidas} "
            f"(válidas: {sorted(_CLAVES_PATRON_TEXTO)})"
        )
    unidad = config.get("unidad", "run")
    if unidad not in _UNIDADES_REGEX:
        hallazgos.append(
            f"[{rule_id}] patron_texto: 'unidad' inválida '{unidad}' "
            f"(admitidas: {sorted(_UNIDADES_REGEX)})"
        )


# Claves que entiende `validar_orcid` dentro de `hipervinculo_texto`. Un typo
# desactivaría una comprobación en silencio (p. ej. `por_persona` mal escrito
# deja el ORCID por persona sin validar), así que se revisa al cargar el DSL.
_CLAVES_VALIDAR_ORCID = frozenset({"checksum", "destino", "por_persona"})


def _lint_hipervinculo(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida la sub-configuración `validar_orcid` de `hipervinculo_texto`.

    Solo se admiten las tres comprobaciones documentadas y con valor
    booleano; cualquier otra clave es un error de configuración.
    """
    opciones = config.get("validar_orcid")
    if opciones is None:
        return
    if not isinstance(opciones, dict):
        hallazgos.append(f"[{rule_id}] hipervinculo_texto: 'validar_orcid' debe ser un diccionario")
        return
    desconocidas = sorted(set(opciones) - _CLAVES_VALIDAR_ORCID)
    if desconocidas:
        hallazgos.append(
            f"[{rule_id}] hipervinculo_texto: claves desconocidas en 'validar_orcid' "
            f"{desconocidas} (válidas: {sorted(_CLAVES_VALIDAR_ORCID)})"
        )
    for clave in sorted(set(opciones) & _CLAVES_VALIDAR_ORCID):
        if not isinstance(opciones[clave], bool):
            hallazgos.append(
                f"[{rule_id}] hipervinculo_texto: 'validar_orcid.{clave}' debe ser booleano"
            )
    # `checksum` y `destino` valen `true` si se omiten (fallo cerrado). En
    # cambio `por_persona` solo tiene sentido sobre los párrafos de la
    # carátula del documento: en otra parte o contexto callaría sin aviso.
    if opciones.get("por_persona") is True:
        if config.get("parte", "document") != "document" or config.get("contexto") != "caratula":
            hallazgos.append(
                f"[{rule_id}] hipervinculo_texto: 'validar_orcid.por_persona' exige "
                "parte=document y contexto=caratula"
            )


def _lint_imagen(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida `imagen`: claves conocidas y la medición opcional del dibujo.

    Declarar solo uno de `ancho_cm`/`alto_cm` deja la comparación a medias,
    y una tolerancia no positiva admitiría cualquier tamaño (o ninguno).
    """
    desconocidas = sorted(set(config) - _CLAVES_IMAGEN)
    if desconocidas:
        hallazgos.append(
            f"[{rule_id}] imagen: claves desconocidas {desconocidas} "
            f"(válidas: {sorted(_CLAVES_IMAGEN)})"
        )

    ancho = config.get("ancho_cm")
    alto = config.get("alto_cm")
    if (ancho is None) != (alto is None):
        hallazgos.append(
            f"[{rule_id}] imagen: 'ancho_cm' y 'alto_cm' deben declararse juntos "
            "(o ninguno, para comprobar solo la presencia)"
        )
    for clave, valor in (("ancho_cm", ancho), ("alto_cm", alto)):
        if valor is None:
            continue
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor <= 0:
            hallazgos.append(f"[{rule_id}] imagen: '{clave}' debe ser un número positivo")

    tolerancia = config.get("tolerancia_cm")
    if tolerancia is not None and (
        isinstance(tolerancia, bool) or not isinstance(tolerancia, (int, float)) or tolerancia <= 0
    ):
        hallazgos.append(f"[{rule_id}] imagen: 'tolerancia_cm' debe ser un número positivo")


def _lint_extraccion(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida `extraccion.seleccion`.

    Un valor con typo (`ultima`, `primer_no_vacio`) no coincide con ninguna
    rama de `AnalizadorExtraccion._piezas` y desactiva la selección sin
    aviso: la captura se queda con la primera pieza y el error solo se ve en
    la ficha del estudiante. Se detecta al cargar las reglas.
    """
    seleccion = config.get("seleccion")
    if seleccion is not None and (
        not isinstance(seleccion, str) or seleccion not in _SELECCIONES_EXTRACCION
    ):
        hallazgos.append(
            f"[{rule_id}] extraccion: 'seleccion' inválida '{seleccion}' "
            f"(valores admitidos: {sorted(_SELECCIONES_EXTRACCION)})"
        )

    modo = config.get("modo")
    if modo is not None and modo not in _MODOS_EXTRACCION:
        hallazgos.append(
            f"[{rule_id}] extraccion: 'modo' inválido '{modo}' "
            f"(valores admitidos: {sorted(_MODOS_EXTRACCION)})"
        )
        return

    if modo == "indice":
        # El modo índice lee el índice de contenidos del DOCX: cualquier
        # otra clave se descarta sin aviso y la captura no sería la que
        # el autor crees.
        desconocidas = sorted(set(config) - _CLAVES_EXTRACCION_INDICE)
        if desconocidas:
            hallazgos.append(
                f"[{rule_id}] extraccion: 'modo: indice' no admite las claves "
                f"{desconocidas} (admitidas: {sorted(_CLAVES_EXTRACCION_INDICE)})"
            )


def _lint_lista_obligatoria(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida `lista_obligatoria`: ítems y la sub-configuración `seccion`.

    `hasta_final` se registra aquí explícitamente (AUD-02): sin este linter,
    una regla podía declarar la clave y el DSL la aceptaba sin validar su
    tipo ni avisar de un nombre mal escrito.
    """
    items = config.get("items")
    if not isinstance(items, list) or not items:
        hallazgos.append(
            f"[{rule_id}] lista_obligatoria: 'items' debe ser una lista no vacía "
            "(si no, la regla no comprueba nada y pasa siempre)"
        )
    elif not all(isinstance(it, str) and it.strip() for it in items):
        hallazgos.append(f"[{rule_id}] lista_obligatoria: 'items' solo admite textos no vacíos")

    if "ignore_case" in config and not isinstance(config.get("ignore_case"), bool):
        hallazgos.append(f"[{rule_id}] lista_obligatoria: 'ignore_case' debe ser booleano")

    seccion = config.get("seccion")
    if seccion is None:
        return
    if not isinstance(seccion, dict):
        hallazgos.append(f"[{rule_id}] lista_obligatoria: 'seccion' debe ser un mapa")
        return

    desconocidas = sorted(set(seccion) - _CLAVES_SECCION)
    if desconocidas:
        hallazgos.append(
            f"[{rule_id}] lista_obligatoria: 'seccion' tiene claves desconocidas "
            f"{desconocidas} (válidas: {sorted(_CLAVES_SECCION)})"
        )

    inicio = seccion.get("inicio")
    if not isinstance(inicio, str) or not inicio.strip():
        hallazgos.append(
            f"[{rule_id}] lista_obligatoria: 'seccion.inicio' debe ser un texto no vacío"
        )
    fin = seccion.get("fin")
    if fin is not None and (not isinstance(fin, str) or not fin.strip()):
        hallazgos.append(f"[{rule_id}] lista_obligatoria: 'seccion.fin' debe ser un texto no vacío")
    if "hasta_final" in seccion and not isinstance(seccion.get("hasta_final"), bool):
        hallazgos.append(f"[{rule_id}] lista_obligatoria: 'seccion.hasta_final' debe ser booleano")


def _lint_automata_secuencia(config: dict, hallazgos: list[str], rule_id: str) -> None:
    estados = config.get("estados", [])
    if not estados:
        hallazgos.append(f"[{rule_id}] automata_secuencia: sin 'estados'")
        return
    nombres = [e.get("nombre") for e in estados if isinstance(e, dict)]
    nombres_ok: list[str] = [n for n in nombres if isinstance(n, str)]
    duplicados = {n for n in nombres_ok if nombres_ok.count(n) > 1}
    if duplicados:
        hallazgos.append(f"[{rule_id}] automata_secuencia: estados duplicados {sorted(duplicados)}")
    # Esquema "solo opcional": tras omitir los opcionales no queda ningún
    # estado obligatorio -> el DFA no tendría estado de aceptación.
    obligatorios = [e for e in estados if not e.get("opcional")]
    if not obligatorios:
        hallazgos.append(
            f"[{rule_id}] automata_secuencia: todos los estados son opcionales "
            "(sin estado de aceptación)"
        )
    for e in estados:
        if isinstance(e, dict):
            if not e.get("nombre"):
                hallazgos.append(f"[{rule_id}] automata_secuencia: estado sin 'nombre'")
            _escanear_regex(e, hallazgos, rule_id, "automata_secuencia", e.get("nombre", ""))


def _lint_automata_pila(config: dict, hallazgos: list[str], rule_id: str) -> None:
    transiciones = config.get("transiciones", [])
    if not transiciones:
        hallazgos.append(f"[{rule_id}] automata_pila: sin 'transiciones'")
        return

    inicial = config.get("inicial", "__inicio__")
    aceptacion = config.get("aceptacion", [])
    aristas: list[tuple] = []
    for t in transiciones:
        if not isinstance(t, dict):
            hallazgos.append(f"[{rule_id}] automata_pila: transición inválida {t!r}")
            continue
        if not t.get("patron"):
            hallazgos.append(
                f"[{rule_id}] automata_pila: transición {t.get('desde', '?')} sin 'patron'"
            )
        _escanear_regex(t, hallazgos, rule_id, "automata_pila", t.get("desde", ""))
        if "desde" in t and "hacia" in t:
            aristas.append((t["desde"], t["hacia"], bool(t.get("consumir", True))))

    # Alcance: nodos alcanzables desde el inicial.
    alcanzables = set()
    pila_nodos = [inicial]
    while pila_nodos:
        s = pila_nodos.pop()
        if s in alcanzables:
            continue
        alcanzables.add(s)
        for desde, hacia, _ in aristas:
            if desde == s and hacia not in alcanzables:
                pila_nodos.append(hacia)
    todos = {s for a in aristas for s in (a[0], a[1])}
    no_alcanzables = sorted(todos - alcanzables)
    if no_alcanzables:
        hallazgos.append(f"[{rule_id}] automata_pila: estados inalcanzables {no_alcanzables}")
    acept_no_alcanzables = sorted((set(aceptacion) or set()) - alcanzables)
    if acept_no_alcanzables:
        hallazgos.append(
            f"[{rule_id}] automata_pila: aceptación inalcanzable {acept_no_alcanzables}"
        )

    # Ciclos épsilon: ciclos de transiciones que NO consumen -> el
    # reconocedor greedy iteraría sin avanzar la entrada.
    epsilon_ady: dict[str, list[str]] = {}
    for desde, hacia, consumir in aristas:
        if not consumir:
            epsilon_ady.setdefault(desde, []).append(hacia)
    visitados = set()
    en_pila = set()

    def _ciclo(nodo: str) -> bool:
        if nodo in en_pila:
            return True
        if nodo in visitados:
            return False
        visitados.add(nodo)
        en_pila.add(nodo)
        for vecino in epsilon_ady.get(nodo, []):
            if _ciclo(vecino):
                return True
        en_pila.remove(nodo)
        return False

    if any(_ciclo(n) for n in list(epsilon_ady)):
        hallazgos.append(
            f"[{rule_id}] automata_pila: ciclo de transiciones épsilon "
            "(no consumen -> riesgo de bucle infinito)"
        )


def _lint_contexto(rules: list[dict], hallazgos: list[str]) -> None:
    """Valida `expone` / `aplicar_si` de forma transversal.

    Necesita ver todas las reglas a la vez, porque una condición puede
    apuntar a una clave que expone otra regla cualquiera del archivo. Se
    recorre en dos pasadas: primero se recogen las claves expuestas y después
    se resuelven las condiciones, para que el orden en el YAML sea irrelevante
    (la evaluación también es en dos fases).
    """
    expuestas: dict[str, str] = {}  # clave -> rule_id que la expone
    for rule in rules:
        rule_id = rule.get("id", "<sin id>")
        # Se comprueba la PRESENCIA de la clave, no su valor: `expone:`
        # a secas se parsea como None y sería una condición inactiva
        # silenciosa. Es un error de configuración, no un "sin condición".
        declarada, expone = _expone_bruto(rule)

        if declarada:
            if not isinstance(expone, str) or not expone.strip():
                hallazgos.append(f"[{rule_id}] expone: debe ser un texto no vacío")
            elif expone in expuestas:
                hallazgos.append(
                    f"[{rule_id}] expone: la clave '{expone}' ya la expone "
                    f"[{expuestas[expone]}] (el contexto sería ambiguo)"
                )
            else:
                expuestas[expone] = rule_id
            if not any(s in rule for s in _SECCIONES):
                hallazgos.append(
                    f"[{rule_id}] expone: no declara ninguna sección de analizador, "
                    "así que nunca se ejecuta y nunca publica su clave"
                )
            if "aplicar_si" in rule:
                hallazgos.append(
                    f"[{rule_id}] expone y aplicar_si en la misma regla: "
                    "una regla no puede condicionarse a un valor que ella misma produce"
                )

    # Segunda pasada: las condiciones se validan contra el conjunto COMPLETO de
    # claves expuestas. La evaluación es en dos fases, así que una regla
    # condicionada puede declararse antes que la regla que produce su clave.
    tipos_declarados = _tipos_declarados(rules)
    for rule in rules:
        rule_id = rule.get("id", "<sin id>")
        if "aplicar_si" not in rule:
            continue
        aplicar_si = rule.get("aplicar_si")
        if not isinstance(aplicar_si, dict) or not aplicar_si:
            hallazgos.append(f"[{rule_id}] aplicar_si: debe ser un mapa clave -> valor no vacío")
            continue
        for clave in aplicar_si:
            if not isinstance(clave, str) or not clave.strip():
                hallazgos.append(f"[{rule_id}] aplicar_si: clave vacía o no textual")
            elif clave not in expuestas:
                hallazgos.append(
                    f"[{rule_id}] aplicar_si: '{clave}' no la expone ninguna regla; "
                    f"claves expuestas: {sorted(expuestas) or 'ninguna'}"
                )
        for clave, valor in aplicar_si.items():
            _lintar_valor_aplicar_si(valor, clave, hallazgos, rule_id)
            _lintar_valor_tipo_documento(valor, clave, tipos_declarados, hallazgos, rule_id)


def _tipos_declarados(rules: list[dict]) -> dict[str, set[str]]:
    """Claves de tipo documental y los tipos que cada una puede tomar.

    Solo las reglas con sección `deteccion_tipo` declaran tipos: su `expone`
    es la clave que publica el tipo detectado, y sus `firmas` enumeran los
    tipos válidos. Las demás claves expuestas no son de tipo documental y no
    se pueden contrastar contra un catálogo.
    """
    declarados: dict[str, set[str]] = {}
    for rule in rules:
        config = rule.get("deteccion_tipo")
        if not isinstance(config, dict):
            continue
        clave = config.get("expone")
        if not isinstance(clave, str) or not clave.strip():
            continue
        firmas = config.get("firmas")
        if not isinstance(firmas, list):
            continue
        tipos = {
            firma["tipo"]
            for firma in firmas
            if isinstance(firma, dict) and isinstance(firma.get("tipo"), str)
        }
        declarados.setdefault(clave, set()).update(tipos)
    return declarados


def _lintar_valor_tipo_documento(
    valor: object,
    clave: str,
    tipos_declarados: dict[str, set[str]],
    hallazgos: list[str],
    rule_id: str,
) -> None:
    """Comprueba que el valor de la condición sea un tipo documental válido.

    Una condición con un valor que no existe (`tinv_cuantitativa` en vez de
    `tinv_cuantitativo`) no casa con nada: la regla NO se aplica nunca, y
    el estudiante ve un semáforo verde sobre una comprobación que jamás se
    hizo. El linter ya detectaba la clave mal escrita; este cierra el caso
    del valor mal escrito. Los centinelas `sin_determinar` y `contradictorio`
    son válidos siempre: los publica `DeteccionTipo` y están documentados.
    """
    validos = tipos_declarados.get(clave)
    if not validos:
        return
    admitidos = validos | _TIPOS_SENTINELA
    if isinstance(valor, list):
        for v in valor:
            if isinstance(v, str) and v not in admitidos:
                hallazgos.append(
                    f"[{rule_id}] aplicar_si: '{v}' no es un tipo documental válido "
                    f"para '{clave}' (tipos declarados: {sorted(validos)}; "
                    f"centinelas admitidos: {sorted(_TIPOS_SENTINELA)})"
                )
    elif isinstance(valor, str) and valor not in admitidos:
        hallazgos.append(
            f"[{rule_id}] aplicar_si: '{valor}' no es un tipo documental válido "
            f"para '{clave}' (tipos declarados: {sorted(validos)}; "
            f"centinelas admitidos: {sorted(_TIPOS_SENTINELA)})"
        )


def _lintar_valor_aplicar_si(valor: object, clave: str, hallazgos: list[str], rule_id: str) -> None:
    """Valida el valor de una condición: escalar o lista de aceptados.

    Un escalar puede ser cualquier tipo (en la práctica siempre son cadenas
    de ids de tipo documental). Una lista debe ser no vacía y de escalares:
    una lista vacía no casaría con nada y dejaría la regla muerta, que es
    justo el silencio que se quiere evitar.
    """
    if isinstance(valor, list):
        if not valor:
            hallazgos.append(
                f"[{rule_id}] aplicar_si: '{clave}' tiene una lista vacía, "
                "así que la regla nunca aplicaría"
            )
        elif not all(isinstance(v, (str, int, float, bool)) for v in valor):
            hallazgos.append(f"[{rule_id}] aplicar_si: '{clave}' solo admite escalares en la lista")
    elif valor is None:
        hallazgos.append(
            f"[{rule_id}] aplicar_si: '{clave}' no declara valor, "
            "así que la condición quedaría inactiva"
        )


def _expone_bruto(rule: dict) -> tuple[bool, object]:
    """`(declarada, valor)` de la clave que la regla publica.

    La clave puede declararse a nivel de regla o dentro de la sección del
    analizador que produce el valor (`deteccion_tipo` lo hace así). Si
    apareciera en ambos sitios, manda la sección.
    """
    for seccion in _SECCIONES:
        cfg = rule.get(seccion)
        if isinstance(cfg, dict) and "expone" in cfg:
            return True, cfg.get("expone")
    if "expone" in rule:
        return True, rule.get("expone")
    return False, None


def _expone_de(rule: dict) -> str | None:
    """Clave válida que publica la regla, o None si no declara o no es válida."""
    declarada, valor = _expone_bruto(rule)
    if declarada and isinstance(valor, str) and valor.strip():
        return valor
    return None


def _lint_deteccion_tipo(
    config: dict, hallazgos: list[str], rule_id: str, rule: dict | None = None
) -> None:
    """Valida la sección `deteccion_tipo`.

    Además de lo específico de la sección, comprueba que la regla publique una
    clave: una detección que no expone nada no sirve de nada, y es un error
    silencioso fácil de cometer.
    """
    if _expone_de(rule if rule is not None else config) is None:
        hallazgos.append(
            f"[{rule_id}] deteccion_tipo: falta 'expone' (la clave que publica "
            "el tipo detectado, para que las reglas de estructura la consulten)"
        )

    minimo_global = config.get("minimo_global", 1)
    if not isinstance(minimo_global, int) or minimo_global < 1:
        hallazgos.append(f"[{rule_id}] deteccion_tipo: 'minimo_global' debe ser un entero >= 1")

    firmas = config.get("firmas")
    if not isinstance(firmas, list) or not firmas:
        hallazgos.append(f"[{rule_id}] deteccion_tipo: 'firmas' debe ser una lista no vacía")
        return

    vistos: set[str] = set()
    for firma in firmas:
        if not isinstance(firma, dict):
            hallazgos.append(f"[{rule_id}] deteccion_tipo: firma inválida {firma!r}")
            continue
        tipo = firma.get("tipo")
        if not isinstance(tipo, str) or not tipo.strip():
            hallazgos.append(f"[{rule_id}] deteccion_tipo: firma sin 'tipo'")
        elif tipo in vistos:
            hallazgos.append(
                f"[{rule_id}] deteccion_tipo: tipo '{tipo}' repetido en 'firmas' "
                "(el orden de especificidad dejaría de estar definido)"
            )
        else:
            vistos.add(tipo)

        evidencia = firma.get("evidencia")
        if not isinstance(evidencia, list) or not evidencia:
            hallazgos.append(
                f"[{rule_id}] deteccion_tipo: firma '{tipo}' necesita 'evidencia' no vacía"
            )
        elif not all(isinstance(e, str) and e.strip() for e in evidencia):
            hallazgos.append(
                f"[{rule_id}] deteccion_tipo: firma '{tipo}' tiene 'evidencia' no textual"
            )

        minimo = firma.get("minimo", 1)
        if not isinstance(minimo, int) or minimo < 1:
            hallazgos.append(f"[{rule_id}] deteccion_tipo: firma '{tipo}' necesita 'minimo' >= 1")
        elif isinstance(minimo_global, int) and minimo < minimo_global:
            hallazgos.append(
                f"[{rule_id}] deteccion_tipo: firma '{tipo}' tiene 'minimo' {minimo} "
                f"por debajo de 'minimo_global' {minimo_global}"
            )
        if isinstance(evidencia, list) and isinstance(minimo, int) and minimo > len(evidencia):
            hallazgos.append(
                f"[{rule_id}] deteccion_tipo: firma '{tipo}' exige {minimo} firmas pero "
                f"declara {len(evidencia)}: nunca puede cumplirse"
            )

    declaracion = config.get("declaracion")
    if declaracion is not None:
        if not isinstance(declaracion, dict):
            hallazgos.append(f"[{rule_id}] deteccion_tipo: 'declaracion' debe ser un mapa")
        else:
            etiquetas = declaracion.get("etiquetas")
            if not isinstance(etiquetas, dict) or not etiquetas:
                hallazgos.append(
                    f"[{rule_id}] deteccion_tipo: 'declaracion.etiquetas' debe mapear cada tipo "
                    "a sus etiquetas del Anexo 10 (sin ellas el nivel 1 nunca dispara)"
                )
            else:
                for tipo, alias in etiquetas.items():
                    if tipo not in vistos:
                        hallazgos.append(
                            f"[{rule_id}] deteccion_tipo: 'declaracion.etiquetas' declara el tipo "
                            f"'{tipo}', que no aparece en 'firmas'"
                        )
                    if not isinstance(alias, list) or not all(
                        isinstance(a, str) and a.strip() for a in alias
                    ):
                        hallazgos.append(
                            f"[{rule_id}] deteccion_tipo: 'declaracion.etiquetas[{tipo}]' "
                            "debe ser una lista de textos no vacíos"
                        )


def _lint_paginacion(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida la sección `paginacion`.

    `xpaths` debe traer al menos 2 entradas: la sección compara la página
    física de los párrafos objetivo, así que con menos no hay nada que
    comparar y la regla no puede sino fallar.
    """
    xpaths = config.get("xpaths")
    if not isinstance(xpaths, list) or len(xpaths) < 2:
        hallazgos.append(
            f"[{rule_id}] paginacion: 'xpaths' debe ser una lista con al menos 2 "
            "entradas (la regla compara la página física de los párrafos objetivo)"
        )
    elif not all(isinstance(x, str) and x.strip() for x in xpaths):
        hallazgos.append(f"[{rule_id}] paginacion: 'xpaths' solo admite textos no vacíos")


def _prefijos_desconocidos(xpath: str) -> list[str]:
    """Prefijos de namespace del XPath que no declara el extractor.

    Solo se usa para enriquecer el mensaje de error: la validez la decide
    lxml. Se quitan los literales entre comillas para no confundir
    `'Palabras clave:'` con un prefijo.
    """
    sin_literales = _LITERAL_XPATH.sub("", xpath)
    return sorted({p for p in _PREFIJO_XPATH.findall(sin_literales) if p not in NS})


def _error_de_xpath(xpath: str) -> str | None:
    """Devuelve el motivo por el que un XPath no es válido, o `None`.

    Usa el compilador de lxml, que distingue los prefijos de namespace de
    los literales entre comillas y detecta además expresiones mal formadas.
    Se evalúa contra un árbol vacío porque lxml resuelve los prefijos al
    evaluar, no al compilar.
    """
    try:
        etree.XPath(xpath, namespaces=NS)(etree.Element("root"))
    except etree.XPathSyntaxError as e:
        return f"sintaxis inválida: {e}"
    except etree.XPathEvalError as e:
        desconocidos = _prefijos_desconocidos(xpath)
        if desconocidos:
            return (
                f"prefijo de namespace desconocido {desconocidos} (prefijos válidos: {sorted(NS)})"
            )
        return f"expresión no evaluable: {e}"
    return None


_PROPIEDAD_FORMATO = re.compile(
    r"^[A-Za-z_][\w.-]*:[A-Za-z_][\w.-]*(?:/@[A-Za-z_][\w.-]*:[A-Za-z_][\w.-]*)?$"
)


def _lint_formato(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida la sección `formato_efectivo` (M1).

    Un `parrafo_xpath` vacío seleccionaría todo el documento, y una
    `propiedad` con formato inválido no la puede resolver el extractor: ambos
    son errores de configuración que deben fallar al cargar, no contra la
    tesis del estudiante.
    """
    parrafo_xpath = config.get("parrafo_xpath")
    if not isinstance(parrafo_xpath, str) or not parrafo_xpath.strip():
        hallazgos.append(
            f"[{rule_id}] formato_efectivo: 'parrafo_xpath' debe ser un XPath no vacío"
        )
    else:
        error = _error_de_xpath(parrafo_xpath)
        if error:
            hallazgos.append(
                f"[{rule_id}] formato_efectivo: XPath inválido '{parrafo_xpath}': {error}"
            )

    propiedad = config.get("propiedad")
    if not isinstance(propiedad, str) or not propiedad.strip():
        hallazgos.append(
            f"[{rule_id}] formato_efectivo: 'propiedad' debe ser un texto no vacío "
            "(p. ej. 'w:rFonts/@w:ascii' o 'w:b')"
        )
    elif not _PROPIEDAD_FORMATO.match(propiedad):
        hallazgos.append(
            f"[{rule_id}] formato_efectivo: 'propiedad' inválida {propiedad!r} "
            "(formato esperado: 'w:elemento' o 'w:elemento/@w:atributo')"
        )
    else:
        prefijos = {parte.split(":", 1)[0] for parte in propiedad.split("/@")}
        desconocidos = sorted(p for p in prefijos if p not in NS)
        if desconocidos:
            hallazgos.append(
                f"[{rule_id}] formato_efectivo: prefijo(s) de namespace desconocido(s) "
                f"en 'propiedad': {desconocidos}"
            )

    sujeto = config.get("sujeto", "run")
    if sujeto not in ("run", "parrafo"):
        hallazgos.append(
            f"[{rule_id}] formato_efectivo: 'sujeto' debe ser 'run' o 'parrafo' "
            f"(se recibió {sujeto!r})"
        )

    comp = config.get("comparacion", "all_eq")
    if comp not in ("eq", "all_eq", "contains"):
        hallazgos.append(
            f"[{rule_id}] formato_efectivo: comparación '{comp}' no soportada "
            "(válidas: eq, all_eq, contains)"
        )
    if comp in ("eq", "all_eq", "contains") and config.get("esperado") is None:
        hallazgos.append(f"[{rule_id}] formato_efectivo: 'comparacion: {comp}' requiere 'esperado'")

    for clave in ("n_a_si_sin_nodos", "n_a_si_ausente"):
        if clave in config and not isinstance(config.get(clave), bool):
            hallazgos.append(f"[{rule_id}] formato_efectivo: '{clave}' debe ser booleano")


def _lint_xpath(config: dict, hallazgos: list[str], rule_id: str, seccion: str) -> None:
    """Valida que los XPath de la sección sean evaluables.

    Un XPath con un prefijo desconocido (`//wp:ind`) no lo detecta lxml al
    parsear el YAML: revienta al EVALUAR contra el documento, con un
    `XPathEvalError` que la API muestra al estudiante como si fuera un
    defecto de su tesis. Con el linter, el error aparece al cargar las
    reglas, que es donde pertenece. El mismo control cubre la sintaxis
    inválida (`//w:p[`).
    """
    valores: list[str] = []
    xpath = config.get("xpath")
    if isinstance(xpath, str):
        valores.append(xpath)
    xpaths = config.get("xpaths")
    if isinstance(xpaths, list):
        valores.extend(x for x in xpaths if isinstance(x, str))
    parrafo_xpath = config.get("parrafo_xpath")
    if isinstance(parrafo_xpath, str):
        valores.append(parrafo_xpath)
    for valor in valores:
        error = _error_de_xpath(valor)
        if error:
            hallazgos.append(f"[{rule_id}] {seccion}: XPath inválido '{valor}': {error}")


def _lint_severidad(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida el campo `severidad` de la regla.

    `Severity(...)` se construye al EVALUAR: una severidad mal escrita
    reventaba en runtime, con el estudiante esperando el resultado. Se
    comprueba al cargar, donde el error es de configuración y no del
    documento.
    """
    severidad = config.get("severidad")
    if severidad is None:
        return
    if not isinstance(severidad, str) or severidad not in _SEVERIDADES:
        hallazgos.append(
            f"[{rule_id}] severidad: '{severidad}' no es válida "
            f"(valores admitidos: {sorted(_SEVERIDADES)})"
        )


def _lint_origen_cita(config: dict, hallazgos: list[str], rule_id: str) -> None:
    """Valida `origen_cita` y prohíbe elipsis en citas declaradas literales.

    Recortar una cita con «...» o «etc.» y seguir llamándola «Cita del
    reglamento» atribuye al manual un texto que no dice. Si la referencia no
    es literal, la regla debe declarar su origen (NM-07).
    """
    origen = config.get("origen_cita", "literal")
    if not isinstance(origen, str) or origen not in _ORIGENES_CITA:
        hallazgos.append(
            f"[{rule_id}] origen_cita: '{origen}' no es válido "
            f"(valores admitidos: {sorted(_ORIGENES_CITA)})"
        )
        return
    cita = config.get("cita", "")
    if origen == "literal" and isinstance(cita, str):
        if "..." in cita or "…" in cita or re.search(r"\betc\.", cita, re.IGNORECASE):
            hallazgos.append(
                f"[{rule_id}] cita literal con elipsis o 'etc.': declara otro "
                "origen_cita o copia el texto completo de la fuente"
            )


def _lint_secciones_desconocidas(rules: list[dict], hallazgos: list[str]) -> None:
    """Detecta claves de nivel de regla que el compilador ignoraría.

    Una sección mal escrita (por ejemplo `atributo_xmls` en vez de
    `atributo_xml`) no la reconoce el compilador: la regla se salta en
    silencio y DESAPARECE del reporte sin ningún aviso. Para el estudiante
    eso es indistinguishable de "cumplió la regla".

    El conjunto de claves válidas a nivel de regla es CERRADO: las secciones
    conocidas más los campos de regla. Los campos propios de cada analizador
    viven dentro de la configuración de la sección, no al nivel de la regla.
    La similitud difusa se usa solo para sugerir la sección correcta.
    """
    for rule in rules:
        rule_id = rule.get("id", "<sin id>")
        for clave in rule:
            if clave in _CLAVES_VALIDAS:
                continue
            cercania = difflib.get_close_matches(clave, _SECCIONES, n=1, cutoff=0.6)
            if cercania:
                hallazgos.append(
                    f"[{rule_id}] sección desconocida '{clave}' (¿quiso decir '{cercania[0]}'?)"
                )
            else:
                hallazgos.append(
                    f"[{rule_id}] clave desconocida '{clave}': no es una sección "
                    "ni un campo de regla válido"
                )


def _lint_ids_duplicados(rules: list[dict], hallazgos: list[str]) -> None:
    """Detecta ids de regla repetidos.

    Un id duplicado hace que dos reglas compartan identificador: el
    estudiante ve dos observaciones indistinguibles con el mismo id, y el
    resumen cuenta la misma regla dos veces.
    """
    vistos: dict[str, int] = {}
    duplicados: set[str] = set()
    for rule in rules:
        rule_id = rule.get("id")
        if not isinstance(rule_id, str) or not rule_id:
            continue
        if rule_id in vistos:
            duplicados.add(rule_id)
        vistos[rule_id] = vistos.get(rule_id, 0) + 1
    for rule_id in sorted(duplicados):
        hallazgos.append(
            f"[{rule_id}] id duplicado: aparece {vistos[rule_id]} veces en el archivo "
            "(las reglas deben tener identificadores únicos)"
        )


def linter(rules_data: dict) -> list[str]:
    """Devuelve la lista de hallazgos (vacía si el DSL está sano)."""
    hallazgos: list[str] = []
    rules = rules_data.get("reglas", [])
    for rule in rules:
        rule_id = rule.get("id", "<sin id>")
        _lint_severidad(rule, hallazgos, rule_id)
        _lint_origen_cita(rule, hallazgos, rule_id)
        for seccion in _SECCIONES:
            cfg = rule.get(seccion)
            if cfg is None:
                continue
            configs = cfg if isinstance(cfg, list) else [cfg]
            for c in configs:
                if not isinstance(c, dict):
                    hallazgos.append(
                        f"[{rule_id}] {seccion}: la configuración debe ser un diccionario "
                        f"(se recibió {type(c).__name__})"
                    )
                    continue
                _escanear_regex(c, hallazgos, rule_id, seccion)
                if seccion in ("atributo_xml", "presencia_xml"):
                    _lint_xml(c, hallazgos, rule_id, seccion)
                elif seccion == "patron_texto":
                    _lint_patron_texto(c, hallazgos, rule_id)
                elif seccion == "formato_efectivo":
                    _lint_formato(c, hallazgos, rule_id)
                elif seccion == "imagen":
                    _lint_imagen(c, hallazgos, rule_id)
                elif seccion == "hipervinculo_texto":
                    _lint_hipervinculo(c, hallazgos, rule_id)
                elif seccion == "automata_secuencia":
                    _lint_automata_secuencia(c, hallazgos, rule_id)
                elif seccion == "automata_pila":
                    _lint_automata_pila(c, hallazgos, rule_id)
                elif seccion == "deteccion_tipo":
                    _lint_deteccion_tipo(c, hallazgos, rule_id, rule)
                elif seccion == "lista_obligatoria":
                    _lint_lista_obligatoria(c, hallazgos, rule_id)
                elif seccion == "patron_cantidad":
                    _lint_patron_cantidad(c, hallazgos, rule_id)
                elif seccion == "conteo_nodos":
                    _lint_conteo_nodos(c, hallazgos, rule_id)
                elif seccion == "paginacion":
                    _lint_paginacion(c, hallazgos, rule_id)
                elif seccion == "extraccion":
                    _lint_extraccion(c, hallazgos, rule_id)
                _lint_xpath(c, hallazgos, rule_id, seccion)
    _lint_contexto(rules, hallazgos)
    _lint_secciones_desconocidas(rules, hallazgos)
    _lint_ids_duplicados(rules, hallazgos)
    return hallazgos


def linter_o_alzar(rules_data: dict) -> None:
    """Levanta `DSLValidationError` si el DSL tiene errores de carga."""
    hallazgos = linter(rules_data)
    if hallazgos:
        detalle = "\n  - ".join(hallazgos)
        raise DSLValidationError(f"{len(hallazgos)} error(es) de configuración DSL:\n  - {detalle}")
