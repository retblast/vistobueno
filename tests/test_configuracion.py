"""Ajustes del operador y frontera local de la API."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from validator import configuracion
from validator.api import _firma_operador, _ruta_plantilla_constancia, app
from validator.constancia import CAMPOS_MODELO_B
from validator.llm import LLMConfig
from validator.notificacion import ConfigSMTP

CABECERAS = {"X-VistoBueno-Configuracion": "1", "Origin": "http://localhost:8000"}
CLAVE = "VISTOBUENO_SMTP_PASSWORD"


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(configuracion, "RECURSOS", tmp_path)
    monkeypatch.setattr(configuracion, "CONFIG_FILE", tmp_path / "configuracion.json")
    monkeypatch.setattr(configuracion, "MODELO_SUBIDO", tmp_path / "modelo.docx")
    monkeypatch.setattr(configuracion, "MODELO_OFICIAL", tmp_path / "modelo-oficial.docx")
    for campo in configuracion.CAMPOS:
        monkeypatch.delenv(campo.nombre, raising=False)
    with TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as cliente:
        yield cliente


def test_guarda_y_aplica_ajustes_sin_devolver_credenciales(local, monkeypatch):
    cambios = {
        configuracion.FIRMA: "María Torres",
        CLAVE: "contraseña de prueba",
        "VISTOBUENO_SMTP_PORT": "2525",
        "OLLAMA_URL": "http://127.0.0.1:11434",
    }
    respuesta = local.patch("/configuracion", json=cambios, headers=CABECERAS)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.headers["cache-control"] == "no-store"
    assert cambios[CLAVE] not in respuesta.text
    assert _firma_operador() == cambios[configuracion.FIRMA]
    assert ConfigSMTP.desde_entorno().password == cambios[CLAVE]
    assert ConfigSMTP.desde_entorno().port == 2525
    assert LLMConfig.desde_entorno().url == cambios["OLLAMA_URL"]
    monkeypatch.setenv(CLAVE, "configurada mediante entorno")
    lectura = local.get("/configuracion", headers=CABECERAS)
    assert "configurada mediante entorno" not in lectura.text
    assert local.patch("/configuracion", json={CLAVE: None}, headers=CABECERAS).status_code == 422


def test_credenciales_administradas_bloquean_los_ajustes_de_transporte(local, monkeypatch):
    configuracion.guardar({"VISTOBUENO_SMTP_HOST": "smtp.local"})
    monkeypatch.setenv(CLAVE, "contraseña administrada")
    assert ConfigSMTP.desde_entorno().host == ""
    respuesta = local.get("/configuracion", headers=CABECERAS)
    assert next(c for c in respuesta.json()["campos"] if c["nombre"] == "VISTOBUENO_SMTP_HOST")[
        "externo"
    ]
    assert (
        local.patch(
            "/configuracion", json={"VISTOBUENO_SMTP_HOST": "smtp.example"}, headers=CABECERAS
        ).status_code
        == 422
    )


def test_firma_heredada_y_restauracion(local, tmp_path):
    (tmp_path / "firma.txt").write_bytes("\ufeff\r\nMaría Torres\r\nSegunda línea\r\n".encode())
    assert _firma_operador() == "María Torres"
    assert (
        local.patch(
            "/configuracion", json={configuracion.FIRMA: "Otro nombre"}, headers=CABECERAS
        ).status_code
        == 200
    )
    assert _firma_operador() == "Otro nombre"
    assert (
        local.patch(
            "/configuracion", json={configuracion.FIRMA: None}, headers=CABECERAS
        ).status_code
        == 200
    )
    assert _firma_operador() == "María Torres"


def test_firma_heredada_invalida_permita_corregir(local, tmp_path):
    (tmp_path / "firma.txt").write_bytes(b"\xff\xfe")
    assert not local.get("/configuracion", headers=CABECERAS).json()["firma_lista"]


@pytest.mark.parametrize(
    "headers",
    [{}, {**CABECERAS, "Origin": "http://localhost:9000"}, {"X-VistoBueno-Configuracion": "1"}],
)
def test_guardado_requiere_origen_local(local, headers):
    assert (
        local.patch(
            "/configuracion", json={configuracion.FIRMA: "Nombre"}, headers=headers
        ).status_code
        == 403
    )


def test_peer_remoto_no_administra_ni_con_token(local, monkeypatch):
    monkeypatch.setenv("VISTOBUENO_API_TOKEN", "token-interno")
    with TestClient(app, base_url="http://localhost:8000", client=("192.0.2.1", 50000)) as remoto:
        respuesta = remoto.get(
            "/configuracion", headers={**CABECERAS, "X-VistoBueno-Token": "token-interno"}
        )
        assert respuesta.status_code == 403


def test_env_de_arranque_y_dspace_no_se_pueden_cambiar(local):
    for nombre in ("VISTOBUENO_HOST", "VISTOBUENO_DSPACE", "NO_EXISTE"):
        respuesta = local.patch("/configuracion", json={nombre: "true"}, headers=CABECERAS)
        assert respuesta.status_code == 422
    assert not configuracion.CONFIG_FILE.exists()


def test_entrada_invalida_no_modifica_el_guardado(local):
    respuesta = local.patch(
        "/configuracion",
        json={configuracion.FIRMA: "María Torres", "VISTOBUENO_SMTP_PORT": "65536"},
        headers=CABECERAS,
    )
    assert respuesta.status_code == 422
    assert not configuracion.CONFIG_FILE.exists()


@pytest.mark.parametrize(
    "direccion", ["http://localhost:abc", "http://localhost:65536", "http://localhost:0"]
)
def test_rechaza_puertos_invalidos_de_ollama(local, direccion):
    respuesta = local.patch("/configuracion", json={"OLLAMA_URL": direccion}, headers=CABECERAS)
    assert respuesta.status_code == 422
    assert not configuracion.CONFIG_FILE.exists()


@pytest.mark.parametrize("direccion", ["http://localhost", "http://[::1]:11434"])
def test_acepta_direcciones_validas_de_ollama(local, direccion):
    respuesta = local.patch("/configuracion", json={"OLLAMA_URL": direccion}, headers=CABECERAS)
    assert respuesta.status_code == 200
    assert LLMConfig.desde_entorno().url == direccion


def test_rechaza_vigencias_incompatibles_sin_cambiar_los_ajustes(local, monkeypatch):
    autofill, tramite = configuracion.TTL_AUTORRELLENO, configuracion.TTL_TRAMITE
    assert local.patch("/configuracion", json={tramite: "60"}, headers=CABECERAS).status_code == 422
    cambios = {autofill: "30", tramite: "60"}
    assert local.patch("/configuracion", json=cambios, headers=CABECERAS).status_code == 200
    assert (
        local.patch("/configuracion", json={autofill: None}, headers=CABECERAS).status_code == 422
    )
    assert configuracion.valor(autofill) == "30"
    monkeypatch.setenv(autofill, "120")
    assert local.patch("/configuracion", json={tramite: "90"}, headers=CABECERAS).status_code == 422
    assert (
        local.patch("/configuracion", json={tramite: "120"}, headers=CABECERAS).status_code == 200
    )


def test_guarda_modelo_b_y_rechaza_documento_sin_campos(local, tmp_path):
    path = tmp_path / "modelo-para-cargar.docx"

    def cargar(campos):
        doc = Document()
        for campo in campos:
            instruccion = OxmlElement("w:fldSimple")
            instruccion.set(qn("w:instr"), f" MERGEFIELD {campo} ")
            doc.add_paragraph()._p.append(instruccion)
        doc.save(path)
        return local.post(
            "/configuracion/modelo-b",
            files={"archivo": ("modelo.docx", path.read_bytes())},
            headers=CABECERAS,
        )

    assert cargar([]).status_code == 422
    assert cargar(["TESIS__TSP", "N_MATRIC", "DIRECCION_URL"]).status_code == 422
    assert not configuracion.MODELO_SUBIDO.exists()
    campos = [
        "TESIS__TSP",
        "BACHILLER__LICENCIADO",
        "N_MATRIC",
        "DD",
        "MM",
        "AA",
        "HORA",
        "AÑO",
        "DIRECCION_URL",
        "FECHA_DEL_DOC",
        "ESCUELAS",
    ]
    assert cargar([*campos[1:], "TESIS__TSP_ADICIONAL"]).status_code == 422
    respuesta = cargar(campos)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["modelo_listo"]
    assert _ruta_plantilla_constancia() == configuracion.MODELO_SUBIDO
    assert cargar(campos[1:]).status_code == 422
    assert configuracion.modelo_valido(_ruta_plantilla_constancia())


def test_guardados_concurrentes_no_descartan_otros_campos(local):
    cambios = [
        {configuracion.FIRMA: "María Torres"},
        {"VISTOBUENO_SMTP_PORT": "2525"},
    ]
    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(configuracion.guardar, cambios))
    assert _firma_operador() == "María Torres"
    assert ConfigSMTP.desde_entorno().port == 2525


@pytest.mark.parametrize("contenido", [b"{", b"\xff", b"[]", b'{"secreto":"dato-privado-prueba"'])
def test_recupera_configuracion_danada_sin_exponer_su_contenido(local, tmp_path, contenido):
    archivo = configuracion.CONFIG_FILE
    archivo.write_bytes(contenido)
    lectura = local.get("/configuracion", headers=CABECERAS)
    assert lectura.status_code == 200
    assert lectura.json()["requiere_recuperacion"]
    assert "dato-privado-prueba" not in lectura.text
    assert (
        local.patch(
            "/configuracion", json={configuracion.FIRMA: "María Torres"}, headers=CABECERAS
        ).status_code
        == 409
    )
    respuesta = local.post("/configuracion/recuperar", headers=CABECERAS)
    assert respuesta.status_code == 200, respuesta.text
    assert not respuesta.json()["requiere_recuperacion"]
    assert "dato-privado-prueba" not in respuesta.text
    (copia,) = tmp_path.glob("configuracion.danada.*.json")
    assert copia.read_bytes() == contenido
    assert archivo.read_bytes() == b"{}"
    assert (
        local.patch(
            "/configuracion", json={configuracion.FIRMA: "María Torres"}, headers=CABECERAS
        ).status_code
        == 200
    )
    assert _firma_operador() == "María Torres"
    assert local.post("/configuracion/recuperar", headers=CABECERAS).status_code == 200
    assert _firma_operador() == "María Torres"
    assert list(tmp_path.glob("configuracion.danada.*.json")) == [copia]


def test_recuperacion_preserva_modelo_y_ajustes_del_entorno(local, monkeypatch):
    doc = Document()
    for campo in CAMPOS_MODELO_B:
        instruccion = OxmlElement("w:fldSimple")
        instruccion.set(qn("w:instr"), f" MERGEFIELD {campo} ")
        doc.add_paragraph()._p.append(instruccion)
    doc.save(configuracion.MODELO_SUBIDO)
    configuracion.CONFIG_FILE.write_bytes(b"{")
    monkeypatch.setenv(configuracion.FIRMA, "Firma de administración")
    assert (
        local.post(
            "/configuracion/recuperar", headers={**CABECERAS, "Origin": "http://localhost:9000"}
        ).status_code
        == 403
    )
    respuesta = local.post("/configuracion/recuperar", headers=CABECERAS)
    assert respuesta.status_code == 200
    assert respuesta.json()["firma_lista"]
    assert respuesta.json()["modelo_listo"]
    assert _ruta_plantilla_constancia() == configuracion.MODELO_SUBIDO
    assert _firma_operador() == "Firma de administración"


def test_error_de_respaldo_conserva_archivo_original(local, tmp_path, monkeypatch):
    def fallar(*args):
        raise OSError("Sin espacio")

    configuracion.CONFIG_FILE.write_bytes(b"{")
    monkeypatch.setattr(configuracion.shutil, "copyfileobj", fallar)
    assert local.post("/configuracion/recuperar", headers=CABECERAS).status_code == 500
    assert configuracion.CONFIG_FILE.read_bytes() == b"{"
    assert not list(tmp_path.glob("configuracion.danada.*.json"))


def test_reinicio_pendiente_compara_vigencias_activas_y_guardadas(local, monkeypatch):
    from validator import api

    relleno, tramite = configuracion.TTL_AUTORRELLENO, configuracion.TTL_TRAMITE
    monkeypatch.setattr(api, "TTL_AUTORRELLENO_SEG", 3600.0)
    monkeypatch.setattr(api, "TTL_TRAMITE_SEG", 86400.0)

    respuesta = local.patch(
        "/configuracion", json={relleno: "300", tramite: "600"}, headers=CABECERAS
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["reinicio_pendiente"]
    lectura = local.get("/configuracion", headers=CABECERAS).json()
    assert lectura["reinicio_pendiente"]
    assert lectura["vigencias_activas"] == {"autorrelleno_seg": 3600.0, "tramite_seg": 86400.0}

    monkeypatch.setattr(api, "TTL_AUTORRELLENO_SEG", 300.0)
    monkeypatch.setattr(api, "TTL_TRAMITE_SEG", 600.0)
    lectura = local.get("/configuracion", headers=CABECERAS).json()
    assert not lectura["reinicio_pendiente"]
    assert lectura["vigencias_activas"] == {"autorrelleno_seg": 300.0, "tramite_seg": 600.0}
