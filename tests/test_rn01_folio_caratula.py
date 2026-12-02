"""Regresiones de RN-01: folio de carátula (PAGE en el pie efectivo).

La primera sección de la tesis aprobada no declara `titlePg` y su pie
predeterminado contiene PAGE, así que la carátula se numera (aviso, no error).
El modo normal acepta esta práctica institucional y mantiene el verde.

Cubiertos:
- titlePg ausente en el primer sectPr + PAGE en el pie → aviso (folio_caratula falla)
- titlePg ausente en el primer sectPr + sin PAGE en el pie → cumple
- titlePg presente en el primer sectPr → no aplica (cubierto por caratula_no_se_enumera)

Uso:
    pytest tests/test_rn01_folio_caratula.py -v
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from docx_factory import compilar_docx, configuracion_base
from lxml import etree

from validator.engine import build_report, load_rules, validate_docx

RAIZ = Path(__file__).resolve().parent.parent
RULES = load_rules(str(RAIZ / "reglas_unt.yaml"))

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


@pytest.fixture(scope="module")
def docx_base() -> str:
    path = compilar_docx(configuracion_base())
    yield path
    Path(path).unlink(missing_ok=True)


def _mutar(base: str, destino: Path, mutadores: dict) -> None:
    with zipfile.ZipFile(base) as zin, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            mutador = mutadores.get(item.filename)
            if mutador is not None:
                root = etree.fromstring(
                    data,
                    etree.XMLParser(resolve_entities=False, no_network=True),
                )
                mutador(root)
                data = etree.tostring(
                    root,
                    xml_declaration=True,
                    encoding="UTF-8",
                    standalone=True,
                )
            zout.writestr(item, data)


def _resultado(path: str, rule_id: str) -> dict | None:
    """Devuelve el resultado de una regla, o None si no aplica (no está en resultados)."""
    reporte = build_report(validate_docx(path, RULES))
    for r in reporte["resultados"]:
        if r["rule_id"] == rule_id:
            return r
    return None


def _sectprs(doc) -> list:
    return doc.xpath("//w:sectPr", namespaces=NS)


def _titlepg_ausente_primera(doc) -> None:
    """Elimina titlePg del primer sectPr (estructura de la tesis aprobada)."""
    sect = _sectprs(doc)[0]
    titlepg = sect.find(f"{{{W}}}titlePg")
    if titlepg is not None:
        sect.remove(titlepg)


def _page_en_pie(footer) -> None:
    """Añade un campo PAGE al primer párrafo del pie."""
    p = footer.xpath("//w:p", namespaces=NS)[0]
    begin = etree.SubElement(p, f"{{{W}}}r")
    etree.SubElement(begin, f"{{{W}}}fldChar").set(f"{{{W}}}fldCharType", "begin")
    instr = etree.SubElement(p, f"{{{W}}}r")
    texto = etree.SubElement(instr, f"{{{W}}}instrText")
    texto.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    texto.text = " PAGE \\* MERGEFORMAT "
    end = etree.SubElement(p, f"{{{W}}}r")
    etree.SubElement(end, f"{{{W}}}fldChar").set(f"{{{W}}}fldCharType", "end")


def _quitar_page_del_pie(footer) -> None:
    """Elimina cualquier campo PAGE del pie."""
    for instr in footer.xpath("//w:instrText", namespaces=NS):
        if instr.text and "PAGE" in instr.text:
            instr.getparent().getparent().remove(instr.getparent())


def test_titlepg_presente_no_aplica(docx_base, tmp_path):
    """Con titlePg en el primer sectPr, folio_caratula es n/a (no está en resultados)."""
    destino = tmp_path / "titlepg.docx"
    _mutar(docx_base, destino, {"word/document.xml": lambda d: None})
    res = _resultado(str(destino), "folio_caratula")
    assert res is None  # no aplicable: no aparece en resultados


def test_titlepg_ausente_con_page_en_pie_es_aviso(docx_base, tmp_path):
    """Sin titlePg en el primer sectPr y PAGE en el pie: aviso, no error."""
    destino = tmp_path / "no-titlepg-page.docx"
    _mutar(
        docx_base,
        destino,
        {
            "word/document.xml": _titlepg_ausente_primera,
            "word/footer1.xml": _page_en_pie,
        },
    )
    res = _resultado(str(destino), "folio_caratula")
    assert res is not None
    assert not res["passed"]
    assert res["severity"] == "warning"


def test_titlepg_ausente_sin_page_en_pie_cumple(docx_base, tmp_path):
    """Sin titlePg ni PAGE en el pie: folio_caratula cumple."""
    destino = tmp_path / "no-titlepg-no-page.docx"
    _mutar(
        docx_base,
        destino,
        {
            "word/document.xml": _titlepg_ausente_primera,
            "word/footer1.xml": _quitar_page_del_pie,
        },
    )
    res = _resultado(str(destino), "folio_caratula")
    assert res is not None
    assert res["passed"]
