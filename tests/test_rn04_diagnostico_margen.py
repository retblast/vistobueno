"""RN-04: los márgenes aceptan la cuantización de representación en twips.

2.5 cm son 1417.32 twips y 3.0 cm son 1700.79. Word guarda el entero más
próximo (1418 y 1701) o el truncado (1417 y 1700). La regla compara contra
el valor exacto con `tolerancia: 1`: acepta esos enteros y rechaza un twip
más allá. El detalle muestra la tolerancia en twips porque en centímetros
redondearía a «0.00 cm».
"""

from __future__ import annotations

from pathlib import Path

import pytest
from docx_factory import compilar_docx, configuracion_base

from validator.engine import load_rules, validate_docx

RAIZ = Path(__file__).resolve().parent.parent
REGLAS = load_rules(str(RAIZ / "reglas_unt.yaml"))
REGLA = {"top": "margen_superior", "left": "margen_izquierdo"}


def _resultado(atributo: str, valor: int):
    cfg = configuracion_base()
    cfg["margenes"][atributo] = valor
    ruta = Path(compilar_docx(cfg))
    try:
        return next(
            r for r in validate_docx(str(ruta), REGLAS) if r.rule_id == REGLA[atributo]
        )
    finally:
        ruta.unlink(missing_ok=True)


@pytest.mark.parametrize(
    ("atributo", "valor"),
    [
        ("top", 1418),
        ("top", 1417),
        ("left", 1701),
        ("left", 1700),
    ],
)
def test_acepta_la_cuantizacion_del_valor_en_twips(atributo, valor):
    resultado = _resultado(atributo, valor)
    assert resultado.passed, resultado.found


@pytest.mark.parametrize(
    ("atributo", "valor", "esperado"),
    [
        ("top", 1416, "1417.32"),
        ("top", 1419, "1417.32"),
        ("left", 1699, "1700.79"),
        ("left", 1702, "1700.79"),
    ],
)
def test_rechaza_un_twip_fuera_de_la_tolerancia(atributo, valor, esperado):
    resultado = _resultado(atributo, valor)
    assert not resultado.passed, resultado.found
    assert f"{valor} twips (" in resultado.found, resultado.found
    assert f"esperado={esperado} twips (" in resultado.found, resultado.found
    assert "tolerancia ±1 twip" in resultado.found, resultado.found


def test_el_detalle_conserva_los_twips_crudos_para_un_desvio_visible():
    """1420 y 1417.32 redondean ambos a 2.50 cm: el crudo evita la contradicción."""
    resultado = _resultado("top", 1420)
    assert not resultado.passed, resultado.found
    assert "1420 twips (2.50 cm)" in resultado.found, resultado.found
    assert "esperado=1417.32 twips (2.50 cm)" in resultado.found, resultado.found


def test_567_twips_falla_como_desvio_real_sin_el_sufijo_crudo():
    """1.00 cm frente a 2.50 cm no necesita el sufijo de twips crudos."""
    resultado = _resultado("top", 567)
    assert not resultado.passed, resultado.found
    assert "1.00 cm" in resultado.found, resultado.found
    assert "esperado=2.50 cm" in resultado.found, resultado.found
    assert "twips (" not in resultado.found, resultado.found
