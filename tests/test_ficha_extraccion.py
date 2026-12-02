"""Tests de la captura de la ficha de depósito (diseño 17).

Verifican que el motor expone, con página, el texto completo de los 11 campos
que publica `reporte["ficha"]` (el ORCID del asesor se detecta desde la
carátula desde 2026-11-23; `renati.juror` sigue sin capturarse: diseño 17 §6),
y que la captura es de SOLO LECTURA: no cambia el semáforo ni agrega reglas de
validación.

Contrato: `docs/HANDOVER_MOTOR_FICHA_DEPOSITO.md` §4 y `docs/PLAN_FICHA_DEPOSITO.md` §4.2.
"""

from docx_factory import compilar_docx, configuracion_base

from validator.engine import (
    build_report,
    load_ficha_rules,
    load_rules,
    validate_docx,
)

RULES = load_rules("reglas_unt.yaml")
FICHA = load_ficha_rules()


def _ficha(path: str) -> dict:
    resultados = validate_docx(path, RULES, FICHA)
    return build_report(resultados)["ficha"]


def test_ficha_captura_las_once_claves_del_doc_bueno():
    path = compilar_docx(configuracion_base())
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    # Las 11 claves que publica el motor (renati.juror sigue sin capturarse).
    assert set(ficha) == {
        "dc.title",
        "dc.contributor.author",
        "dc.contributor.advisor",
        "renati.advisor.orcid",
        "dc.description.abstract",
        "dc.description.abstract.en",
        "dc.subject",
        "dc.subject.en",
        "dc.date.issued",
        "escuela",
        "dc.description.tableofcontents",
    }
    assert all(dato["detectado"] for dato in ficha.values())


def test_ficha_captura_el_indice_y_el_resumen_en_ingles():
    """El índice, el abstract y las keywords en inglés también se capturan."""
    path = compilar_docx(configuracion_base())
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    # Índice de contenidos: una línea por entrada.
    indice = ficha["dc.description.tableofcontents"]["valor"]
    lineas = indice.split("\n")
    assert len(lineas) > 5
    assert lineas[0].startswith("PRESENTACIÓN")
    assert all(linea.strip() for linea in lineas)

    # Resumen en inglés: texto del abstract, sin la línea de keywords.
    resumen_en = ficha["dc.description.abstract.en"]["valor"]
    assert resumen_en.startswith("abstract0")
    assert "Keywords" not in resumen_en

    # Palabras clave en inglés: lista de tres.
    assert ficha["dc.subject.en"]["valor"] == ["keyword0", "keyword1", "keyword2"]


def test_el_indice_no_detectado_si_el_documento_no_lo_tiene():
    """Sin «INDICE DE CONTENIDOS» el campo viaja como no detectado."""
    cfg = configuracion_base()
    cfg["headings"] = [h for h in cfg["headings"] if h != "INDICE DE CONTENIDOS"]
    path = compilar_docx(cfg)
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    assert ficha["dc.description.tableofcontents"]["detectado"] is False
    assert ficha["dc.description.tableofcontents"]["valor"] is None


def test_la_linea_de_keywords_no_se_cola_en_el_resumen_en_espanol():
    """Hay tesis que repiten el «Keywords:» dentro del Resumen.

    La línea de palabras clave no es parte del resumen: si se cuela, el
    texto que va a DSpace como `dc.description.abstract` termina con una
    etiqueta que no le corresponde.
    """
    cfg = configuracion_base()
    cfg["resumen_parrafos_extra"] = ["Keywords: keyword0, keyword1, keyword2."]
    path = compilar_docx(cfg)
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    resumen = ficha["dc.description.abstract"]["valor"]
    assert resumen.startswith("resumen0")
    assert "Keywords" not in resumen
    assert "Palabras clave" not in resumen
    # El resumen en inglés sigue intacto.
    assert ficha["dc.description.abstract.en"]["valor"].startswith("abstract0")


def test_ficha_valores_esperados_del_doc_bueno():
    path = compilar_docx(configuracion_base())
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    assert "Estrategias lúdicas" in ficha["dc.title"]["valor"]
    assert ficha["dc.contributor.author"]["valor"] == ["Ana María Pérez García"]
    assert ficha["dc.contributor.advisor"]["valor"] == "Mag. Carlos Alberto RODRÍGUEZ MIRANDA"
    assert ficha["renati.advisor.orcid"]["valor"] == "0000-0002-1694-233X"
    assert ficha["escuela"]["valor"] == "ESCUELA PROFESIONAL DE EDUCACIÓN INICIAL"
    assert ficha["dc.date.issued"]["valor"] == "2026"
    assert ficha["dc.subject"]["valor"] == ["clave0", "clave1", "clave2"]
    assert "resumen0" in ficha["dc.description.abstract"]["valor"]


def test_ficha_incluye_pagina_de_origen():
    path = compilar_docx(configuracion_base())
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    # La carátula es la página 1.
    assert ficha["dc.title"]["pagina"] == 1
    assert ficha["dc.contributor.author"]["pagina"] == 1
    assert ficha["dc.contributor.advisor"]["pagina"] == 1
    assert ficha["renati.advisor.orcid"]["pagina"] == 1
    assert ficha["escuela"]["pagina"] == 1
    assert ficha["dc.date.issued"]["pagina"] == 1
    # Resumen y palabras clave viven en una página posterior a la 1.
    assert ficha["dc.description.abstract"]["pagina"] >= 2
    assert ficha["dc.subject"]["pagina"] >= 2


def test_la_pagina_se_resuelve_aunque_el_parrafo_lleve_doble_espacio():
    """El mapa de nodos se indexa con el texto colapsado.

    En los DOCX reales la línea «Palabras clave:  Educación, …» lleva dos
    espacios tras los dos puntos. Con la búsqueda por texto crudo, esa
    captura perdía la página de origen (`pagina` null) mientras la versión
    en inglés, con un solo espacio, sí la traía.
    """
    cfg = configuracion_base()
    cfg["palabras_clave_doble_espacio"] = True
    path = compilar_docx(cfg)
    try:
        ficha = _ficha(path)
    finally:
        import os

        os.unlink(path)

    assert ficha["dc.subject"]["valor"] == ["clave0", "clave1", "clave2"]
    assert ficha["dc.subject"]["pagina"] >= 2


def test_ficha_es_solo_lectura_no_cambia_semaforo():
    """La captura no altera el veredicto: doc bueno sigue verde con/sin ficha."""
    path = compilar_docx(configuracion_base())
    try:
        sin_ficha = build_report(validate_docx(path, RULES))
        con_ficha = build_report(validate_docx(path, RULES, FICHA))
    finally:
        import os

        os.unlink(path)

    assert sin_ficha["semaforo"] == "verde"
    assert con_ficha["semaforo"] == "verde"
    assert sin_ficha["ficha"] == {}
    assert con_ficha["resumen"] == sin_ficha["resumen"]


def test_load_ficha_rules_sin_archivo_devuelve_vacio(tmp_path):
    """Un despliegue sin ficha (CLI) no falla: ruleset vacío."""
    assert load_ficha_rules(str(tmp_path / "no_existe.yaml")) == {}
