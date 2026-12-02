"""Regresiones de RN-08: secuencia de números de página del índice.

La regla `numeracion_secuencia_paginas` (severidad warning) valida que los
números de página del índice de contenidos formen una secuencia válida:

1. Cada página parsea como número romano o arábigo.
2. La secuencia es no-decreciente con transición romano→arábigo.
3. El primer arábigo = último romano + 1.
4. n/a cuando no hay números de página (documento sin índice o sin páginas).

Uso:
    pytest tests/test_rn08_numeracion_paginas.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest
from docx_factory import compilar_docx, configuracion_base

from validator.engine import build_report, load_rules, validate_docx

RAIZ = Path(__file__).resolve().parent.parent
RULES = load_rules(str(RAIZ / "reglas_unt.yaml"))


@pytest.fixture(scope="module")
def docx_base() -> str:
    path = compilar_docx(configuracion_base())
    yield path
    Path(path).unlink(missing_ok=True)


def _resultado(path: str, rule_id: str) -> dict | None:
    """Devuelve el resultado de una regla, o None si no aplica."""
    reporte = build_report(validate_docx(path, RULES))
    for r in reporte["resultados"]:
        if r["rule_id"] == rule_id:
            return r
    return None


def _build_tdc_docx(tdc_entradas: list[tuple[int, str]], tmp_path: Path) -> str:
    """Construye un DOCX con las entradas de índice dadas."""
    cfg = configuracion_base()
    cfg["tdc_entradas"] = tdc_entradas
    return compilar_docx(cfg)


def test_secuencia_valida_pasa(docx_base):
    """El documento base tiene romanos iii, v, vii y arábigos 8 a 42."""
    res = _resultado(docx_base, "numeracion_secuencia_paginas")
    assert res is not None
    assert res["passed"] is True
    assert res["severity"] == "warning"


@pytest.mark.parametrize(("pagina", "cumple"), [("8", True), ("0", False)])
@pytest.mark.parametrize("titulo_interno", [None, "Índice de contenidos"])
def test_indice_automatico_de_word(pagina, cumple, titulo_interno):
    cfg = configuracion_base()
    cfg["tdc_campo_word"] = True
    cfg["tdc_titulo_interno"] = titulo_interno
    cfg["tdc_entradas"] = [
        (1, "ABSTRACT\tvii"),
        (1, f"I. INTRODUCCIÓN\t{pagina}"),
    ]
    path = Path(compilar_docx(cfg))
    try:
        res = _resultado(str(path), "numeracion_secuencia_paginas")
        if titulo_interno:
            subdivisiones = _resultado(str(path), "indice_subdivisiones")
            assert subdivisiones is not None and subdivisiones["passed"]
    finally:
        path.unlink()
    assert res is not None and res["passed"] is cumple
    if not cumple:
        assert "paginas_invalidas" in res["found"]


@pytest.mark.parametrize("pagina", ["0", "-1", "IIII", "iiii", "IV", "iiv"])
def test_folio_invalido_no_cuenta_como_pagina(pagina):
    cfg = configuracion_base()
    cfg["tdc_entradas"] = [(1, f"PRESENTACIÓN\t{pagina}")]
    path = Path(compilar_docx(cfg))
    try:
        res = _resultado(str(path), "numeracion_secuencia_paginas")
    finally:
        path.unlink()
    assert res is not None and not res["passed"]
    assert "paginas_invalidas" in res["found"]


def test_pagina_no_parseable_falla(tmp_path):
    """Una página que no es romano ni arábigo falla (invariante 1)."""
    entradas = [
        (1, "PRESENTACIÓN iii"),
        (1, "RESUMEN v"),
        (1, "ABSTRACT 12a"),  # parece página pero no se puede leer
        (1, "I. INTRODUCCIÓN 1"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is False
        assert "paginas_invalidas" in res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_orden_decreciente_falla(tmp_path):
    """Una página arábiga que disminuye falla (invariante 2)."""
    entradas = [
        (1, "PRESENTACIÓN iii"),
        (1, "RESUMEN v"),
        (1, "I. INTRODUCCIÓN 5"),
        (1, "II. MARCO TEÓRICO 3"),  # 3 < 5, decreciente
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is False
        assert "orden_invalido" in res["found"] or "arabigo_decreciente" in res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_roman_despues_arabigo_falla(tmp_path):
    """Un romano después de un arábigo falla (invariante 2)."""
    entradas = [
        (1, "I. INTRODUCCIÓN 1"),
        (1, "II. MARCO TEÓRICO ii"),  # romano después de arábigo
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is False
        assert "orden_invalido" in res["found"] or "roman_despues_arabigo" in res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_transicion_invalida_falla(tmp_path):
    """Primer arábigo ≠ último romano + 1 falla (invariante 3)."""
    entradas = [
        (1, "PRESENTACIÓN iii"),  # último romano = 3
        (1, "I. INTRODUCCIÓN 10"),  # primer arábigo = 10, no 3+1=4
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is False
        assert "transicion_invalida" in res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_sin_indice_es_n_a(tmp_path):
    """Un documento sin índice es n/a."""
    cfg = configuracion_base()
    cfg["tdc_entradas"] = []
    path = compilar_docx(cfg)
    try:
        reporte = build_report(validate_docx(path, RULES))
        ids = {r["rule_id"] for r in reporte["resultados"]}
        assert "numeracion_secuencia_paginas" not in ids
        assert reporte["resumen"]["reglas_no_aplicables"] > 0
    finally:
        Path(path).unlink(missing_ok=True)


def test_solo_arabigos_pasa(tmp_path):
    """Solo arábigos (sin romanos) es válida: primer arábigo no tiene romano previo."""
    entradas = [
        (1, "I. INTRODUCCIÓN 1"),
        (1, "II. MARCO TEÓRICO 5"),
        (1, "III. METODOLOGÍA 10"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is True
    finally:
        Path(path).unlink(missing_ok=True)


def test_solo_romanos_pasa(tmp_path):
    """Solo romanos (sin arábigos) es válida: no hay transición que verificar."""
    entradas = [
        (1, "PRESENTACIÓN ii"),
        (1, "RESUMEN iii"),
        (1, "ABSTRACT iv"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is True
    finally:
        Path(path).unlink(missing_ok=True)


def test_pagina_pegada_al_titulo_pasa(tmp_path):
    """La página pegada al título se reconoce (formato real de las plantillas)."""
    entradas = [
        (1, "Dedicatoriaii"),
        (1, "Jurado Evaluadoriii"),
        (1, "Agradecimientoiv"),
        (1, "Índicev"),
        (1, "Presentaciónvii"),
        (1, "Resumenviii"),
        (1, "Abstractix"),
        (1, "I.Introducción10"),
        (1, "1.1. El Problema10"),
        (1, "II.Marco teórico12"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is True, res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_titulo_terminado_en_l_no_se_toma_como_pagina(tmp_path):
    """«General» no se lee como página romana «l» suelta."""
    entradas = [
        (1, "I. INTRODUCCIÓN 1"),
        (1, "1.1. El Problema 1"),
        (1, "1.2. Objetivos General"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        # La última entrada no imprime página: el índice está a medio numerar.
        assert res["passed"] is False
        assert "entradas_sin_pagina" in res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_indice_a_medio_numerar_falla(tmp_path):
    """Si solo algunas entradas imprimen página, la regla falla."""
    entradas = [
        (1, "PRESENTACIÓN iii"),
        (1, "RESUMEN"),
        (1, "I. INTRODUCCIÓN 1"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        res = _resultado(path, "numeracion_secuencia_paginas")
        assert res is not None
        assert res["passed"] is False
        assert "entradas_sin_pagina" in res["found"]
    finally:
        Path(path).unlink(missing_ok=True)


def test_ninguna_pagina_es_n_a(tmp_path):
    """Si ninguna entrada imprime página, la regla no aplica."""
    entradas = [
        (1, "PRESENTACIÓN"),
        (1, "RESUMEN"),
        (1, "ABSTRACT"),
    ]
    path = _build_tdc_docx(entradas, tmp_path)
    try:
        reporte = build_report(validate_docx(path, RULES))
        ids = {r["rule_id"] for r in reporte["resultados"]}
        assert "numeracion_secuencia_paginas" not in ids
    finally:
        Path(path).unlink(missing_ok=True)
