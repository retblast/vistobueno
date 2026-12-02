"""Construcción del DOCX sintético a partir de la config (soporte de F6).

Contiene la definición del documento "bueno" (`configuracion_base`), los
helpers XML de WordprocessingML y la compilación del paquete OPC
(`compilar_docx`). No conoce reglas individuales: es un generador de
DOCX puro, sin lógica de mutaciones (ver `_mutations`).
"""

import tempfile
import zipfile

from _xml_constants import (
    ANS,
    CONTENT_TYPES,
    DOCUMENT_RELS,
    FOOTNOTES_CONTENT_TYPE,
    FOOTNOTES_REL,
    HEADER_RELS,
    HYPERLINK_REL,
    PNG_LOGO,
    PNS,
    RELS,
    RNS,
    STYLES_CONTENT_TYPE,
    WNS,
    WPN,
)

ANEXOS_BASE = [
    "Matriz de consistencia",
    "Instrumento(s) de recolección de datos",
    "Ficha técnica del instrumento",
    "Consentimiento informado",
    "Base de datos cuantitativa",
    "Reporte de similitud",
    "Carta de autorización institucional",
    "Declaración jurada",
    "Carta de autorización de publicación",
    "Juicio de expertos",
    "Base de datos cualitativa",
]

_HEADINGS_CUANT = [
    "DEDICATORIA",
    "JURADO EVALUADOR",
    "AGRADECIMIENTO",
    "ÍNDICE",
    "INDICE DE CONTENIDOS",
    "INDICE DE TABLAS",
    "INDICE DE FIGURAS",
    "PRESENTACIÓN",
    "RESUMEN",
    "ABSTRACT",
    "INTRODUCCIÓN",
    "1.3. EL PROBLEMA",
    "SITUACIÓN PROBLEMÁTICA",
    "ENUNCIADO DEL PROBLEMA",
    "JUSTIFICACIÓN O IMPORTANCIA",
    "OBJETIVOS",
    "1.5 VARIABLE(S) Y OPERACIONALIZACIÓN",
    "MARCO TEÓRICO",
    "ANTECEDENTES (ESTADO DEL ARTE)",
    "BASES TEÓRICAS",
    "METODOLOGÍA",
    "POBLACIÓN Y MUESTRA",
    "DISEÑO DE INVESTIGACIÓN",
    "INSTRUMENTO(S) USADO(S) EN LA RECOLECCIÓN DE DATOS",
    "MÉTODOS, TÉCNICAS Y PROCEDIMIENTOS USADOS EN EL ANÁLISIS E INTERPRETACIÓN DE DATOS",
    "RESULTADOS",
    "CONCLUSIONES",
    "REFERENCIAS",
    "ANEXOS",
]

# Cabeceras específicas del esquema cualitativo que, INSERTADAS entre las del
# plan cuantitativo, permiten reconocer AMBOS esquemas a la vez (el autómata
# salta las cabeceras que no matchean su transición actual).
_ANADIDAS_CUALITATIVO = [
    "CATEGORÍAS, MATRIZ DE CATEGORIZACIÓN Y UNIDAD DE ANÁLISIS",  # tras OBJETIVOS
    "PARTICIPANTES",  # tras METODOLOGÍA
    "INSTRUMENTOS USADOS EN LA RECOLECCIÓN DE INFORMACIÓN",  # tras DISEÑO DE INVESTIGACIÓN
    "MÉTODOS, TÉCNICAS, PROCEDIMIENTOS Y ESTRATEGIAS USADAS EN EL ANÁLISIS E INTERPRETACIÓN DE DATOS",  # tras MÉTODOS... DATOS
    "ANÁLISIS Y DISCUSIÓN DE RESULTADOS",  # tras lo anterior
]

_ANADIDAS_REVISION = [
    ("INTRODUCCIÓN", "METODOLOGÍA DE REVISIÓN"),
    ("BASES TEÓRICAS", "DESARROLLO O ANÁLISIS CRÍTICO DE LA LITERATURA"),
    ("RESULTADOS", "CONCLUSIONES Y RECOMENDACIONES"),
]

# Entradas del índice de contenidos (rito bajo "INDICE DE CONTENIDOS").
# Formato `(nivel, texto)` con `nivel` para el estilo `TDC{nivel}` (no es un
# encabezado: el analizador de TOC la reconoce como entrada). El texto copia
# el estilo de las plantillas UNT: número + título + número de página.
# - ítem 11 (indice_apunta_secciones): cada entrada apunta a un título real.
# - ítem 12 (indice_numeracion_jerarquica): capítulos I..VI consecutivos y
#   subsecciones K.x en orden preorder bajo su capítulo.
TDC_ENTRADAS_BASE = [
    (1, "PRESENTACIÓN iii"),
    (1, "RESUMEN v"),
    (1, "ABSTRACT vii"),
    (1, "I. INTRODUCCIÓN 8"),
    (2, "1.1. SITUACIÓN PROBLEMÁTICA 9"),
    (2, "1.2. ENUNCIADO DEL PROBLEMA 11"),
    (2, "1.3. JUSTIFICACIÓN O IMPORTANCIA 13"),
    (2, "1.4. OBJETIVOS 16"),
    (2, "1.5 VARIABLE(S) Y OPERACIONALIZACIÓN 18"),
    (1, "II. MARCO TEÓRICO 20"),
    (2, "2.1. ANTECEDENTES (ESTADO DEL ARTE) 21"),
    (2, "2.2. BASES TEÓRICAS 24"),
    (1, "III. METODOLOGÍA 27"),
    (2, "3.1. POBLACIÓN Y MUESTRA 28"),
    (2, "3.2. DISEÑO DE INVESTIGACIÓN 30"),
    (2, "3.3. INSTRUMENTO(S) USADO(S) EN LA RECOLECCIÓN DE DATOS 32"),
    (
        2,
        "3.4. MÉTODOS, TÉCNICAS Y PROCEDIMIENTOS USADOS EN EL ANÁLISIS E INTERPRETACIÓN DE DATOS 34",
    ),
    (1, "IV. RESULTADOS 37"),
    (1, "V. CONCLUSIONES 40"),
    (1, "VI. ANEXOS 42"),
]


# ---------------------------------------------------------------------------
# Helpers XML (portados de test_paridad_formatos / test_f3_mecanizacion).
# ---------------------------------------------------------------------------


def _run(texto: str, rpr_inner: str = "") -> str:
    rpr = f"<w:rPr>{rpr_inner}</w:rPr>" if rpr_inner else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{texto}</w:t></w:r>'


_FUENTE_PROSA = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>'


def _run_portada(spec: dict) -> str:
    """Run de portada; permite probar herencia y runs vacíos (M1).

    - `run_vacio`: antepone un run sin texto (no debe eximir al párrafo).
    - `sin_rpr`: no declara formato directo (lo aportan estilo/docDefaults).
    - `estilo_caracter`: usa `w:rStyle` en vez de `w:b`/`w:sz` directos.

    La fuente se declara siempre (salvo con `sin_rpr`): el manual prescribe
    Times New Roman en cada elemento de la carátula (RN-15).
    """
    if spec.get("sin_rpr"):
        run = _run(spec["texto"])
        if spec.get("run_vacio"):
            run = "<w:r/>" + run
        return run
    rpr = ""
    if spec.get("estilo_caracter"):
        rpr += f'<w:rStyle w:val="{spec["estilo_caracter"]}"/>'
    rpr += _FUENTE_PROSA
    if not spec.get("estilo_caracter"):
        if spec.get("negrita"):
            rpr += "<w:b/>"
        if spec.get("sz"):
            rpr += f'<w:sz w:val="{spec["sz"]}"/>'
    if spec.get("rpr"):
        rpr += spec["rpr"]
    run = _run(spec["texto"], rpr)
    if spec.get("run_vacio"):
        run = "<w:r/>" + run
    return run


def _cover_para(spec: dict) -> str:
    """Párrafo de la portada con alineación controlada.

    `estilo_parrafo` usa un estilo de párrafo y omite el `w:jc` directo
    (`sin_jc`), para probar que la alineación se hereda del estilo (M1).
    """
    if spec.get("logo"):
        return f"<w:p>{_logo(spec.get('ancho_cm', 6.73), spec.get('alto_cm', 4.84))}</w:p>"
    if spec.get("orcid"):
        rid = spec.get("rid", "rIdOrc")
        texto = spec.get("texto", "https://orcid.org/0000-0002-1825-0097")
        rpr = f"<w:rPr>{_FUENTE_PROSA}"
        rpr += f'<w:sz w:val="{spec["sz"]}"/>' if spec.get("sz") else ""
        rpr += "</w:rPr>"
        return (
            f'<w:p><w:pPr><w:jc w:val="{spec.get("jc", "center")}"/></w:pPr>'
            f'<w:hyperlink r:id="{rid}" xmlns:r="{RNS}">'
            f'<w:r>{rpr}<w:t xml:space="preserve">{texto}</w:t></w:r>'
            f"</w:hyperlink></w:p>"
        )
    jc = spec.get("jc", "center")
    ppr = ""
    if spec.get("estilo_parrafo"):
        ppr += f'<w:pStyle w:val="{spec["estilo_parrafo"]}"/>'
    if not spec.get("sin_jc"):
        ppr += f'<w:jc w:val="{jc}"/>'
    ppr_xml = f"<w:pPr>{ppr}</w:pPr>" if ppr else ""
    return f"<w:p>{ppr_xml}{_run_portada(spec)}</w:p>"


def _body_para(texto: str) -> str:
    """Párrafo de prosa que no es cuerpo (resumen, referencias, anexos).

    Declara la fuente del manuscrito (RN-15): el manual exige Times New
    Roman en el «Formato general» (párr. 126-127).
    """
    return f"<w:p>{_run(texto, _FUENTE_PROSA)}</w:p>"


def _cuerpo_runs(texto: str, rpr: str, cfg: dict) -> str:
    """Runs del cuerpo con las variantes de herencia/hipervínculo de M1.

    - `cuerpo_run_vacio`: antepone un run vacío.
    - `cuerpo_hipervinculo`: mete el texto (con `rpr` propio opcional) en un
      `w:hyperlink`; el analizador debe evaluarlo igual que un run normal.
    - `cuerpo_runs_extra`: añade runs adicionales (texto y `rpr` propios).
    """
    runs = []
    if cfg.get("cuerpo_run_vacio"):
        runs.append("<w:r/>")
    hiper = cfg.get("cuerpo_hipervinculo")
    if hiper:
        hiper = hiper if isinstance(hiper, dict) else {}
        runs.append(
            f'<w:hyperlink r:id="rIdOrc" xmlns:r="{RNS}">'
            f"{_run(hiper.get('texto', texto), hiper.get('rpr', rpr))}"
            f"</w:hyperlink>"
        )
    else:
        runs.append(_run(texto, rpr))
    for extra in cfg.get("cuerpo_runs_extra", []):
        runs.append(_run(extra["texto"], extra.get("rpr", rpr)))
    return "".join(runs)


def _cuerpo_para(texto: str, cfg: dict) -> str:
    """Párrafo de la última sección (contenido del cuerpo, estilos del manual).

    Los knobs `cuerpo_sin_formato`, `cuerpo_estilo`, `cuerpo_sin_pPr` y
    `cuerpo_estilo_caracter` permiten generar el equivalente con formato
    heredado de `word/styles.xml` (M1 / VA-02).
    """
    ppr = ""
    if cfg.get("cuerpo_estilo"):
        ppr += f'<w:pStyle w:val="{cfg["cuerpo_estilo"]}"/>'
    if not cfg.get("cuerpo_sin_formato") and not cfg.get("cuerpo_sin_pPr"):
        ppr += (
            f'<w:spacing w:line="{cfg["interlineado"]}" w:lineRule="auto"/>'
            f'<w:jc w:val="{cfg["jc_cuerpo"]}"/>'
            f'<w:ind w:firstLine="{cfg["sangria"]}"/>'
        )
    ppr_xml = f"<w:pPr>{ppr}</w:pPr>" if ppr else ""

    rpr = ""
    if not cfg.get("cuerpo_sin_formato"):
        if cfg.get("cuerpo_estilo_caracter"):
            rpr = f'<w:rStyle w:val="{cfg["cuerpo_estilo_caracter"]}"/>'
        elif not cfg.get("cuerpo_estilo"):
            rpr = (
                f'<w:rFonts w:ascii="{cfg["fuente"]}" w:hAnsi="{cfg["fuente"]}"/>'
                f'<w:sz w:val="{cfg["sz_cuerpo"]}"/><w:szCs w:val="{cfg["sz_cuerpo"]}"/>'
            )
    return f"<w:p>{ppr_xml}{_cuerpo_runs(texto, rpr, cfg)}</w:p>"


def _cuerpo_parrafo_extra(spec: dict) -> str:
    """Párrafo adicional del cuerpo con `pPr`/`rPr` propios (M1).

    Sirve para los casos de alcance de `alineacion_cuerpo`: listas
    (`w:numPr`), captions y leyendas, que no declaran `w:jc` y no deben
    evaluarse como prosa.
    """
    ppr = ""
    if spec.get("estilo"):
        ppr += f'<w:pStyle w:val="{spec["estilo"]}"/>'
    ppr += spec.get("ppr", "")
    ppr_xml = f"<w:pPr>{ppr}</w:pPr>" if ppr else ""
    return f"<w:p>{ppr_xml}{_run(spec['texto'], spec.get('rpr', ''))}</w:p>"


def _track_change_para(cfg: dict) -> str:
    """Párrafo del cuerpo con cambios con seguimiento pendientes (w:ins/w:del).

    Conserva el formato del cuerpo para que la ÚNICA regla que cambie de
    resultado sea `track_changes_sin_resolver`.
    """
    pPr = (
        f'<w:pPr><w:spacing w:line="{cfg["interlineado"]}" w:lineRule="auto"/>'
        f'<w:jc w:val="{cfg["jc_cuerpo"]}"/>'
        f'<w:ind w:firstLine="{cfg["sangria"]}"/></w:pPr>'
    )
    rpr = (
        f'<w:rFonts w:ascii="{cfg["fuente"]}" w:hAnsi="{cfg["fuente"]}"/>'
        f'<w:sz w:val="{cfg["sz_cuerpo"]}"/><w:szCs w:val="{cfg["sz_cuerpo"]}"/>'
    )
    ins = (
        '<w:ins w:id="1" w:author="Autor" w:date="2026-01-01T00:00:00Z">'
        f"{_run('Texto insertado con seguimiento.', rpr)}</w:ins>"
    )
    dele = (
        '<w:del w:id="2" w:author="Autor" w:date="2026-01-01T00:00:00Z">'
        f"<w:r><w:rPr>{rpr}</w:rPr>"
        '<w:delText xml:space="preserve">Texto eliminado con seguimiento.</w:delText>'
        "</w:r></w:del>"
    )
    return f"<w:p>{pPr}{ins}{dele}</w:p>"


def _nivel_heading(texto: str) -> int:
    if texto.startswith(("    ", "1.5 ")):
        return 3
    if texto.startswith("  "):
        return 2
    return 1


def _heading(texto: str) -> str:
    nivel = _nivel_heading(texto)
    return f'<w:p><w:pPr><w:pStyle w:val="Ttulo{nivel}"/></w:pPr>{_run(texto)}</w:p>'


def _run_tabs(texto: str, rpr_inner: str = "") -> str:
    """Run que traduce `\\t` a `<w:tab/>`, como el índice real de Word.

    `text_of()` solo concatena `w:t`, así que el tabulador entre título y
    página desaparece al extraer. Este helper permite construir fixtures con
    la estructura real y comprobar que `_entradas_indice` lo preserva
    (AUD-01/AUD-20).
    """
    if "\\t" not in texto:
        return _run(texto, rpr_inner)
    rpr = f"<w:rPr>{rpr_inner}</w:rPr>" if rpr_inner else ""
    piezas: list[str] = []
    for i, parte in enumerate(texto.split("\\t")):
        if i:
            piezas.append("<w:tab/>")
        if parte:
            piezas.append(f'<w:t xml:space="preserve">{parte}</w:t>')
    return f"<w:r>{rpr}{''.join(piezas)}</w:r>"


def _tdc_para(entrada: tuple) -> str:
    """Párrafo del índice de contenidos (estilo TDC{nivel}, no es heading)."""
    nivel, texto = entrada
    return f'<w:p><w:pPr><w:pStyle w:val="TDC{nivel}"/></w:pPr>{_run_tabs(texto)}</w:p>'


def _logo(ancho_cm: float = 6.73, alto_cm: float = 4.84) -> str:
    """Logotipo con extensión real (`wp:extent`), en EMU (360000 por cm).

    M7/VA-15 mide la imagen; el PNG de 1×1 es solo un marcador.
    """
    cx = round(ancho_cm * 360000)
    cy = round(alto_cm * 360000)
    return (
        "<w:r><w:drawing><wp:inline>"
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        "<a:graphic><a:graphicData "
        'uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic><pic:blipFill><a:blip r:embed="rIdImg"/></pic:blipFill>'
        "<pic:spPr/></pic:pic></a:graphicData></a:graphic></wp:inline>"
        "</w:drawing></w:r>"
    )


def _footer_xml(jc: str) -> str:
    if jc == "right":
        instr = (
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            '<w:r><w:instrText xml:space="preserve"> PAGE \\* MERGEFORMAT </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
        )
        texto = instr
    else:
        texto = "<w:r><w:t>UNIVERSIDAD</w:t></w:r>"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:ftr xmlns:w="{WNS}">'
        f'<w:p><w:pPr><w:jc w:val="{jc}"/></w:pPr>{texto}'
        "</w:p></w:ftr>"
    )


def _header_xml(cfg: dict) -> str:
    """Encabezado con membrete: logo UNT (imagen) + nombre, en Times New Roman."""
    logo = _logo() if cfg.get("header_logo", True) else ""
    rpr = (
        '<w:rPr><w:rFonts w:ascii="'
        f'{cfg.get("header_fuente", "Times New Roman")}" w:hAnsi="'
        f'{cfg.get("header_fuente", "Times New Roman")}"/></w:rPr>'
    )
    texto = f"<w:r>{rpr}<w:t>UNIVERSIDAD NACIONAL DE TRUJILLO</w:t></w:r>"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:hdr xmlns:w="{WNS}" xmlns:r="{RNS}" xmlns:a="{ANS}" '
        f'xmlns:pic="{PNS}" xmlns:wp="{WPN}">'
        f'<w:p><w:pPr><w:jc w:val="center"/></w:pPr>{logo}{texto}'
        "</w:p></w:hdr>"
    )


# ---------------------------------------------------------------------------
# Configuración base del documento "bueno".
# ---------------------------------------------------------------------------


def configuracion_base() -> dict:
    """Devuelve la configuración del DOCX que pasa 45/47 reglas."""
    portada = {
        "univ": {"texto": "UNIVERSIDAD NACIONAL DE TRUJILLO", "negrita": True, "sz": 36},
        "logo": {"logo": True, "ancho_cm": 6.73, "alto_cm": 4.84},
        "facultad": {
            "texto": "FACULTAD DE EDUCACIÓN Y CIENCIAS DE LA COMUNICACIÓN",
            "negrita": True,
            "sz": 26,
        },
        "escuela": {"texto": "ESCUELA PROFESIONAL DE EDUCACIÓN INICIAL", "negrita": True, "sz": 26},
        "titulo": {
            "texto": "Título del trabajo de investigación: Estrategias lúdicas "
            "para el desarrollo de la motricidad fina.",
            "negrita": True,
            "sz": 28,
        },
        "optar": {
            "texto": "Para optar el Grado de Bachiller en Educación Inicial",
            "negrita": True,
            "sz": 26,
        },
        "autores_label": {"texto": "Autores: ", "negrita": False, "sz": 24},
        "autores_nombre": {"texto": "Ana María Pérez García", "negrita": False, "sz": 24},
        "orcid_autor": {
            "orcid": True,
            "rid": "rIdOrc",
            "texto": "https://orcid.org/0000-0002-1825-0097",
            "destino": "https://orcid.org/0000-0002-1825-0097",
            "jc": "center",
            "sz": 24,
        },
        "asesor": {
            "texto": "Asesor(a): Mag. Carlos Alberto RODRÍGUEZ MIRANDA",
            "negrita": True,
            "sz": 24,
        },
        "orcid_asesor": {
            "orcid": True,
            "rid": "rIdOrc2",
            "texto": "https://orcid.org/0000-0002-1694-233X",
            "destino": "https://orcid.org/0000-0002-1694-233X",
            "jc": "center",
            "sz": 24,
        },
        "linea_label": {"texto": "Línea de investigación: ", "negrita": False, "sz": 24},
        "linea": {
            "texto": "Educación y Ciencias de la Comunicación y Desarrollo Sostenible",
            "negrita": False,
            "sz": 24,
        },
        "ciudad": {"texto": "Trujillo - Perú, 2026", "negrita": True, "sz": 24},
        "proyecto": {"texto": "PROYECTO DE INVESTIGACIÓN", "negrita": False, "sz": 26},
    }
    return {
        "portada": portada,
        "headings": list(_HEADINGS_CUANT),
        "fuente": "Times New Roman",
        "sz_cuerpo": 24,
        "interlineado": 360,
        "jc_cuerpo": "both",
        "sangria": 720,
        "margenes": {"top": 1418, "right": 1418, "bottom": 1418, "left": 1701},
        "pg": {"w": 11906, "h": 16838},
        "prel_numfmt": "lowerRoman",
        "final_numtype": None,
        "titlepg": True,
        "footer_jc": "right",
        "resumen_palabras": 175,
        "palabras_clave_n": 3,
        "abstract_palabras": 175,
        "palabras_clave_abstract_n": 3,
        "referencias_n": 30,
        "referencias_informe_n": 20,
        "referencias_sesion_n": 10,
        "anexos_items": list(ANEXOS_BASE),
        "anexos_como_titulos": False,
        "indices_paginas_separadas": True,
        "header_logo": True,
        "header_fuente": "Times New Roman",
        "notas_pie_ids": [],
        "tdc_entradas": list(TDC_ENTRADAS_BASE),
    }


def configuracion_anexos_titulos() -> dict:
    """Fixture AUD-02/AUD-20: anexos con la estructura real de la plantilla.

    En los DOCX reales cada "Anexo N. <ítem>" es un Título1, no un párrafo
    del cuerpo. Antes de AUD-02 el analizador de lista obligatoria solo leía
    párrafos, así que no encontraba ninguno de estos anexos.
    """
    cfg = configuracion_base()
    cfg["anexos_como_titulos"] = True
    return cfg


def configuracion_titulo_romano() -> dict:
    """Fixture AUD-01/AUD-20: título que acaba en letra romana.

    "GENERAL" termina en "L" (letra romana). Con el heurístico antiguo, el
    título del cuerpo perdía esa letra ("GENERA") mientras la entrada del
    índice se normalizaba a "GENERAL": el match fallaba y
    `indice_apunta_secciones` daba un falso positivo.
    """
    cfg = configuracion_base()
    idx = cfg["headings"].index("OBJETIVOS")
    cfg["headings"].insert(idx + 1, "GENERAL")
    for i, (_nivel, texto) in enumerate(cfg["tdc_entradas"]):
        if texto == "1.4. OBJETIVOS 16":
            cfg["tdc_entradas"].insert(i + 1, (2, "1.4.1. GENERAL 16"))
            break
    return cfg


def configuracion_indice_tabs() -> dict:
    """Fixture AUD-01/AUD-20: índice con la estructura real de Word.

    Cada entrada separa título y página con un `w:tab` (no con espacios), y
    algunas páginas van pegadas a palabras de una sola letra
    (`RESUMEN<tab>x`). `text_of()` ignora el tabulador, así que sin el
    arreglo la entrada se extraía como `1.2.1.GENERAL9` y no encontraba su
    sección. Con `_entradas_indice` preservando el tabulador como espacio,
    el recorte de página vuelve a funcionar.
    """
    cfg = configuracion_titulo_romano()
    reemplazos = {
        "1.4.1. GENERAL 16": "1.4.1.\\tGENERAL\\t16",
        "PRESENTACIÓN iii": "PRESENTACIÓN\\tiii",
        "RESUMEN v": "RESUMEN\\tx",
        "ABSTRACT vii": "ABSTRACT\\txi",
        "I. INTRODUCCIÓN 8": "I.\\tINTRODUCCIÓN\\t8",
        "1.1. SITUACIÓN PROBLEMÁTICA 9": "1.1.\\tSITUACIÓN PROBLEMÁTICA\\t9",
    }
    cfg["tdc_entradas"] = [
        (nivel, reemplazos.get(texto, texto)) for nivel, texto in cfg["tdc_entradas"]
    ]
    return cfg


# ---------------------------------------------------------------------------
# Compilación del DOCX a partir de la configuración.
# ---------------------------------------------------------------------------


def _headings_insertadas(base: list, anadidas: list) -> list:
    """Inserta cabeceras nuevas después de un ancla, sin duplicar."""
    resultado = []
    for h in base:
        resultado.append(h)
        for ancla, nueva in anadidas:
            if h == ancla:
                resultado.append(nueva)
    return resultado


def _page_break_para() -> str:
    """Párrafo con salto de página real (w:lastRenderedPageBreak) para
    simular paginación física en el DOCX sintético."""
    return (
        "<w:p><w:pPr><w:rPr>"
        "<w:rFonts w:ascii='Times New Roman' w:hAnsi='Times New Roman'/>"
        "</w:rPr></w:pPr>"
        "<w:r><w:lastRenderedPageBreak/></w:r>"
        "</w:p>"
    )


def _document_xml(cfg: dict) -> str:
    paras = []

    # Portada
    for spec in cfg["portada"].values():
        paras.append(_cover_para(spec))
    if cfg.get("caratula_con_sect"):
        # Carátula delimitada por su propio salto de sección. Sin este
        # marcador `is_caratula` cubre todo el documento y un ORCID del
        # cuerpo satisface la regla (revisión de #115).
        paras.append(_sect_marker(cfg))

    # Preliminares (resumen con su contenido, luego referencias y anexos)
    indices_separados = cfg.get("indices_paginas_separadas", False)
    titulo_indice_interno = cfg.get("tdc_titulo_interno") if cfg.get("tdc_campo_word") else None
    for h in cfg["headings"]:
        if indices_separados and h in (
            "INDICE DE CONTENIDOS",
            "INDICE DE TABLAS",
            "INDICE DE FIGURAS",
        ):
            paras.append(_page_break_para())
        if not titulo_indice_interno or h not in ("ÍNDICE", "INDICE DE CONTENIDOS"):
            paras.append(_heading(h))
        if h == "INTRODUCCIÓN":
            # Párrafos de prosa del cuerpo: viven entre Introducción y
            # Referencias (el extractor define el cuerpo por ese rango
            # semántico, no por la última sección del documento).
            # `cuerpo_prosa_base=False` permite construir un documento cuyo
            # cuerpo solo tenga listas, títulos y leyendas, como las
            # plantillas oficiales (revisión PR #100).
            if cfg.get("cuerpo_prosa_base", True):
                paras.append(
                    _cuerpo_para(
                        "La motricidad fina se desarrolla a través de estrategias lúdicas.", cfg
                    )
                )
                paras.append(
                    _cuerpo_para("Se aplicó un estudio cuantitativo con diseño experimental.", cfg)
                )
                paras.append(_cuerpo_para("Los resultados muestran una mejora significativa.", cfg))
            paras.extend(
                _cuerpo_parrafo_extra(spec) for spec in cfg.get("cuerpo_parrafos_extra", [])
            )
            if cfg.get("cambios_seguimiento"):
                paras.append(_track_change_para(cfg))
        if h == "INDICE DE CONTENIDOS":
            entradas = [_tdc_para(e) for e in cfg.get("tdc_entradas", [])]
            if cfg.get("tdc_campo_word"):
                paras.append(
                    "<w:sdt><w:sdtPr><w:docPartObj>"
                    '<w:docPartGallery w:val="Table of Contents"/>'
                    "</w:docPartObj></w:sdtPr><w:sdtContent>"
                    '<w:p><w:pPr><w:pStyle w:val="TtuloTDC"/></w:pPr>'
                    f"<w:r><w:t>{titulo_indice_interno or 'Tabla de contenido'}</w:t></w:r></w:p>"
                    f"{''.join(entradas)}</w:sdtContent></w:sdt>"
                )
            else:
                paras.extend(entradas)
        if h == "RESUMEN":
            paras.append(
                _body_para(" ".join(f"resumen{i}" for i in range(cfg["resumen_palabras"])))
            )
            claves = ", ".join(f"clave{i}" for i in range(cfg["palabras_clave_n"]))
            # Doble espacio tras los dos puntos: es lo que traen los DOCX
            # reales («Palabras clave:  Educación, …»).
            espacio = "  " if cfg.get("palabras_clave_doble_espacio") else " "
            paras.append(_body_para(f"Palabras clave:{espacio}{claves}"))
            # Párrafos extra dentro de la sección Resumen (por ejemplo, una
            # línea «Keywords:» repetida por el estudiante).
            for texto in cfg.get("resumen_parrafos_extra", []):
                paras.append(_body_para(texto))
        if h == "ABSTRACT":
            paras.append(
                _body_para(" ".join(f"abstract{i}" for i in range(cfg["abstract_palabras"])))
            )
            claves = ", ".join(f"keyword{i}" for i in range(cfg["palabras_clave_abstract_n"]))
            paras.append(_body_para(f"Keywords: {claves}"))
        if h == "REFERENCIAS":
            paras.extend(
                _body_para(f"Autor, A. ({1990 + i}). Fuente bibliográfica {i}.")
                for i in range(cfg["referencias_n"])
            )
        if h == "REFERENCIAS DEL INFORME":
            paras.extend(
                _body_para(f"Autor, A. ({1990 + i}). Fuente del informe {i}.")
                for i in range(cfg.get("referencias_informe_n", 20))
            )
        if h == "REFERENCIAS DE LA SESIÓN DE APRENDIZAJE":
            paras.extend(
                _body_para(f"Autor, A. ({2010 + i}). Fuente de la sesión {i}.")
                for i in range(cfg.get("referencias_sesion_n", 10))
            )
        if h == "ANEXOS":
            if cfg.get("anexos_como_titulos"):
                # Estructura real de las plantillas: cada "Anexo N." es un
                # Título1, no un párrafo del cuerpo (AUD-02/AUD-20).
                paras.extend(
                    _heading(f"Anexo {i + 1}. {item}") for i, item in enumerate(cfg["anexos_items"])
                )
            else:
                paras.extend(
                    _body_para(f"Anexo {i + 1}. {item}")
                    for i, item in enumerate(cfg["anexos_items"])
                )

    # Marcador de sección (fin de preliminares); la prosa del cuerpo ya se
    # insertó tras el heading "INTRODUCCIÓN". Los párrafos que siguen al
    # marcador no son cuerpo (anexos finales y notas), solo cierran el doc.
    paras.append(_sect_marker(cfg))
    # Caché de render al final: la usan las mutaciones que necesitan que el
    # documento se comporte como uno ya guardado por Word (M3/VA-04). Sin
    # este marcador, la ausencia de saltos deja las páginas como
    # desconocidas y la regla de paginación pasa como n/a.
    if cfg.get("marcador_render_final"):
        paras.append(_page_break_para())
    nota_pie = _notas_pie_para(cfg)
    if nota_pie:
        paras.append(nota_pie)
    paras.append(_sect_final(cfg))

    body = "".join(paras)
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{WNS}" xmlns:r="{RNS}" xmlns:a="{ANS}" '
        f'xmlns:pic="{PNS}" xmlns:wp="{WPN}">'
        f"<w:body>{body}</w:body></w:document>"
    )


def _sect_marker(cfg: dict) -> str:
    m = cfg["margenes"]
    titlepg = "<w:titlePg/>" if cfg["titlepg"] else ""
    return (
        "<w:p><w:pPr><w:sectPr>"
        f'<w:pgSz w:w="{cfg["pg"]["w"]}" w:h="{cfg["pg"]["h"]}"/>'
        f'<w:pgMar w:top="{m["top"]}" w:right="{m["right"]}" '
        f'w:bottom="{m["bottom"]}" w:left="{m["left"]}"/>'
        f"{titlepg}{_header_ref()}{_footer_ref()}"
        f'<w:pgNumType w:fmt="{cfg["prel_numfmt"]}"/>'
        '</w:sectPr></w:pPr><w:r><w:t xml:space="preserve"> </w:t></w:r></w:p>'
    )


def _header_ref() -> str:
    return '<w:headerReference w:type="default" r:id="rIdHeader"/>'


def _footer_ref() -> str:
    return '<w:footerReference w:type="default" r:id="rIdFooter"/>'


def _notas_pie_para(cfg: dict) -> str:
    """Párrafo con referencias a notas al pie (w:footnoteReference) si hay."""
    notas = cfg.get("notas_pie_ids", [])
    if not notas:
        return ""
    refs = "".join(f'<w:r><w:footnoteReference w:id="{i}"/></w:r>' for i in notas)
    return f"<w:p>{refs}</w:p>"


def _footnotes_xml(ids: list) -> str:
    """Parte `word/footnotes.xml` con los separadores y las notas indicadas."""
    separadores = '<w:footnote w:id="-1"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr></w:p></w:footnote><w:footnote w:id="0"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr></w:p></w:footnote>'
    notas = "".join(
        f'<w:footnote w:id="{i}"><w:p><w:r><w:t>{i}</w:t></w:r></w:p></w:footnote>' for i in ids
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:footnotes xmlns:w="{WNS}">{separadores}{notas}</w:footnotes>'
    )


def _sect_final(cfg: dict) -> str:
    m = cfg["margenes"]
    pgtype = f'<w:pgNumType w:fmt="{cfg["final_numtype"]}"/>' if cfg["final_numtype"] else ""
    return (
        "<w:sectPr>"
        f'<w:pgSz w:w="{cfg["pg"]["w"]}" w:h="{cfg["pg"]["h"]}"/>'
        f'<w:pgMar w:top="{m["top"]}" w:right="{m["right"]}" '
        f'w:bottom="{m["bottom"]}" w:left="{m["left"]}"/>'
        f"{_header_ref()}{_footer_ref()}{pgtype}"
        "</w:sectPr>"
    )


def _orcid_rels(cfg: dict) -> str:
    """Relaciones de los hipervínculos ORCID de la portada (M8/VA-16).

    Cada persona con `orcid` en su spec aporta una relación con su `rid` y
    su `destino` (o el texto visible si no se declara). Así se puede probar
    un texto correcto que apunta a otro perfil.
    """
    rels = []
    vistos = set()
    for spec in cfg["portada"].values():
        if not spec.get("orcid"):
            continue
        rid = spec.get("rid", "rIdOrc")
        if rid in vistos:
            continue
        vistos.add(rid)
        destino = spec.get("destino") or spec.get("texto", "https://orcid.org/0000-0002-1825-0097")
        rels.append(HYPERLINK_REL.format(rid=rid, target=destino))
    # El hipervínculo del cuerpo (M1) usa `rIdOrc`; si la portada no declara
    # ese id, se agrega una relación por defecto para no dejar el `r:id`
    # colgando en las pruebas que quitan el ORCID de la carátula.
    if cfg.get("cuerpo_hipervinculo") and "rIdOrc" not in vistos:
        rels.append(
            HYPERLINK_REL.format(rid="rIdOrc", target="https://orcid.org/0000-0002-1825-0097")
        )
    return "".join(rels)


def _document_rels(con_notas: bool, cfg: dict) -> str:
    """Relaciones de `word/document.xml`, con ORCID y notas al pie si existen."""
    extra = _orcid_rels(cfg)
    if con_notas:
        extra += FOOTNOTES_REL
    return DOCUMENT_RELS.replace("</Relationships>", f"{extra}</Relationships>")


def _content_types(con_notas: bool, con_estilos: bool) -> str:
    """`[Content_Types].xml` con un `Override` solo por cada parte existente.

    Los `Override` de notas al pie y de estilos se agregan únicamente cuando
    la parte se escribe: el OPC no admite un tipo de contenido que apunte a
    una parte ausente (mismo criterio que el arreglo de M11 para las notas).
    """
    extra = ""
    if con_notas:
        extra += FOOTNOTES_CONTENT_TYPE
    if con_estilos:
        extra += STYLES_CONTENT_TYPE
    if not extra:
        return CONTENT_TYPES
    return CONTENT_TYPES.replace("</Types>", f"{extra}</Types>")


def _styles_xml(cfg: dict) -> str | None:
    """Parte `word/styles.xml` a partir de `cfg["styles"]` (M1).

    `styles` es un mapa con:

    - `doc_defaults`: `{"rpr": <xml interior>, "ppr": <xml interior>}`.
    - `estilos`: mapa `styleId -> {"type", "basedOn", "default", "rpr", "ppr"}`.

    Si `styles` no está en la config, el paquete no lleva `styles.xml` (el
    documento base conserva el formato directo). `styles_xml_malo` escribe
    una parte truncada para probar que el extractor la trata como ausente.
    """
    if cfg.get("styles_xml_malo"):
        return '<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="' + WNS + '"><w:style'
    styles = cfg.get("styles")
    if styles is None:
        return None
    partes = []
    defaults = styles.get("doc_defaults")
    if defaults:
        rpr = defaults.get("rpr")
        ppr = defaults.get("ppr")
        inner = ""
        if rpr is not None:
            inner += f"<w:rPr>{rpr}</w:rPr>"
        if ppr is not None:
            inner += f"<w:pPr>{ppr}</w:pPr>"
        partes.append(f"<w:docDefaults>{inner}</w:docDefaults>")
    for sid, spec in styles.get("estilos", {}).items():
        tipo = spec.get("type", "paragraph")
        attrs = f'w:styleId="{sid}" w:type="{tipo}"'
        if spec.get("default"):
            attrs += ' w:default="1"'
        inner = ""
        if spec.get("name"):
            inner += f'<w:name w:val="{spec["name"]}"/>'
        if spec.get("basedOn"):
            inner += f'<w:basedOn w:val="{spec["basedOn"]}"/>'
        if spec.get("rpr") is not None:
            inner += f"<w:rPr>{spec['rpr']}</w:rPr>"
        if spec.get("ppr") is not None:
            inner += f"<w:pPr>{spec['ppr']}</w:pPr>"
        partes.append(f"<w:style {attrs}>{inner}</w:style>")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{WNS}">{"".join(partes)}</w:styles>'
    )


def compilar_docx(cfg: dict) -> str:
    """Compila la configuración a un DOCX temporal y devuelve la ruta."""
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as f:
        path = f.name
    notas = cfg.get("notas_pie_ids", [])
    estilos = _styles_xml(cfg)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _content_types(bool(notas), estilos is not None))
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", _document_xml(cfg))
        z.writestr("word/_rels/document.xml.rels", _document_rels(bool(notas), cfg))
        z.writestr("word/header1.xml", _header_xml(cfg))
        z.writestr("word/_rels/header1.xml.rels", HEADER_RELS)
        z.writestr("word/footer1.xml", _footer_xml(cfg["footer_jc"]))
        z.writestr("word/media/logo.png", PNG_LOGO)
        if estilos is not None:
            z.writestr("word/styles.xml", estilos)
        if notas:
            z.writestr("word/footnotes.xml", _footnotes_xml(notas))
    return path
