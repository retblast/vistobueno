"""Extracción y normalización de un DOCX para el motor de reglas.

Encapsula el acceso al paquete OPC (zip) y expone los árboles XML
necesarios (document.xml, footer1.xml, header1.xml) más los contextos
de selección de párrafos:

- "cuerpo": los párrafos del cuerpo REAL del documento (desde el heading
  "Introducción" hasta antes de "Referencias"/"Anexos"), excluyendo
  headings, párrafos vacíos y captions de tabla;
- "manuscrito": la prosa de TODO el manuscrito (carátula, preliminares,
  cuerpo, referencias y anexos), sin tablas, títulos ni contenido
  generado por Word (RN-15).

Ver unt_format_rules_schema.yaml para la convención completa de
mecanismo_verificable.

Partes OPC mínimas que admite el extractor:

- ``word/document.xml`` — **obligatoria**. Su raíz debe ser
  ``w:document`` en el namespace WordprocessingML y debe contener
  ``w:body``. Si el XML está truncado, la raíz es ajena o falta el
  cuerpo, se lanza ``InvalidDocumentError``.
- ``word/header*.xml`` y ``word/footer*.xml`` — opcionales. Se leen
  todas las partes que existan y cuyo XML sea válido.
- ``word/footnotes.xml`` — opcional; si existe y no está vacía, se
  parsea.
- ``word/_rels/document.xml.rels`` — opcional; solo se usa para resolver
  el destino de los hipervínculos (ORCID, M8/VA-16).

El extractor localiza las partes **por nombre**, no por las relaciones
de ``_rels/.rels`` ni por ``[Content_Types].xml``; esos archivos no se
validan aquí (la integridad del paquete se cubre en los tests del
factory). Un ZIP válido sin ``word/document.xml`` sigue lanzando
``KeyError``, que la API traduce a 422.
"""

import re
import zipfile
from copy import deepcopy
from dataclasses import dataclass, field

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
}

# Namespace del paquete de relaciones (`word/_rels/document.xml.rels`).
_RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

# Grado de certeza de la página asignada a un párrafo (M3/VA-04). No toda
# página se puede afirmar con la misma fuerza: un salto explícito del autor
# es un hecho estructural, mientras que `w:lastRenderedPageBreak` es una
# caché del render de Word y la ausencia de marcadores no prueba nada.
PAGINA_COMPROBADA = "comprobada"
PAGINA_ESTIMADA = "estimada"
PAGINA_DESCONOCIDA = "desconocida"


class InvalidDocumentError(ValueError):
    """El DOCX es un ZIP válido pero no contiene un documento Word procesable.

    Se lanza cuando ``word/document.xml`` tiene XML mal formado, cuando su
    raíz no es ``w:document`` (namespace ausente o ajeno) o cuando falta
    ``w:body``. También cuando una parte opcional presente (encabezado, pie
    o notas al pie) tiene XML mal formado. La API la traduce a 422 (B5); no
    debe usarse para defectos del servidor ni para paquetes que superan el
    límite de descompresión (esos siguen siendo ``zipfile.BadZipFile``).
    """


def _parsear_parte(datos: bytes, nombre: str) -> etree._Element:
    """Parsea una parte XML con un parser sin entidades externas.

    ``resolve_entities=False`` evita que un DOCX hostil use entidades para
    leer archivos locales (XXE); los DOCX legítimos no dependen de DTD ni
    de entidades. Cualquier XML mal formado se convierte en
    ``InvalidDocumentError`` para que la API responda 422 en vez de dejar
    escapar una excepción de lxml.

    Args:
        datos: Bytes descomprimidos de la parte.
        nombre: Nombre de la parte, para el mensaje de error.

    Returns:
        La raíz XML parseada.

    Raises:
        InvalidDocumentError: Si el XML está truncado o mal formado.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        return etree.fromstring(datos, parser=parser)
    except etree.XMLSyntaxError as e:
        raise InvalidDocumentError(f"XML inválido en '{nombre}': {e}") from e


def _validar_documento(document: etree._Element) -> None:
    """Exige la raíz WordprocessingML y el cuerpo del documento.

    Args:
        document: Raíz de ``word/document.xml``.

    Raises:
        InvalidDocumentError: Si la raíz no es ``w:document`` (incluye el
            caso de namespace ausente o ajeno) o si falta ``w:body``.
    """
    if document.tag != W + "document":
        raise InvalidDocumentError(
            "la raíz de 'word/document.xml' no es WordprocessingML "
            f"(se encontró {document.tag!r}); se esperaba 'w:document'"
        )
    if document.find(W + "body") is None:
        raise InvalidDocumentError("'word/document.xml' no contiene 'w:body'")


# Cota de tamaño DESCOMPRIMIDO por parte del paquete OPC (defensa zip bomb,
# revisión 2026-10-13, hallazgo R2): la API limita la subida a 10 MB
# comprimidos, pero un ZIP hostil puede declarar entradas de pocos KB que se
# expanden a GBs al leerlas, agotando la memoria del servidor. 50 MB es un
# techo holgado para cualquier tesis real (document.xml rara vez pasa de unos
# pocos MB) y sobre el que ninguna parte legítima del formato Office tripa.
TAMANO_MAXIMO_PARTE_BYTES = 50 * 1024 * 1024


def _leer_parte(z: zipfile.ZipFile, nombre: str) -> bytes:
    """Lee una parte del paquete OPC acotando el tamaño descomprimido.

    El tope se aplica DURANTE la lectura, no sobre el `file_size` declarado
    en el central directory: ese campo puede estar falseado en un ZIP
    malicioso. Se leen como máximo `TAMANO_MAXIMO_PARTE_BYTES + 1` bytes;
    si la parte real es mayor, se lanza `zipfile.BadZipFile` (que la API
    ya traduce a 422 sin necesidad de manejo adicional).

    Args:
        z: Instancia `ZipFile` abierta sobre el documento DOCX.
        nombre: Nombre de la parte dentro del ZIP (ej. "word/document.xml").

    Returns:
        El contenido descomprimido de la parte.

    Raises:
        zipfile.BadZipFile: Si la parte descomprimida supera
            `TAMANO_MAXIMO_PARTE_BYTES` (posible zip bomb).
    """
    with z.open(nombre) as f:
        datos = f.read(TAMANO_MAXIMO_PARTE_BYTES + 1)
    if len(datos) > TAMANO_MAXIMO_PARTE_BYTES:
        raise zipfile.BadZipFile(
            f"parte '{nombre}' excede el límite de descompresión "
            f"({TAMANO_MAXIMO_PARTE_BYTES} bytes): posible zip bomb"
        )
    return datos


def text_of(node) -> str:
    """Concatena el texto de todos los nodos ``w:t`` descendientes de un nodo.

    Args:
        node: Nodo XML del que extraer el texto.

    Returns:
        El texto concatenado de todos los ``w:t`` encontrados.
    """
    return "".join(t.text or "" for t in node.iter(W + "t"))


HEADING_RE = re.compile(r"^(?:Heading|T[ií]tulo|Ttulo)\d*$", re.I)


def es_heading(val: str | None) -> bool:
    """¿El valor de un `w:pStyle` es un estilo de encabezado?

    Criterio ÚNICO del proyecto para "párrafo de título": estilos `Heading*`
    y `Título*`/`Titulo*`/`Ttulo*` (con o sin número). Lo comparten el
    extractor (contextos de cuerpo y carátula), el tokenizer (inferencia de
    tipo del DSL) y el check legacy `secuencia_titulos`, de modo que todos
    hablen del mismo criterio (revisión PR #45, punto 3).

    Args:
        val: Valor del atributo `w:pStyle` del párrafo (puede ser None).

    Returns:
        True si `val` corresponde a un estilo de encabezado; False si es
        None, vacío o un estilo distinto.
    """
    if not val:
        return False
    return HEADING_RE.match(val) is not None


def _texto_normalizado(node) -> str:
    """Texto de un párrafo normalizado: mayúsculas, whitespace colapsado."""
    return re.sub(r"\s+", " ", text_of(node)).upper().strip()


def _para_ancestor(node):
    cur = node
    while cur is not None and cur.tag != W + "p":
        cur = cur.getparent()
    return cur


def _rango_cuerpo(doc) -> tuple[list, int, int]:
    """Índices del rango del cuerpo real: párrafos top-level desde el primer
    heading "Introducción" hasta antes de "Referencias"/"Bibliografía"/"Anexos".

    Si no hay heading "Introducción", el rango cubre todo el documento
    (fallback robusto). Devuelve `(paras, start, end)` sobre
    `//w:body/w:p` (solo párrafos top-level; los de tabla quedan fuera).
    """
    paras = doc.xpath("//w:body/w:p", namespaces=NS)

    def _heading_idx(raw):
        """Índice de los párrafos con estilo de encabezado (Ttulo/Heading)."""
        res = []
        for i, p in enumerate(raw):
            pPr = p.find(W + "pPr")
            st = pPr.find(W + "pStyle") if pPr is not None else None
            val = st.get(W + "val") if st is not None else ""
            if es_heading(val):
                res.append(i)
        return res

    headings = _heading_idx(paras)

    def _timbre(pat, desde=0):
        """Primer heading (>= desde) cuyo texto normalizado matchea `pat`."""
        for i in headings:
            if i >= desde and pat.search(_texto_normalizado(paras[i])):
                return i
        return None

    inicio = _timbre(re.compile(r"^(?:(?:[IVXLCDM]+|\d+)\.\s*)?INTRODUCCI"))
    fin = None
    for pat in (re.compile(r"^REFERENCIAS"), re.compile(r"^BIBLIOGRAF"), re.compile(r"^ANEXOS")):
        fin = _timbre(pat, desde=inicio if inicio is not None else 0)
        if fin is not None:
            break

    start = inicio + 1 if inicio is not None else 0
    end = fin if fin is not None else len(paras)
    return paras, start, end


def parrafos_indice_word(bloque) -> list:
    """Párrafos de un control de tabla de contenidos de Word."""
    if bloque.tag != W + "sdt":
        return []
    galeria = bloque.find(f"{W}sdtPr/{W}docPartObj/{W}docPartGallery")
    contenido = bloque.find(W + "sdtContent")
    if galeria is None or galeria.get(W + "val") != "Table of Contents" or contenido is None:
        return []
    return contenido.findall(W + "p")


def _titulos_preliminares(doc) -> set:
    """Encabezados anteriores al cuerpo, incluso en el índice automático."""
    paras, inicio, fin = _rango_cuerpo(doc)
    limite = inicio - 1 if inicio else fin
    cuerpo = doc.find(W + "body")
    if cuerpo is None:
        return set()
    corte = paras[limite] if limite < len(paras) else None
    titulos = set()
    for bloque in cuerpo:
        if bloque is corte:
            break
        candidatos = [bloque] if bloque.tag == W + "p" else parrafos_indice_word(bloque)
        for p in candidatos:
            estilo = p.find(f"{W}pPr/{W}pStyle")
            style_id = estilo.get(W + "val", "") if estilo is not None else ""
            if es_heading(style_id) or (
                bloque.tag == W + "sdt"
                and style_id.casefold() in {"tocheading", "ttulotdc", "titulotdc"}
            ):
                titulos.add(p)
    return titulos


def _cuerpo_paras(doc) -> set:
    """Párrafos del cuerpo real del documento (para reglas de formato).

    El cuerpo empieza en el primer heading "Introducción" y termina antes
    del primer heading "Referencias"/"Bibliografía"/"Anexos". Quedan fuera
    los headings (los títulos de capítulo van centrados y con su propio
    tamaño), los párrafos vacíos (separadores) y los captions de tabla
    "Nota."/"Fuente." (tipografía APA legítima que el manual no prescribe).
    Si el documento no tiene heading "Introducción", todo el documento es
    candidato (fallback robusto).

    Solo se consideran párrafos top-level de `w:body`; los que viven dentro
    de una tabla quedan excluidos por construcción.
    """
    paras, start, end = _rango_cuerpo(doc)
    result = set()
    for i in range(start, end):
        p = paras[i]
        pPr = p.find(W + "pPr")
        st = pPr.find(W + "pStyle") if pPr is not None else None
        val = st.get(W + "val") if st is not None else ""
        if es_heading(val):
            continue
        texto = _texto_normalizado(p)
        if not texto or re.match(r"^(NOTA|FUENTE)[.\s]", texto):
            continue
        result.add(p)
    return result


def _cuerpo_prosa(doc, styles=None) -> set:
    """Párrafos de prosa del cuerpo (subconjunto de `_cuerpo_paras`).

    La alineación justificada del manual se exige al texto continuo, no a
    los elementos que tienen tipografía propia. Sobre `_cuerpo_paras` se
    excluyen además:

    - ítems de lista: `w:numPr` directo o estilo cuyo `w:name` es
      `List Paragraph` (el identificador cambia entre Word en español e
      inglés, el nombre visible no);
    - títulos de tabla y figura: estilo cuyo `w:name` contiene `caption`;
    - líneas de leyenda de fórmula (`---: ...`).

    Se filtra por **nombre de estilo** y no por identificador para que
    funcione con `Descripcin`/`Caption` o `Prrafodelista`/`ListParagraph`
    (revisión PR #100).
    """
    resolutor = ResolvedorFormato(styles)
    result = set()
    for p in _cuerpo_paras(doc):
        pPr = p.find(W + "pPr")
        st = pPr.find(W + "pStyle") if pPr is not None else None
        style_id = st.get(W + "val") if st is not None else None
        nombres = [n.lower() for n in resolutor.nombres_estilo(style_id)]
        if pPr is not None and pPr.find(W + "numPr") is not None:
            continue
        if any("list paragraph" in n for n in nombres):
            continue
        if any("caption" in n for n in nombres):
            continue
        if re.match(r"^[-–—]{2,}\s*:", _texto_normalizado(p)):
            continue
        result.add(p)
    return result


# Estilos de párrafo cuyo contenido genera Word (índice de contenidos, lista
# de tablas y de figuras). No son prosa del autor: su tipografía viene de los
# estilos del campo, no de lo que escribió el estudiante (RN-15).
def es_estilo_entrada_indice(style_id: str | None) -> bool:
    """¿El identificador es un estilo de entrada de índice de Word?"""
    return bool(style_id and re.fullmatch(r"(?:toc|tdc)[1-9]", style_id, re.I))


# Estilos de título de tabla o de figura. El manual prescribe su formato
# (APA) y no el de la prosa (RN-15).
_REX_ESTILO_CAPTION = re.compile(r"^(caption|descripcin|descripcion)$", re.I)


def _es_estilo_generado(style_id: str | None, resolutor: ResolvedorFormato) -> bool:
    """¿El estilo del párrafo corresponde a contenido generado por Word?

    Se reconoce por el identificador (`TOC1`, `TDC1`) y por el nombre
    visible (`toc 1`, `table of figures`), que es el que Word escribe en el
    documento.
    """
    if es_estilo_entrada_indice(style_id):
        return True
    for nombre in resolutor.nombres_estilo(style_id) if style_id else []:
        n = nombre.strip().lower()
        if n.startswith("toc ") or n in ("table of figures", "table of contents"):
            return True
    return False


def _es_estilo_caption(style_id: str | None, resolutor: ResolvedorFormato) -> bool:
    """¿El estilo del párrafo es el de un título de tabla o de figura?"""
    if style_id and _REX_ESTILO_CAPTION.match(style_id):
        return True
    for nombre in resolutor.nombres_estilo(style_id) if style_id else []:
        if nombre.strip().lower() == "caption":
            return True
    return False


_REX_NOTA_APA = re.compile(r"^(NOTA|FUENTE)\.")


def _es_nota_de_tabla_o_figura(p, texto: str, resolutor: ResolvedorFormato) -> bool:
    """Reconoce leyendas APA después de una tabla, figura o título de figura."""
    if not _REX_NOTA_APA.match(texto):
        return False
    anterior = p.getprevious()
    while anterior is not None and anterior.tag == W + "p":
        if next(anterior.iter(W + "drawing"), None) is not None:
            return True
        estilo = anterior.find(f"{W}pPr/{W}pStyle")
        style_id = estilo.get(W + "val") if estilo is not None else None
        if _es_estilo_caption(style_id, resolutor):
            return True
        texto_anterior = _texto_normalizado(anterior)
        if texto_anterior and not _REX_NOTA_APA.match(texto_anterior):
            return False
        anterior = anterior.getprevious()
    return anterior is not None and anterior.tag == W + "tbl"


def _manuscrito_prosa(doc, styles=None) -> set:
    """Párrafos de prosa de TODO el manuscrito (RN-15).

    Cubre carátula, preliminares, cuerpo, referencias y anexos. El manual
    prescribe Times New Roman en el «Formato general» (párr. 126-127) y en
    cada elemento de la carátula (párr. 148-183), así que la fuente se
    exige en toda la prosa del manuscrito.

    Quedan fuera, con un alcance declarado:

    - el contenido de las tablas: los párrafos de una tabla no son de nivel
      superior y el manual no prescribe su tipografía;
    - los títulos (estilos de encabezado): tienen tipografía propia;
    - las entradas generadas por Word (índice de contenidos, lista de
      tablas y de figuras): las produce un campo, no el autor;
    - los títulos de tabla y de figura (estilo «caption»);
    - las notas «Nota.»/«Fuente.» que acompañan a las tablas;
    - los párrafos vacíos.
    """
    resolutor = ResolvedorFormato(styles)
    resultado = set()
    for p in doc.xpath("//w:body/w:p", namespaces=NS):
        pPr = p.find(W + "pPr")
        st = pPr.find(W + "pStyle") if pPr is not None else None
        style_id = st.get(W + "val") if st is not None else None
        if es_heading(style_id):
            continue
        texto = _texto_normalizado(p)
        if not texto or _es_nota_de_tabla_o_figura(p, texto, resolutor):
            continue
        if _es_estilo_generado(style_id, resolutor) or _es_estilo_caption(style_id, resolutor):
            continue
        resultado.add(p)
    return resultado


def _secciones_cuerpo(doc) -> set:
    """Conjunto de `w:sectPr` que rigen el cuerpo real del documento.

    Cada párrafo pertenece a la sección que termina en el primer `w:sectPr`
    en orden de documento con posición mayor o igual a la suya (si el mismo
    párrafo trae un `w:sectPr` en `pPr`, esa es su sección). Devolvemos
    las secciones que gobiernan el rango semántico del cuerpo, para que las
    reglas de márgenes validen las páginas del texto (las que el manual
    regula) y no las secciones landscape de anexos con tablas, que Word
    legitima con los márgenes rotados (bottom↔left).

    Si el rango está vacío o sin párrafos, todo el documento es candidato
    (fallback robusto): `secciones = TODOS los sectPr`.
    """
    paras, start, end = _rango_cuerpo(doc)
    sectprs = doc.xpath("//w:sectPr", namespaces=NS)
    # Orden de documento: lxml mantiene proxies estables para un mismo nodo
    # mientras el root del documento tenga referencias fuertes (misma regla
    # que _paginacion_para), así los elementos sirven como clave de dict.
    rank = {el: i for i, el in enumerate(doc.iter())}

    gobernantes: set = set()
    for p in paras[start:end]:
        for s in sectprs:
            if rank[s] >= rank[p]:
                gobernantes.add(s)
                break

    if not gobernantes:
        return set(sectprs)
    return gobernantes


def _caratula_paras(doc) -> set:
    """Párrafos top-level de la carátula (primera sección del documento).

    La carátula es una unidad estructural que Word delimita con un salto de
    sección (`w:pPr/w:sectPr`): todos los párrafos del body anteriores al
    primer salto pertenecen a ella. Limitando las reglas de carátula a este
    conjunto se evitan falsos positivos por keywords ("universidad",
    "facultad", "trujillo"...) que aparecen además en el cuerpo (handover
    issue #3).

    Si el documento no trae ningún salto de sección (una sola sección), no
    hay forma estructural de delimitar la carátula y se devuelve todo el
    body como candidato (fallback robusto).
    """
    paras = doc.xpath("//w:body/w:p", namespaces=NS)
    limite = len(paras)
    for i, p in enumerate(paras):
        pPr = p.find(W + "pPr")
        if pPr is not None and pPr.find(W + "sectPr") is not None:
            limite = i
            break
    return set(paras[:limite])


def _caratula_ficha_paras(doc) -> set:
    """Párrafos de la carátula incluyendo el que cierra la sección.

    Igual que `_caratula_paras`, pero el conjunto también incluye el primer
    párrafo que contiene un `w:pPr/w:sectPr` (el salto de sección que
    delimita la carátula). Ese párrafo suele llevar la ciudad y el año
    (`Trujillo - Perú, 2026`), que la ficha de depósito necesita capturar
    para `dc.date.issued` y `dc.title` (handover AUD-26).
    """
    paras = doc.xpath("//w:body/w:p", namespaces=NS)
    limite = len(paras)
    for i, p in enumerate(paras):
        pPr = p.find(W + "pPr")
        if pPr is not None and pPr.find(W + "sectPr") is not None:
            limite = i + 1
            break
    else:
        # Sin salto de sección no hay forma estructural de delimitar la
        # carátula. Se corta en el primer encabezado (RESUMEN, DEDICATORIA,
        # ÍNDICE...): lo que sigue ya es cuerpo y no debe competir por el
        # año de portada (AUD-26: una referencia «López, J. 2024.» no puede
        # ganarle al año de la carátula). Sin encabezados, todo el body sigue
        # siendo candidato (fallback robusto).
        for i, p in enumerate(paras):
            pPr = p.find(W + "pPr")
            st = pPr.find(W + "pStyle") if pPr is not None else None
            val = st.get(W + "val") if st is not None else ""
            if es_heading(val):
                limite = i
                break
    return set(paras[:limite])


class CicloEstilosError(ValueError):
    """Ciclo en la cadena `basedOn` de los estilos de Word.

    Un ciclo no debe tumbar la validación completa: el analizador que
    resuelve el formato lo captura y reporta el ciclo como incumplimiento,
    porque un documento con estilos cíclicos no permite conocer el formato
    efectivo y, por tanto, no puede darse por bueno.
    """


@dataclass
class _Estilo:
    """Estilo de Word reducido a lo que necesita el resolvedor de formato."""

    tipo: str
    based_on: str | None
    rpr: etree._Element | None
    ppr: etree._Element | None
    nombre: str | None = None


def _qname(nombre: str) -> str:
    """Convierte `w:rFonts` en `{namespace}rFonts`."""
    if ":" in nombre:
        prefijo, local = nombre.split(":", 1)
        uri = NS.get(prefijo)
        if uri is None:
            raise ValueError(f"prefijo de namespace desconocido en propiedad: {prefijo}")
        return "{" + uri + "}" + local
    return W + nombre


def _parsear_propiedad(propiedad: str) -> tuple[str, str | None]:
    """Separa `w:rFonts/@w:ascii` en (tag, atributo).

    Sin `/@`, la propiedad es un toggle OOXML (`w:b`): su sola presencia
    activa el valor y `w:val="0"` lo desactiva.
    """
    if "/@" in propiedad:
        elemento, atributo = propiedad.split("/@", 1)
        return _qname(elemento), _qname(atributo)
    return _qname(propiedad), None


def _apagado(valor: str | None) -> bool:
    """Valor OOXML de un toggle apagado (`0`, `false`, `off`)."""
    return valor is not None and str(valor).strip().lower() in ("0", "false", "off")


class ResolvedorFormato:
    """Resuelve el formato efectivo de un run o párrafo según Word.

    Precedencia (de mayor a menor):

    1. formato directo (`w:rPr` del run / `w:pPr` del párrafo);
    2. estilo de carácter del run (`w:rStyle`) y su cadena `basedOn`;
    3. estilo de párrafo (`w:pStyle`, o el estilo de párrafo por defecto)
       y su cadena `basedOn` (sus `w:rPr`/`w:pPr`);
    4. `w:docDefaults` (`w:rPrDefault`/`w:pPrDefault`).

    Límites declarados (M1/VA-02): no resuelve temas (`w:asciiTheme`),
    numeración (`w:numPr`), formato condicional de tablas, estilos de tabla
    ni cambios de formato con seguimiento (`w:rPrChange`/`w:pPrChange`).
    Si la propiedad no aparece en ninguna capa devuelve `None` (el analizador
    la reporta como `(ausente)`), salvo los toggles, que Word considera
    apagados por defecto y devuelven `"0"`.

    Un ciclo en `basedOn` lanza `CicloEstilosError`: no se puede inventar un
    formato efectivo para un documento cuyos estilos se referencian en
    círculo.
    """

    def __init__(self, styles: etree._Element | None):
        self._estilos: dict[str, _Estilo] = {}
        self._doc_rpr: etree._Element | None = None
        self._doc_ppr: etree._Element | None = None
        self._defecto_parrafo: str | None = None
        self._defecto_caracter: str | None = None
        if styles is not None:
            self._cargar(styles)

    def _cargar(self, styles: etree._Element) -> None:
        dd = styles.find(W + "docDefaults")
        if dd is not None:
            rpr_default = dd.find(W + "rPrDefault")
            if rpr_default is not None:
                self._doc_rpr = rpr_default.find(W + "rPr")
            ppr_default = dd.find(W + "pPrDefault")
            if ppr_default is not None:
                self._doc_ppr = ppr_default.find(W + "pPr")

        for st in styles.findall(W + "style"):
            sid = st.get(W + "styleId")
            if not sid:
                continue
            based = st.find(W + "basedOn")
            nombre = st.find(W + "name")
            self._estilos[sid] = _Estilo(
                tipo=st.get(W + "type", ""),
                based_on=based.get(W + "val") if based is not None else None,
                rpr=st.find(W + "rPr"),
                ppr=st.find(W + "pPr"),
                nombre=nombre.get(W + "val") if nombre is not None else None,
            )
            if _apagado(st.get(W + "default")) or st.get(W + "default") not in (
                "1",
                "true",
                "on",
            ):
                continue
            if st.get(W + "type") == "paragraph":
                self._defecto_parrafo = sid
            elif st.get(W + "type") == "character":
                self._defecto_caracter = sid

    def _cadena(self, style_id: str | None) -> list[_Estilo]:
        """Estilos de una cadena `basedOn`, con detección de ciclos."""
        cadena: list[_Estilo] = []
        vistos: set[str] = set()
        orden: list[str] = []
        actual = style_id
        while actual:
            if actual in vistos:
                orden.append(actual)
                raise CicloEstilosError("ciclo de estilos: " + " -> ".join(orden))
            vistos.add(actual)
            orden.append(actual)
            estilo = self._estilos.get(actual)
            if estilo is None:
                break
            cadena.append(estilo)
            actual = estilo.based_on
        return cadena

    def nombres_estilo(self, style_id: str | None = None) -> list[str]:
        """Nombres visibles (`w:name`) de un estilo y su cadena `basedOn`.

        Sin `style_id` se parte del estilo de párrafo predeterminado. Un
        ciclo no debe tumbar la extracción: se devuelven los nombres
        acumulados hasta el ciclo y el analizador de formato reportará el
        incumplimiento por su cuenta.
        """
        try:
            cadena = self._cadena(style_id or self._defecto_parrafo)
        except CicloEstilosError:
            return []
        return [estilo.nombre for estilo in cadena if estilo.nombre]

    @staticmethod
    def _leer(pr, tag: str, atributo: str | None) -> str | None:
        """Lee una propiedad de un `w:rPr`/`w:pPr` (o devuelve `None`)."""
        if pr is None:
            return None
        el = pr.find(tag)
        if el is None:
            return None
        if atributo is None:
            return "0" if _apagado(el.get(W + "val")) else "1"
        return el.get(atributo)

    def _leer_en_cadena(
        self, cadena: list[_Estilo], tag: str, atributo: str | None, *, run: bool
    ) -> str | None:
        for estilo in cadena:
            pr = estilo.rpr if run else estilo.ppr
            valor = self._leer(pr, tag, atributo)
            if valor is not None:
                return valor
        return None

    def _resolver_run(self, run, tag: str, atributo: str | None) -> str | None:
        rpr = run.find(W + "rPr")
        valor = self._leer(rpr, tag, atributo)
        if valor is not None:
            return valor

        # Estilo de carácter explícito (o el estilo de carácter por defecto).
        style_id = None
        if rpr is not None:
            rstyle = rpr.find(W + "rStyle")
            if rstyle is not None:
                style_id = rstyle.get(W + "val")
        if style_id is None:
            style_id = self._defecto_caracter
        valor = self._leer_en_cadena(self._cadena(style_id), tag, atributo, run=True)
        if valor is not None:
            return valor

        # Estilo de párrafo (o el estilo de párrafo por defecto).
        parrafo = _para_ancestor(run)
        style_id = None
        if parrafo is not None:
            ppr = parrafo.find(W + "pPr")
            if ppr is not None:
                pstyle = ppr.find(W + "pStyle")
                if pstyle is not None:
                    style_id = pstyle.get(W + "val")
        if style_id is None:
            style_id = self._defecto_parrafo
        valor = self._leer_en_cadena(self._cadena(style_id), tag, atributo, run=True)
        if valor is not None:
            return valor

        valor = self._leer(self._doc_rpr, tag, atributo)
        if valor is not None:
            return valor
        return "0" if atributo is None else None

    def _resolver_parrafo(self, parrafo, tag: str, atributo: str | None) -> str | None:
        ppr = parrafo.find(W + "pPr")
        valor = self._leer(ppr, tag, atributo)
        if valor is not None:
            return valor

        style_id = None
        if ppr is not None:
            pstyle = ppr.find(W + "pStyle")
            if pstyle is not None:
                style_id = pstyle.get(W + "val")
        if style_id is None:
            style_id = self._defecto_parrafo
        valor = self._leer_en_cadena(self._cadena(style_id), tag, atributo, run=False)
        if valor is not None:
            return valor

        valor = self._leer(self._doc_ppr, tag, atributo)
        if valor is not None:
            return valor
        return "0" if atributo is None else None

    def formato_efectivo(self, nodo, propiedad: str) -> str | None:
        """Valor efectivo de `propiedad` para un run o párrafo."""
        tag, atributo = _parsear_propiedad(propiedad)
        if nodo.tag == W + "r":
            return self._resolver_run(nodo, tag, atributo)
        if nodo.tag == W + "p":
            return self._resolver_parrafo(nodo, tag, atributo)
        run = nodo
        while run is not None and run.tag != W + "r":
            run = run.getparent()
        if run is not None:
            return self._resolver_run(run, tag, atributo)
        parrafo = _para_ancestor(nodo)
        if parrafo is not None:
            return self._resolver_parrafo(parrafo, tag, atributo)
        return None


@dataclass(frozen=True)
class PaginaFisica:
    """Página asignada a un párrafo y el grado de certeza de esa asignación."""

    numero: int
    certeza: str


def _booleano_apagado(el) -> bool:
    """¿El booleano OOXML está desactivado de forma explícita?

    `w:pageBreakBefore w:val="0"` (o `false`/`off`) NO crea un salto. Antes
    se trataba cualquier presencia del nodo como un salto (M3/VA-04).
    """
    val = el.get(W + "val")
    return val is not None and val.strip().lower() in {"0", "false", "off"}


def _salta_pagina_por_seccion(sect) -> bool:
    """¿Este `w:sectPr` obliga a que la sección siguiente empiece en otra página?

    `w:type` vale `nextPage` por defecto. `continuous` y `nextColumn` no
    cambian de página. `evenPage`/`oddPage` sí, aunque pueden dejar una
    página en blanco: el mapa los cuenta como un salto (límite documentado).
    """
    tipo = sect.find(W + "type")
    valor = (tipo.get(W + "val") if tipo is not None else None) or "nextPage"
    return valor.strip().lower() not in {"continuous", "nextcolumn"}


def _parrafo_tiene_contenido(p) -> bool:
    """¿El párrafo puede consumir espacio de la página?

    Un párrafo vacío (solo marcadores de salto o espacios) no aleja al
    siguiente del inicio de página. Se excluye `w:br w:type="page"` porque
    es el salto, no contenido; los demás `w:br` (línea nueva) sí ocupan
    espacio.
    """
    for el in p.iter():
        if el.tag == W + "t":
            if (el.text or "").strip():
                return True
        elif el.tag in (W + "drawing", W + "pict", W + "object", W + "sym", W + "tab"):
            return True
        elif el.tag == W + "br" and el.get(W + "type") != "page":
            return True
    return False


def _paginacion_para(document) -> dict:
    """Calcula el mapa de paginación (párrafo -> `PaginaFisica`).

    Word persiste en el XML cuatro señales de salto de página:

    - ``w:br w:type="page"``: salto explícito del autor (estructural).
    - ``w:pPr/w:pageBreakBefore``: el párrafo arranca en página nueva
      (estructural); ``w:val="0"`` lo desactiva.
    - ``w:pPr/w:sectPr`` con tipo distinto de ``continuous``/``nextColumn``:
      la sección siguiente empieza en otra página (estructural).
    - ``w:lastRenderedPageBreak``: caché del render de Word (estimada).

    Se recorren los párrafos en orden de documento y se procesan los saltos
    en el orden en que aparecen. Un párrafo con `pageBreakBefore` pertenece
    a la página nueva; los saltos internos (`w:br`, `lastRenderedPageBreak`)
    se cuentan todos y avanzan la página del contenido siguiente. Un párrafo
    puede cruzar una página: se le asigna la página donde empieza.

    Cada asignación lleva su grado de certeza:

    - ``comprobada``: el párrafo empieza en un salto estructural (o es el
      inicio del documento). El número absoluto supone que los saltos
      anteriores también están marcados; el límite está documentado.
    - ``estimada``: la página se deduce de la caché de render de Word
      (`lastRenderedPageBreak`), que puede estar desactualizada.
    - ``desconocida``: no hay marcador; el texto pudo fluir a otra página
      sin que el XML lo registre.

    La página 1 es la carátula (aunque el manual indique que no se enumera
    visualmente, se cuenta para el correlativo del resto del documento).
    """
    # El mapa usa como clave el ELEMENTO (proxy lxml) y no `id()`: los
    # proxies se liberan y recrean (su `id()` cambia) si no hay una
    # referencia fuerte, lo que rompería las consultas posteriores.
    paginacion: dict = {}
    pagina = 1
    # El primer párrafo empieza en la página 1: no hay ambigüedad.
    inicio_comprobado = True
    # Si el documento trae la caché de render, Word ya insertó los cortes
    # naturales: ausencia de marcador significa "misma página" (estimada).
    tiene_render = next(document.iter(W + "lastRenderedPageBreak"), None) is not None

    for p in document.xpath("//w:body//w:p", namespaces=NS):
        ppr = p.find(W + "pPr")
        pbb = ppr.find(W + "pageBreakBefore") if ppr is not None else None
        if pbb is not None and not _booleano_apagado(pbb):
            # `pageBreakBefore` afecta al PROPIO párrafo (M3/VA-04).
            pagina += 1
            inicio_comprobado = True

        if inicio_comprobado:
            certeza = PAGINA_COMPROBADA
        elif tiene_render:
            certeza = PAGINA_ESTIMADA
        else:
            certeza = PAGINA_DESCONOCIDA
        paginacion[p] = PaginaFisica(pagina, certeza)

        saltos = 0
        saltos_estructurales = 0
        for el in p.iter():
            if el.tag == W + "lastRenderedPageBreak":
                saltos += 1
            elif el.tag == W + "br" and el.get(W + "type") == "page":
                saltos += 1
                saltos_estructurales += 1

        sect = ppr.find(W + "sectPr") if ppr is not None else None
        if sect is not None and _salta_pagina_por_seccion(sect):
            saltos += 1
            saltos_estructurales += 1

        if saltos:
            # Varios saltos en el mismo párrafo cuentan todos: el contenido
            # siguiente puede quedar varias páginas más adelante.
            pagina += saltos
            # El siguiente párrafo empieza en página nueva. Solo es
            # comprobada si todos los saltos fueron estructurales; si alguno
            # vino de la caché de Word, la certeza baja a estimada.
            inicio_comprobado = saltos_estructurales == saltos
        elif not _parrafo_tiene_contenido(p):
            # Párrafo vacío: el siguiente sigue en el inicio de página.
            pass
        else:
            inicio_comprobado = False

    return paginacion


@dataclass
class ExtractedDocx:
    """Árboles XML extraídos + caché XPath + paginación física.

    `headers`/`footers` contienen TODAS las partes del paquete
    (`header1.xml`, `header2.xml`, ...). Los accesores `header`/`footer`
    (propiedades) devuelven la primera parte, por compatibilidad con el
    motor legacy (`checks.py` consulta `part("footer")`).
    """

    document: etree._Element
    headers: list
    footers: list
    footnotes: etree._Element | None
    _cuerpo: set
    # Subconjunto de `_cuerpo` con solo prosa: sin listas, captions de tabla
    # ni líneas de leyenda. La alineación justificada se exige solo aquí
    # (revisión PR #100).
    _cuerpo_prosa: set = field(default_factory=set, repr=False)
    # Párrafos de la carátula (primera sección; issue handover #3): las
    # reglas de carátula validan SOLO estos, no keywords repetidas en el cuerpo.
    _caratula: set = field(default_factory=set, repr=False)
    _titulos_preliminares: set = field(default_factory=set, repr=False)
    # Párrafos de prosa de todo el manuscrito (RN-15): carátula,
    # preliminares, cuerpo, referencias y anexos. Sin tablas, títulos ni
    # contenido generado por Word.
    _manuscrito: set = field(default_factory=set, repr=False)
    # Párrafos de la carátula **más el párrafo que cierra la sección** (el
    # `w:p` con `w:pPr/w:sectPr` que lleva la ciudad y el año). Usado por las
    # reglas de la ficha de depósito (diseño 17, AUD-26).
    _caratula_ficha: set = field(default_factory=set, repr=False)
    # Secciones que rigen el cuerpo real (issue handover #2): las reglas de
    # márgenes validan solo estas, excluyendo secciones landscape de anexos.
    _secciones_cuerpo: set = field(default_factory=set, repr=False)
    # Caché de consultas XPath (F4): clave (parte, contexto, xpath). Evita
    # re-ejecutar la misma consulta por cada analizador de la regla.
    _cache: dict = field(default_factory=dict, repr=False)
    # Árboles reducidos a la carátula (RI-07). Permiten evaluar los XPath con
    # `following/preceding-sibling::` sobre un body con solo los párrafos de
    # carátula, en vez de recorrer todo el documento y filtrar después.
    _arboles_caratula: dict = field(default_factory=dict, repr=False)
    # Paginación física (ítem 1 de la Fase 2, corregida en M3/VA-04):
    # párrafo -> `PaginaFisica` (número + grado de certeza), calculada a
    # partir de los saltos que Word persiste en el XML.
    _paginacion: dict = field(default_factory=dict, repr=False)
    # `word/styles.xml` (opcional): de aquí sale el formato heredado de los
    # estilos de párrafo/carácter y de `docDefaults` (M1/VA-02). Si la parte
    # falta o está mal formada, queda `None` y las reglas afectadas reportan
    # la propiedad como `(ausente)` en vez de tumbar la validación.
    styles: etree._Element | None = None
    # Destinos de las relaciones de `word/document.xml.rels` (Id → Target).
    # Se usa para comprobar que el texto de un hipervínculo ORCID coincide
    # con su destino real (M8/VA-16); si la parte falta, queda vacío.
    relaciones: dict[str, str] = field(default_factory=dict, repr=False)
    # Resolvedor de formato efectivo, construido una vez por documento.
    _resolvedor: ResolvedorFormato | None = field(
        default=None, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        self._resolvedor = ResolvedorFormato(self.styles)

    def formato_efectivo(self, nodo, propiedad: str) -> str | None:
        """Valor efectivo de una propiedad de formato para un run o párrafo.

        Delega en `ResolvedorFormato`: formato directo → estilo de carácter →
        cadena del estilo de párrafo (`basedOn`) → `docDefaults`. Devuelve
        `None` cuando la propiedad no aparece en ninguna capa (el analizador
        la reporta como `(ausente)`).
        """
        if self._resolvedor is None:  # pragma: no cover - defensivo
            self._resolvedor = ResolvedorFormato(self.styles)
        return self._resolvedor.formato_efectivo(nodo, propiedad)

    @property
    def header(self) -> etree._Element | None:
        return self.headers[0] if self.headers else None

    @property
    def footer(self) -> etree._Element | None:
        return self.footers[0] if self.footers else None

    def is_cuerpo(self, node) -> bool:
        return _para_ancestor(node) in self._cuerpo

    def is_cuerpo_prosa(self, node) -> bool:
        """¿El nodo vive en un párrafo de prosa del cuerpo?"""
        return _para_ancestor(node) in self._cuerpo_prosa

    def is_manuscrito(self, node) -> bool:
        """¿El nodo vive en un párrafo de prosa del manuscrito (RN-15)?"""
        return _para_ancestor(node) in self._manuscrito

    def is_caratula(self, node) -> bool:
        """¿El nodo vive en un párrafo de la carátula (primera sección)?"""
        return _para_ancestor(node) in self._caratula

    def is_caratula_ficha(self, node) -> bool:
        """¿El nodo vive en la carátula **o en el párrafo que cierra la sección**?

        Para las reglas de la ficha de depósito: captura también el `w:p`
        con `w:pPr/w:sectPr` (ciudad y año) que la carátula pura excluye.
        """
        return _para_ancestor(node) in self._caratula_ficha

    def _nodo_seccion(self, node):
        """Ancestro `w:sectPr` del nodo (o el mismo si es un sectPr)."""
        cur = node
        while cur is not None and cur.tag != W + "sectPr":
            cur = cur.getparent()
        return cur

    def es_seccion_cuerpo(self, node) -> bool:
        """¿El nodo pertenece a una sección que rige el cuerpo real?"""
        return self._nodo_seccion(node) in self._secciones_cuerpo

    def es_seccion_landscape(self, node) -> bool:
        """¿El `w:pgMar` del nodo vive en una sección landscape?

        Word rota los márgenes en secciones landscape (bottom<->left,
        top<->right): el empaste sigue en el mismo borde físico. Las reglas
        de márgenes normalizan ese valor rotado antes de comparar.

        Detecta landscape por `w:orient="landscape"` y, como fallback, por
        geometría: una página físicamente más ancha que alta es landscape por
        definición. El fallback cubre generadores no-Word (conversiones desde
        PDF) que omiten `w:orient` (revisión PR #45, punto 2).
        """
        s = self._nodo_seccion(node)
        if s is None:
            return False
        sz = s.find(W + "pgSz")
        if sz is None:
            return False
        if sz.get(W + "orient") == "landscape":
            return True
        w = sz.get(W + "w")
        h = sz.get(W + "h")
        if w is None or h is None:
            return False
        try:
            return int(w) > int(h)
        except ValueError:
            return False

    def _pagina_de(self, node) -> PaginaFisica | None:
        """Información de página del párrafo que contiene `node`."""
        if node is None:
            return None
        p = _para_ancestor(node)
        return self._paginacion.get(p)

    def pagina_de(self, node) -> int | None:
        """Número físico de página de un párrafo (None si no es un párrafo
        del cuerpo del documento). Es la forma de "devolver también el
        número de página real" pedida en el ítem 1 de la Fase 2.

        El número es la mejor estimación disponible; para saber si está
        comprobado o solo estimado, usar `certeza_pagina_de()`.
        """
        info = self._pagina_de(node)
        return info.numero if info is not None else None

    def certeza_pagina_de(self, node) -> str | None:
        """Grado de certeza de la página de un párrafo (M3/VA-04).

        Devuelve ``PAGINA_COMPROBADA``, ``PAGINA_ESTIMADA`` o
        ``PAGINA_DESCONOCIDA``; ``None`` si el nodo no es un párrafo del
        cuerpo. La distinción evita afirmar una página cuando el XML no la
        respalda (sin marcadores o solo con la caché de render de Word).
        """
        info = self._pagina_de(node)
        return info.certeza if info is not None else None

    def pagina_confirmada_de(self, node) -> bool | None:
        """¿La página del párrafo está respaldada por un salto estructural?"""
        certeza = self.certeza_pagina_de(node)
        if certeza is None:
            return None
        return certeza == PAGINA_COMPROBADA

    def part(self, name: str) -> etree._Element | None:
        return {
            "document": self.document,
            "footer": self.footer,
            "header": self.header,
        }.get(name)

    def destino_relacion(self, rid: str | None) -> str | None:
        """Destino de una relación de `document.xml` (``None`` si no existe).

        Sirve para comprobar que el texto visible de un hipervínculo coincide
        con su destino real: en un DOCX el texto y el `Target` son
        independientes, así que un ORCID correcto puede apuntar a otra parte
        (M8/VA-16).
        """
        if not rid:
            return None
        return self.relaciones.get(rid)

    def _arboles(self, parte: str) -> list:
        return {
            "document": [self.document],
            "footer": self.footers,
            "header": self.headers,
        }.get(parte, [])

    def xpath(self, parte: str, xpath_expr: str, contexto: str = "todos") -> list:
        """Consulta XPath con cache por (parte, contexto, xpath).

        Es el punto único por el que los analizadores consultan los árboles:
        dos secciones con el mismo XPath comparten el resultado. Para encabe-
        zados/pies consulta TODAS las partes del tipo (`header*.xml`,
        `footer*.xml`) y combina los resultados. Con `contexto == "cuerpo"`
        se filtra por los párrafos del cuerpo real del documento; con
        `contexto == "cuerpo_prosa"`, por el subconjunto de prosa de ese
        cuerpo (sin listas, captions ni leyendas); con
        `contexto == "seccion_cuerpo"`, por las secciones que rigen ese
        cuerpo (márgenes, papel), lo que deja fuera las secciones landscape
        de anexos; con `contexto == "caratula"`, por los párrafos de la
        primera sección (carátula); con `contexto == "manuscrito"`, por la
        prosa de todo el manuscrito (RN-15). `titulos_preliminares` selecciona
        los títulos anteriores a la Introducción.
        """
        clave = (parte, contexto, xpath_expr)
        if clave in self._cache:
            return self._cache[clave]
        if parte == "document" and contexto in ("caratula", "caratula_ficha"):
            # RI-07: evaluar sobre un body con SOLO los párrafos de carátula.
            # Los ejes `following/preceding-sibling::` se resuelven así sobre
            # decenas de párrafos, no sobre todo el cuerpo de la tesis.
            arbol, mapa = self._arbol_caratula(contexto)
            encontrados = arbol.xpath(xpath_expr, namespaces=NS)
            if all(isinstance(n, etree._Element) for n in encontrados):
                nodos = [mapa.get(n, n) for n in encontrados]
            else:
                # Atributos, texto o escalares: se evalúa en el árbol completo
                # para conservar la semántica anterior sin traducciones frágiles.
                nodos = []
                for tree in self._arboles(parte):
                    nodos.extend(tree.xpath(xpath_expr, namespaces=NS))
                if contexto == "caratula":
                    nodos = [n for n in nodos if self.is_caratula(n)]
                else:
                    nodos = [n for n in nodos if self.is_caratula_ficha(n)]
        else:
            arboles = self._arboles(parte)
            if not arboles:
                raise ValueError(f"parte '{parte}' no disponible en este archivo")
            nodos = []
            for tree in arboles:
                nodos.extend(tree.xpath(xpath_expr, namespaces=NS))
            if contexto == "cuerpo":
                nodos = [n for n in nodos if self.is_cuerpo(n)]
            if contexto == "cuerpo_prosa":
                nodos = [n for n in nodos if self.is_cuerpo_prosa(n)]
            if contexto == "manuscrito":
                nodos = [n for n in nodos if self.is_manuscrito(n)]
            if contexto == "titulos_preliminares":
                nodos = [n for n in nodos if _para_ancestor(n) in self._titulos_preliminares]
            if contexto == "seccion_cuerpo":
                nodos = [n for n in nodos if self.es_seccion_cuerpo(n)]
        self._cache[clave] = nodos
        return nodos

    def _arbol_caratula(self, contexto: str) -> tuple[etree._Element, dict]:
        """Body reducido a la carátula y mapa nodo copia → nodo original.

        Se devuelven los nodos **originales** al caller mediante
        `_del_arbol_reducido`: la paginación (`pagina_de`) y los conjuntos
        `_caratula`/`_caratula_ficha` están indexados por los nodos reales del
        DOCX, no por las copias. El orden de los párrafos se conserva para que
        los ejes `sibling` y `position()` sigan significando lo mismo.
        """
        if contexto in self._arboles_caratula:
            return self._arboles_caratula[contexto]
        conjunto = self._caratula if contexto == "caratula" else self._caratula_ficha
        raiz = etree.Element(W + "document", nsmap=self.document.nsmap)
        cuerpo = etree.SubElement(raiz, W + "body")
        mapa: dict = {raiz: self.document, cuerpo: self.document.find(W + "body")}
        for parrafo in self.document.xpath("//w:body/w:p", namespaces=NS):
            if parrafo not in conjunto:
                continue
            copia = deepcopy(parrafo)
            cuerpo.append(copia)
            for original, clon in zip(parrafo.iter(), copia.iter(), strict=True):
                mapa[clon] = original
        self._arboles_caratula[contexto] = (raiz, mapa)
        return raiz, mapa


def _relaciones(xml_bytes: bytes | None) -> dict[str, str]:
    """Mapa Id → Target de `word/_rels/document.xml.rels` (vacío si falta).

    Solo se usa para resolver el destino de los hipervínculos (M8/VA-16). Un
    archivo ausente o mal formado deja el mapa vacío: las reglas que lo
    consultan fallan con «destino ausente», no tumban la validación.
    """
    raiz = _parsear_opcional(xml_bytes)
    if raiz is None:
        return {}
    return {
        rel.get("Id"): rel.get("Target")
        for rel in raiz.iter(f"{{{_RELS_NS}}}Relationship")
        if rel.get("Id") and rel.get("Target")
    }


def _parsear_opcional(xml_bytes: bytes | None) -> etree._Element | None:
    """Parsea una parte OPC opcional del DOCX.

    `word/styles.xml` no es obligatorio y un archivo mal formado no debe
    tumbar la validación completa (M1/VA-02): si falta o no parsea, se
    devuelve `None` y las reglas de formato reportan `(ausente)`. El parser
    desactiva entidades y red para no abrir XXE en partes no confiables.
    """
    if not xml_bytes:
        return None
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        return etree.fromstring(xml_bytes, parser=parser)
    except etree.XMLSyntaxError:
        return None


def extract(docx_path: str) -> ExtractedDocx:
    """Extrae y normaliza un DOCX para el motor de reglas.

    Abre el paquete OPC (zip) del documento y devuelve sus partes XML
    relevantes ya parseadas, listas para que ``checks.run_check`` las
    consulte. Además de los árboles XML, calcula la paginación física real
    (párrafo -> página) a partir de los saltos de página que Word persiste
    en el XML, para que el motor pueda correlacionar texto con número de
    página sin renderizar el documento.

    La extracción es robusta: soporta documentos con y sin heading
    "Introducción", maneja carátulas y secciones, y descarta párrafos
    vacíos, headings y captions de tabla ("Nota."/"Fuente.") que el manual
    no prescribe.

    Args:
        docx_path: Ruta al archivo .docx a extraer.

    Returns:
        Un ``ExtractedDocx`` con los árboles XML, la caché de consultas
        XPath, la paginación física y los metadatos del documento.

    Raises:
        zipfile.BadZipFile: Si el archivo no es un ZIP válido o una parte
            supera el límite de descompresión (posible zip bomb).
        InvalidDocumentError: Si ``word/document.xml`` (o una parte
            opcional presente) tiene XML mal formado, si la raíz no es
            ``w:document`` o si falta ``w:body``.
        KeyError: Si falta document.xml u otra parte esencial del DOCX.
    """
    with zipfile.ZipFile(docx_path) as z:
        names = z.namelist()
        document = _parsear_parte(_leer_parte(z, "word/document.xml"), "word/document.xml")
        _validar_documento(document)
        headers = [
            _parsear_parte(_leer_parte(z, n), n)
            for n in sorted(x for x in names if x.startswith("word/header") and x.endswith(".xml"))
        ]
        footers = [
            _parsear_parte(_leer_parte(z, n), n)
            for n in sorted(x for x in names if x.startswith("word/footer") and x.endswith(".xml"))
        ]
        footnotes_xml = (
            _leer_parte(z, "word/footnotes.xml") if "word/footnotes.xml" in names else None
        )
        footnotes = (
            _parsear_parte(footnotes_xml, "word/footnotes.xml")
            if footnotes_xml and len(footnotes_xml) > 0
            else None
        )
        styles = _parsear_opcional(
            _leer_parte(z, "word/styles.xml") if "word/styles.xml" in names else None
        )
        rels_xml = (
            _leer_parte(z, "word/_rels/document.xml.rels")
            if "word/_rels/document.xml.rels" in names
            else None
        )
        relaciones = _relaciones(rels_xml)

    return ExtractedDocx(
        document=document,
        headers=headers,
        footers=footers,
        footnotes=footnotes,
        _cuerpo=_cuerpo_paras(document),
        _cuerpo_prosa=_cuerpo_prosa(document, styles),
        _manuscrito=_manuscrito_prosa(document, styles),
        _titulos_preliminares=_titulos_preliminares(document),
        _caratula=_caratula_paras(document),
        _caratula_ficha=_caratula_ficha_paras(document),
        _secciones_cuerpo=_secciones_cuerpo(document),
        _paginacion=_paginacion_para(document),
        styles=styles,
        relaciones=relaciones,
    )
