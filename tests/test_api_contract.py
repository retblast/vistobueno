"""Tests de contrato para el endpoint POST /validar.

Verifica que la API devuelva los códigos de estado, la estructura
de respuesta y los campos correctos según el CONTRATO_API.md.

Uso:
    pytest tests/test_api_contract.py -v
"""

import asyncio
import io
import time
import zipfile
from pathlib import Path

import pytest
from _docx_generator import build_large_docx
from _mutations import aplicar_mutacion
from conftest import (
    CAMPOS_METADATOS,
    CAMPOS_RESULTADO,
    CAMPOS_RESUMEN,
    CLIENTE,
    MIME_DOCX,
    ruta_docx_prueba,
    subir_plantilla,
)
from docx_factory import compilar_docx, configuracion_base
from fastapi.testclient import TestClient

import validator.api
from validator.api import CAMPOS_EXTRAIDOS_FICHA, CAMPOS_MANUALES_FICHA, REGLAS_YAML_PATH, app
from validator.api_models import ResultadoReglaAPI
from validator.engine import build_report, load_rules, validate_docx

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _zip_con_documento_xml(documento_xml: str) -> bytes:
    """Construye un ZIP mínimo cuyo ``word/document.xml`` tiene el XML dado."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", documento_xml)
    return buffer.getvalue()


def _correr_dependencia(dependencia) -> None:
    """Ejecuta una dependencia con `yield` hasta el final.

    Las dependencias de cupo son generadores: el `finally` (que libera
    el hueco de la cota) corre cuando el generador termina.
    """

    async def _correr() -> None:
        async for _ in dependencia():
            pass

    asyncio.run(_correr())


# ---------------------------------------------------------------------------
# Tests: respuesta exitosa (200)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def respuesta_plantilla():
    """Envía la plantilla oficial una sola vez por módulo.

    Una sola validación (47 reglas) alcanza para todos los tests de
    TestRespuestaExitosa, cuya aserciones son de solo lectura.
    """
    return subir_plantilla()


class TestRespuestaExitosa:
    """Tests para el caso feliz: DOCX válido → 200 con reporte completo."""

    @pytest.fixture(autouse=True)
    def _cargar_respuesta(self, respuesta_plantilla):
        """Comparte la respuesta en cada test (las aserciones solo leen)."""
        self.respuesta = respuesta_plantilla
        self.datos = respuesta_plantilla.json()

    def test_status_code(self):
        """El endpoint debe devolver 200 para un DOCX válido."""
        assert self.respuesta.status_code == 200

    def test_semaforo_presente(self):
        """La respuesta debe incluir 'semaforo' (verde o rojo)."""
        assert "semaforo" in self.datos
        assert self.datos["semaforo"] in ("verde", "rojo")

    def test_resumen_estructura(self):
        """El resumen debe tener total, fallidos_error, fallidos_warning."""
        resumen = self.datos["resumen"]
        assert set(resumen.keys()) == CAMPOS_RESUMEN
        assert isinstance(resumen["total"], int)
        assert resumen["total"] > 0

    def test_resultados_es_lista(self):
        """resultados debe ser una lista con al menos un elemento."""
        assert isinstance(self.datos["resultados"], list)
        assert len(self.datos["resultados"]) > 0

    def test_resultados_campos(self):
        """Cada resultado debe tener los campos del contrato."""
        for r in self.datos["resultados"]:
            assert set(r.keys()) == CAMPOS_RESULTADO, f"Faltan campos en: {r['rule_id']}"

    def test_resultados_severidades_validas(self):
        """Las severidades deben ser 'error' o 'warning'."""
        for r in self.datos["resultados"]:
            assert r["severidad"] in ("error", "warning")

    def test_resultados_paso_es_bool(self):
        """El campo 'paso' debe ser booleano."""
        for r in self.datos["resultados"]:
            assert isinstance(r["paso"], bool)

    def test_prompts_ia_presente(self):
        """como_preguntar_a_una_ia debe ser una lista."""
        assert "como_preguntar_a_una_ia" in self.datos
        assert isinstance(self.datos["como_preguntar_a_una_ia"], list)

    def test_prompts_ia_campos(self):
        """Cada prompt IA debe tener rule_id y prompt."""
        for p in self.datos["como_preguntar_a_una_ia"]:
            assert "rule_id" in p
            assert "prompt" in p
            assert isinstance(p["prompt"], str)
            assert len(p["prompt"]) > 0

    def test_metadatos_presente(self):
        """La respuesta debe incluir metadatos del procesamiento."""
        metadatos = self.datos["metadatos"]
        assert set(metadatos.keys()) == CAMPOS_METADATOS
        assert metadatos["archivo_nombre"] == "tesis.docx"
        assert metadatos["archivo_tamano_bytes"] > 0

        # Semántica nueva: reglas_evaluadas = total_evaluadas (43 para doc bueno),
        # reglas_totales = total de reglas en YAML (50)
        rules_data = load_rules(REGLAS_YAML_PATH)
        resultados_motor = validate_docx(str(ruta_docx_prueba()), rules_data)
        reporte = build_report(resultados_motor)
        assert metadatos["reglas_evaluadas"] == reporte["resumen"]["total_evaluadas"]
        assert metadatos["reglas_totales"] == reporte["resumen"]["total"]

    def test_aplicable_en_resultados(self):
        """Cada resultado debe tener 'aplicable'; las dos estructuras de otros
        tipos deben venir con aplicable=False para el documento bueno."""
        aplicables = {r["rule_id"]: r["aplicable"] for r in self.datos["resultados"]}
        # Regla genérica siempre aplicable
        assert aplicables.get("papel_tamano") is True
        # Las 3 estructuras TINV: solo la cuantitativa aplica al doc bueno
        assert aplicables.get("estructura_tinv_cuantitativo") is True
        assert aplicables.get("estructura_tinv_cualitativo") is False
        assert aplicables.get("estructura_tinv_revision_literatura") is False

    def test_resumen_conteos_nuevos(self):
        """Los nuevos campos del resumen coinciden con el motor."""
        rules_data = load_rules(REGLAS_YAML_PATH)
        resultados_motor = validate_docx(str(ruta_docx_prueba()), rules_data)
        reporte = build_report(resultados_motor)
        resumen = self.datos["resumen"]
        assert resumen["total_evaluadas"] == reporte["resumen"]["total_evaluadas"]
        assert resumen["reglas_no_aplicables"] == reporte["resumen"]["reglas_no_aplicables"]

    def test_tipo_documento_metadata(self):
        """Metadatos opcionales de tipo de documento están presentes."""
        metadatos = self.datos["metadatos"]
        for campo in (
            "tipo_documento_declarado",
            "tipo_documento_inferido",
            "tipo_documento_estado",
        ):
            assert campo in metadatos, f"Falta {campo} en metadatos"
        # Para el doc bueno (plantilla cuantitativa), se infiere el tipo
        assert metadatos["tipo_documento_estado"] == "vigente"
        assert metadatos["tipo_documento_inferido"] is not None

    def test_coherencia_semaforo_resumen(self):
        """Si hay fallidos_error > 0, semáforo debe ser 'rojo'."""
        if self.datos["resumen"]["fallidos_error"] > 0:
            assert self.datos["semaforo"] == "rojo"
        else:
            assert self.datos["semaforo"] == "verde"


# ---------------------------------------------------------------------------
# Tests: query param incluir_prompts_ia
# ---------------------------------------------------------------------------


class TestQueryParams:
    """Tests para el parámetro incluir_prompts_ia."""

    def test_prompts_deshabilitados(self):
        """Si incluir_prompts_ia=false, la lista debe estar vacía."""
        respuesta = subir_plantilla("/validar?incluir_prompts_ia=false")
        assert respuesta.status_code == 200
        assert respuesta.json()["como_preguntar_a_una_ia"] == []

    def test_prompts_habilitados_por_defecto(self):
        """Por defecto, los prompts IA deben estar habilitados."""
        respuesta = subir_plantilla()
        assert respuesta.status_code == 200
        # Si hay errores, debe haber prompts
        datos = respuesta.json()
        if datos["resumen"]["fallidos_error"] + datos["resumen"]["fallidos_warning"] > 0:
            assert len(datos["como_preguntar_a_una_ia"]) > 0


# ---------------------------------------------------------------------------
# Tests: errores de cliente
# ---------------------------------------------------------------------------


class TestErrores:
    """Tests para los diferentes códigos de error."""

    def test_archivo_faltante(self):
        """Sin campo 'archivo' → 422 (validación de FastAPI)."""
        respuesta = CLIENTE.post("/validar")
        assert respuesta.status_code == 422

    def test_tipo_no_soportado(self):
        """Archivo .txt → 415."""
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("prueba.txt", b"contenido", "text/plain")},
        )
        assert respuesta.status_code == 415
        assert "detail" in respuesta.json()

    def test_archivo_vacio(self):
        """Archivo vacío .docx → 422."""
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("vacio.docx", b"", MIME_DOCX)},
        )
        assert respuesta.status_code == 422
        assert "vacío" in respuesta.json()["detail"]

    def test_archivo_corrupto(self):
        """Archivo ZIP corrupto con extensión .docx → 422."""
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("corrupto.docx", b"esto no es un zip", MIME_DOCX)},
        )
        assert respuesta.status_code == 422
        assert "detail" in respuesta.json()

    def test_zip_valido_pero_no_docx(self):
        """ZIP válido pero sin document.xml → 422 (corrupto)."""
        # Crear un ZIP válido pero con contenido que no es DOCX
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("random/file.txt", "esto no es un documento Word")
            zf.writestr("data/info.json", '{"clave": "valor"}')
        buf.seek(0)
        contenido = buf.read()

        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("falso.docx", contenido, MIME_DOCX)},
        )
        # La API comprueba la parte principal antes de ejecutar las reglas.
        assert respuesta.status_code == 422
        detalle = respuesta.json()["detail"]
        assert "Word válido" in detalle
        assert "word/document.xml" in detalle

    @pytest.mark.parametrize(
        ("documento_xml", "detalle_esperado"),
        [
            ("<broken", "XML inválido"),
            ('<documento xmlns="urn:otro"/>', "raíz"),
            (f'<w:document xmlns:w="{W_NS}"/>', "w:body"),
        ],
        ids=["xml-mal-formado", "raiz-ajena", "cuerpo-ausente"],
    )
    def test_documento_word_invalido_responde_422(
        self,
        documento_xml: str,
        detalle_esperado: str,
    ):
        """XML, raíz o cuerpo inválidos se atribuyen al archivo, con 422."""
        contenido = _zip_con_documento_xml(documento_xml)
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("invalido.docx", contenido, MIME_DOCX)},
        )

        assert respuesta.status_code == 422
        detalle = respuesta.json()["detail"]
        assert detalle_esperado in detalle
        assert "Traceback" not in detalle
        assert "InvalidDocumentError" not in detalle

    def test_configuracion_de_reglas_invalida_responde_500(self, monkeypatch):
        """Una configuración rota es un error del servidor, no del DOCX."""
        reglas_invalidas = {
            "reglas": [
                {
                    "id": "configuracion_invalida",
                    "atributo_xml": {
                        "parte": "document",
                        "xpath": "//w:body",
                        "atributo": "@w:val",
                        "comparacion": "eq",
                    },
                }
            ]
        }
        monkeypatch.setattr(validator.api, "_get_rules", lambda: reglas_invalidas)

        respuesta = subir_plantilla()

        assert respuesta.status_code == 500
        detalle = respuesta.json()["detail"]
        assert "configuración de reglas inválida" in detalle
        assert "Traceback" not in detalle
        # El detalle del YAML no se filtra al cliente: queda en el log.
        assert "regla_invalida" not in detalle

    @pytest.mark.parametrize(
        "error",
        [
            ValueError("configuración de reglas inválida"),
            KeyError("configuración de reglas inválida: regla_invalida"),
        ],
        ids=["value-error", "key-error"],
    )
    def test_error_de_configuracion_no_se_presenta_como_422(self, monkeypatch, error):
        """Un error de reglas no puede culpar al DOCX."""

        def validar_con_configuracion_rota(*_args, **_kwargs):
            raise error

        monkeypatch.setattr(validator.api, "validate_docx", validar_con_configuracion_rota)

        respuesta = subir_plantilla()

        assert respuesta.status_code == 500
        detalle = respuesta.json()["detail"]
        assert "Error interno del validador" in detalle
        # El detalle no filtra la excepción (puede traer rutas del servidor
        # o reglas internas): el diagnóstico queda en el log.
        assert type(error).__name__ not in detalle
        assert "Traceback" not in detalle

    def test_docx_admitido_responde_200(self):
        """Un DOCX válido conserva la respuesta normal del endpoint."""
        respuesta = subir_plantilla()
        assert respuesta.status_code == 200
        assert respuesta.json()["semaforo"] in ("verde", "rojo")

    def test_docx_sin_partes_opcionales_responde_200(self):
        """Las partes OPC opcionales no convierten un DOCX válido en un 500."""
        documento_xml = (
            f'<w:document xmlns:w="{W_NS}"><w:body><w:p><w:r>'
            "<w:t>Documento mínimo</w:t></w:r></w:p></w:body></w:document>"
        )
        respuesta = CLIENTE.post(
            "/validar",
            files={
                "archivo": (
                    "minimo.docx",
                    _zip_con_documento_xml(documento_xml),
                    MIME_DOCX,
                )
            },
        )

        assert respuesta.status_code == 200
        assert respuesta.json()["semaforo"] in ("verde", "rojo")

    def test_archivo_demasiado_grande(self):
        """Archivo >10 MB → 413."""
        contenido = build_large_docx(target_bytes=11 * 1024 * 1024)
        assert len(contenido) > 10 * 1024 * 1024

        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("grande.docx", contenido, MIME_DOCX)},
        )
        assert respuesta.status_code == 413
        assert "excede" in respuesta.json()["detail"].lower()

    def test_archivo_limite_exacto(self):
        """Archivo justo bajo 10 MB → 200 (debe pasar)."""
        min_bytes = 10 * 1024 * 1024
        contenido = build_large_docx(target_bytes=min_bytes, seed=99)
        assert len(contenido) <= min_bytes

        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("limite.docx", contenido, MIME_DOCX)},
        )
        assert respuesta.status_code == 200
        assert respuesta.json()["semaforo"] in ("verde", "rojo")

    def test_archivo_sin_nombre(self):
        """UploadFile con nombre vacío → 400 o 422."""
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("", b"contenido", MIME_DOCX)},
        )
        assert respuesta.status_code in (400, 422)

    def test_content_type_omitido(self):
        """Sin Content-Type específico → debe aceptarse por extensión .docx."""
        respuesta = subir_plantilla(mime="")
        assert respuesta.status_code == 200

    def test_archivo_nombre_con_espacios(self):
        """Nombre con espacios y caracteres especiales → debe procesarse."""
        respuesta = subir_plantilla(nombre="mi tesis (copia).docx")
        assert respuesta.status_code == 200
        assert respuesta.json()["metadatos"]["archivo_nombre"] == "mi tesis (copia).docx"

    def test_content_type_octet_stream(self):
        """Algunos navegadores envían application/octet-stream para .docx → debe aceptarse."""
        respuesta = subir_plantilla(mime="application/octet-stream")
        assert respuesta.status_code == 200
        assert respuesta.json()["semaforo"] in ("verde", "rojo")

    def test_content_type_zip(self):
        """Un .docx es un ZIP: el MIME application/zip es legítimo → 200.

        AUD-13: el backend rechazaba con 415 un .docx real enviado como
        `application/zip`, mientras el frontend lo aceptaba (acepta por
        MIME o por extensión). La puerta real es la extensión .docx más la
        firma PK del archivo.
        """
        respuesta = subir_plantilla(mime="application/zip")
        assert respuesta.status_code == 200
        assert respuesta.json()["semaforo"] in ("verde", "rojo")

    def test_content_type_invalido_sigue_dando_415(self):
        """Un MIME que no es de un paquete Office/zip → 415."""
        respuesta = subir_plantilla(mime="text/plain")
        assert respuesta.status_code == 415
        assert "Content-Type" in respuesta.json()["detail"]

    def test_zip_magic_bytes_invalidos(self):
        """Archivo .docx con cabecera que no es ZIP (PK) → 422."""
        contenido = b"MZ" + b"\x00" * 200  # cabecera MZ (EXE) + relleno
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("falso.docx", contenido, MIME_DOCX)},
        )
        # Validación temprana de magic bytes → 422 con mensaje de cabecera
        assert respuesta.status_code == 422
        assert "cabecera" in respuesta.json()["detail"]
        assert "PK" in respuesta.json()["detail"]

    def test_zip_magic_bytes_truncados(self):
        """Cabecera ZIP incompleta (solo 'PK\\x03') → 422."""
        contenido = b"PK\x03"
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("truncado.docx", contenido, MIME_DOCX)},
        )
        assert respuesta.status_code == 422
        assert "cabecera" in respuesta.json()["detail"]

    def test_mensajes_error_son_descriptivos(self):
        """Todos los mensajes de error deben tener 'detail' con información útil."""
        # Sin archivo → FastAPI devuelve 422 con lista de errores
        r1 = CLIENTE.post("/validar")
        assert r1.status_code == 422
        assert "detail" in r1.json()

        # Tipo no soportado → mensaje en español
        r2 = CLIENTE.post(
            "/validar",
            files={"archivo": ("prueba.txt", b"contenido", "text/plain")},
        )
        assert r2.status_code == 415
        assert isinstance(r2.json()["detail"], str)
        assert len(r2.json()["detail"]) > 0

        # Archivo vacío
        r3 = CLIENTE.post(
            "/validar",
            files={"archivo": ("vacio.docx", b"", MIME_DOCX)},
        )
        assert r3.status_code == 422
        assert isinstance(r3.json()["detail"], str)
        assert len(r3.json()["detail"]) > 0

        # Archivo corrupto → 422 (BadZipFile capturado)
        r4 = CLIENTE.post(
            "/validar",
            files={"archivo": ("corrupto.docx", b"no es zip", MIME_DOCX)},
        )
        assert r4.status_code == 422
        assert isinstance(r4.json()["detail"], str)
        assert len(r4.json()["detail"]) > 0

    def test_error_interno_de_mapeo_responde_500(self, monkeypatch):
        """B6: un bug interno del mapeo a DTO no debe vestirse de 422.

        pydantic.ValidationError es subclase de ValueError. Cuando el
        except ValueError cubría toda la respuesta, un fallo interno
        del mapeo respondía 422 culpando al DOCX del estudiante.
        """

        def dto_roto(r):
            # Construcción inválida a propósito: pydantic lanza ValidationError
            return ResultadoReglaAPI(paso="no-es-bool", severidad="no-existe")

        monkeypatch.setattr(validator.api, "_rule_result_a_dto", dto_roto)
        contenido = build_large_docx(target_bytes=1024)
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("tesis.docx", contenido, MIME_DOCX)},
        )
        assert respuesta.status_code == 500
        assert "Error interno del validador" in respuesta.json()["detail"]


# ---------------------------------------------------------------------------
# Tests: validación del campo correo (opcional)
# ---------------------------------------------------------------------------


class TestCorreo:
    """Cobertura del campo 'correo' (opcional) de POST /validar."""

    def _docx_payload(self) -> dict:
        """Payload mínimo para tests de validación del campo correo.

        El contenido NO es un DOCX real: solo lleva la firma PK para pasar
        el chequeo de magic bytes. Funciona porque la validación de 'correo'
        ocurre ANTES de procesar el archivo; si ese orden cambia, estos
        tests fallarían por el DOCX falso.
        """
        return {"archivo": ("prueba.docx", b"PK\x03\x04contenido-de-prueba", MIME_DOCX)}

    def test_correo_valido_aceptado(self):
        """Correo válido → la validación de campos no falla con 422 de correo."""
        respuesta = subir_plantilla(data={"correo": "estudiante@unitru.edu.pe"})
        assert respuesta.status_code == 200

    def test_correo_invalido_rechazado(self):
        """Correo sin formato válido → 422 con mensaje en español."""
        respuesta = CLIENTE.post(
            "/validar",
            data={"correo": "no-es-un-correo"},
            files=self._docx_payload(),
        )
        assert respuesta.status_code == 422
        assert "Correo electrónico inválido" in respuesta.json()["detail"]

    def test_correo_ausente_aceptado(self):
        """Campo 'correo' omitido → 200 (retrocompatible, opcional)."""
        respuesta = subir_plantilla()
        assert respuesta.status_code == 200

    def test_correo_vacio_tratado_como_ausente(self):
        """Correo vacío ('') → tratado como ausente, no rechazado."""
        respuesta = subir_plantilla(data={"correo": ""})
        assert respuesta.status_code == 200

    def test_correo_con_espacios_normalizado(self):
        """Correo con espacios alrededor → normalizado y aceptado."""
        respuesta = subir_plantilla(data={"correo": "  estudiante@unitru.edu.pe  "})
        assert respuesta.status_code == 200

    def test_correo_invalido_detectado_antes_de_procesar_archivo(self):
        """Correo inválido con archivo corrupto → falla primero por correo (422)."""
        respuesta = CLIENTE.post(
            "/validar",
            data={"correo": "@@malformed@@"},
            files={"archivo": ("corrupto.docx", b"no es zip", MIME_DOCX)},
        )
        assert respuesta.status_code == 422
        assert "Correo electrónico inválido" in respuesta.json()["detail"]


# ---------------------------------------------------------------------------
# Tests: límite de peticiones (AUD-12)
# ---------------------------------------------------------------------------


class TestLimitePeticiones:
    """Límite in-app sobre POST /validar (protege el CPU del motor).

    `POST /validar` recompila el DSL en cada request: el recurso a
    proteger es el proceso, no los datos. El límite es una ventana fija
    por IP y vive en memoria (sin base de datos).
    """

    def test_rafaga_devuelve_429(self, monkeypatch):
        """Más peticiones que el máximo en la ventana → 429 con Retry-After."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_MAX", "2")
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_VENTANA_SEG", "60")
        assert subir_plantilla().status_code == 200
        assert subir_plantilla().status_code == 200
        rebotada = subir_plantilla()
        assert rebotada.status_code == 429
        assert rebotada.headers.get("Retry-After")
        assert "peticiones" in rebotada.json()["detail"].lower()

    def test_otra_ip_no_Comparte_cupon(self, monkeypatch):
        """El cupón es por IP: otra dirección sigue entrando."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_MAX", "1")
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_VENTANA_SEG", "60")
        otro = TestClient(app, client=("127.0.0.2", 50001), base_url="http://127.0.0.1")
        with open(ruta_docx_prueba(), "rb") as f:
            archivos = {"archivo": ("tesis.docx", f.read(), MIME_DOCX)}
        assert CLIENTE.post("/validar", files=archivos).status_code == 200
        assert CLIENTE.post("/validar", files=archivos).status_code == 429
        assert otro.post("/validar", files=archivos).status_code == 200

    def test_ventana_vencida_libera_el_cupon(self, monkeypatch):
        """Pasada la ventana, la misma IP vuelve a poder entrar."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_MAX", "1")
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_VENTANA_SEG", "1")
        assert subir_plantilla().status_code == 200
        assert subir_plantilla().status_code == 429
        time.sleep(1.1)
        assert subir_plantilla().status_code == 200

    def test_limite_desactivado_no_afecta(self, monkeypatch):
        """Con máximo 0 el límite queda apagado."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_MAX", "0")
        for _ in range(5):
            assert subir_plantilla().status_code == 200

    def test_configuracion_invalida_cae_al_default(self, monkeypatch):
        """Una variable basura no rompe la API: usa el valor por defecto."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_MAX", "no-es-un-numero")
        maximo, ventana = validator.api._config_limite_peticiones()
        assert maximo == validator.api.MAXIMO_PETICIONES_DEFAULT
        assert ventana == validator.api.VENTANA_PETICIONES_DEFAULT
        assert subir_plantilla().status_code == 200

    def test_cupo_cpu_corta_la_rafaga(self, monkeypatch):
        """Sin VISTOBUENO_RATE_LIMIT_MAX rige el cupo adaptativo por CPU."""
        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_MAX", raising=False)
        monkeypatch.setattr(
            validator.api,
            "_LIMITADOR_CPU_VALIDACION",
            # Presupuesto mínimo: cualquier validación real lo agota.
            validator.api.LimitadorCPU(presupuesto_segundos=0.001),
        )
        assert subir_plantilla().status_code == 200
        rebotada = subir_plantilla()
        assert rebotada.status_code == 429
        assert rebotada.headers.get("Retry-After")
        assert "validación" in rebotada.json()["detail"].lower()

    def test_cupo_cpu_por_defecto_no_bloquea_el_uso_normal(self, monkeypatch):
        """Con el cupo por defecto, una sesión normal (3 validaciones) entra."""
        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_MAX", raising=False)
        for _ in range(3):
            assert subir_plantilla().status_code == 200

    def test_rechazo_mensaje_coherente_con_retry_after(self, monkeypatch):
        """El mensaje 429 usa la misma espera que el header Retry-After."""
        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_MAX", raising=False)
        # Presupuesto ínfimo: cualquier validación lo agota y el siguiente
        # rechazo debe indicar cuánto esperar.
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=0.001)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_VALIDACION", cupo)
        assert subir_plantilla().status_code == 200
        rebotada = subir_plantilla()
        assert rebotada.status_code == 429
        espera = int(rebotada.headers["Retry-After"])
        detalle = rebotada.json()["detail"].lower()
        # La espera se dice siempre en segundos: el mensaje y el header
        # expresan el mismo número (ni minutos redondeados).
        unidad = "segundo" if espera == 1 else "segundos"
        assert f"{espera} {unidad}" in detalle
        assert "minuto" not in detalle
        assert "validación" in detalle


class TestLimitadorCPU:
    """El cupo adaptativo rinde menos en un equipo lento con el mismo
    presupuesto: no hace falta calibrar una constante por hardware."""

    @staticmethod
    def _entran(cupo, coste: float) -> int:
        """Cuenta peticiones admitidas hasta agotar el presupuesto."""
        total = 0
        while cupo.adquirir()[0]:
            total += 1
            cupo.registrar_coste(coste)
            if total > 100:  # pragma: no cover - salvaguarda del test
                break
        return total

    def test_el_mismo_presupuesto_admite_menos_en_un_equipo_lento(self):
        # Ventana enorme: la fuga es despreciable y se mide solo la ráfaga.
        # Presupuesto 0.55 evita el borde exacto de la suma en coma flotante.
        rapido = validator.api.LimitadorCPU(presupuesto_segundos=0.55, ventana_segundos=3600)
        lento = validator.api.LimitadorCPU(presupuesto_segundos=0.55, ventana_segundos=3600)
        assert self._entran(rapido, 0.06) == 10  # ~60 ms por validación
        assert self._entran(lento, 0.25) == 3  # ~250 ms por validación

    def test_el_rechazo_indica_cuanto_esperar(self):
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=0.1)
        cupo.registrar_coste(0.2)
        permitido, reintentar = cupo.adquirir()
        assert permitido is False
        assert reintentar > 1.0

    def test_dos_tesis_normales_seguidas_caben_en_el_cupo_por_defecto(self):
        """RI-01: una tesis real no agota el cupo y la siguiente entra.

        El coste de 3.8 s es el medido con las tesis reales del corpus
        después de RI-07 (PR #126): ~3.75-3.8 s de CPU por validación en
        la máquina del operador. La comprobación del limitador es
        `deuda < presupuesto`: con 5 s la segunda tesis entra; la tercera
        ya espera al cupo.
        """
        cupo = validator.api.LimitadorCPU()
        coste_tesis = 3.8
        assert cupo.presupuesto == 5.0

        assert cupo.adquirir()[0] is True
        cupo.registrar_coste(coste_tesis)
        assert cupo.adquirir()[0] is True
        cupo.registrar_coste(coste_tesis)

        permitido, reintentar = cupo.adquirir()
        assert permitido is False
        # (7.6 s de deuda - 5 s de presupuesto) / (5 s por minuto) = 31.2 s
        assert reintentar == pytest.approx(31.2, abs=0.1)

    def test_el_mensaje_del_rechazo_usa_singular_y_plural(self):
        """RI-01: el mensaje no dice «1 segundos» ni redondea de menos."""
        with pytest.raises(validator.api.HTTPException) as un_segundo:
            validator.api._rechazar_por_limite(1.0, "validación")
        assert un_segundo.value.headers == {"Retry-After": "1"}
        assert "1 segundo " in un_segundo.value.detail
        assert "1 segundos" not in un_segundo.value.detail

        # La espera se dice siempre en segundos: el mensaje y el header
        # expresan el MISMO número (ni minutos redondeados).
        with pytest.raises(validator.api.HTTPException) as un_minuto:
            validator.api._rechazar_por_limite(60.0, "validación")
        assert un_minuto.value.headers == {"Retry-After": "60"}
        assert "60 segundos " in un_minuto.value.detail
        assert "minuto" not in un_minuto.value.detail

        with pytest.raises(validator.api.HTTPException) as dos_minutos:
            validator.api._rechazar_por_limite(119.2, "validación")
        assert dos_minutos.value.headers == {"Retry-After": "120"}
        assert "120 segundos " in dos_minutos.value.detail

    def test_un_presupuesto_de_cero_desactiva_el_cupo(self):
        """Presupuesto 0 = cupo apagado (salida de emergencia del operador)."""
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=0.0)
        cupo.registrar_coste(5.0)
        assert cupo.adquirir()[0] is True
        assert cupo.deuda == 0.0


class TestMedicionDelCoste:
    """El cupo cobra CPU, no latencia (revisión PR #71, B1).

    Con varias peticiones a la vez, la latencia incluye la espera del
    GIL: no es trabajo. Medirlo hacía que el cupo dependiera de la carga
    del equipo y no del trabajo pesado.
    """

    def test_el_medidor_ignora_la_espera(self):
        """Un trabajo que solo espera no consume presupuesto de CPU."""
        medidor = validator.api._MedidorCPU()
        medidor.medir(time.sleep, 0.3)
        assert medidor.segundos < 0.05

    def test_el_medidor_cuenta_el_trabajo_real(self):
        """Un trabajo que calcula sí consume presupuesto de CPU."""
        medidor = validator.api._MedidorCPU()
        medidor.medir(sum, range(2_000_000))
        assert medidor.segundos > 0.0

    def test_el_costo_se_guarda_tambien_si_el_trabajo_falla(self):
        """Un documento corrupto consume CPU igual que uno válido."""
        medidor = validator.api._MedidorCPU()

        def _falla():
            raise ValueError("documento roto")

        with pytest.raises(ValueError):
            medidor.medir(_falla)
        assert medidor.segundos > 0.0

    def test_la_validacion_cobra_el_cpu_medido(self, monkeypatch):
        """El endpoint cobra el coste medido al cupo de CPU."""
        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_MAX", raising=False)
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=10.0)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_VALIDACION", cupo)
        assert subir_plantilla().status_code == 200
        assert cupo.deuda > 0.0


class TestCupoCpuPorEntorno:
    """El cupo de CPU se configura desde el entorno (revisión PR #71).

    M1: el modo legacy no carga la deuda del cupo de CPU.
    M2: la ventana del entorno rige también en el modo adaptativo.
    M3: el presupuesto del papeleo se puede subir o desactivar.
    """

    def test_el_modo_legacy_no_carga_la_deuda_de_cpu(self, monkeypatch):
        """Con VISTOBUENO_RATE_LIMIT_MAX la deuda de CPU no se cobra.

        Antes sí se cobraba, pero nadie fugaba esa deuda: al volver al
        modo adaptativo, el operador quedaba bloqueado sin saber por qué.
        """
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_MAX", "100")
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=10.0)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_VALIDACION", cupo)
        assert subir_plantilla().status_code == 200
        assert cupo.deuda == 0.0

    def test_la_ventana_del_entorno_aplica_al_modo_adaptativo(self, monkeypatch):
        """VISTOBUENO_RATE_LIMIT_VENTANA_SEG rige en los dos modos."""
        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_MAX", raising=False)
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_VENTANA_SEG", "30")
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=10.0)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_VALIDACION", cupo)
        assert subir_plantilla().status_code == 200
        assert cupo.ventana == 30.0

    def test_el_presupuesto_de_cpu_del_papeleo_es_configurable(self, monkeypatch):
        """El papeleo tiene su propio presupuesto, ajustable por entorno."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG", "5")
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=0.001)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_PAPELES", cupo)
        _correr_dependencia(validator.api.limitar_papeleo)
        assert cupo.presupuesto == 5.0

    def test_el_papeleo_se_puede_desactivar_con_cero(self, monkeypatch):
        """Presupuesto 0 en el papeleo = salida de emergencia."""
        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG", "0")
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=0.001)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_PAPELES", cupo)
        _correr_dependencia(validator.api.limitar_papeleo)
        assert cupo.presupuesto == 0.0
        assert cupo.adquirir()[0] is True

    def test_quitar_la_variable_devuelve_el_cupo_a_su_base(self, monkeypatch):
        """La salida de emergencia no queda pegada al quitar la variable.

        Con la variable en 0 el cupo queda desactivado; al quitarla, el
        cupo vuelve al presupuesto por defecto (revisión PR #71, N2).
        """
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=1.0)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_PAPELES", cupo)

        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG", "0")
        _correr_dependencia(validator.api.limitar_papeleo)
        assert cupo.presupuesto == 0.0

        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG")
        _correr_dependencia(validator.api.limitar_papeleo)
        assert cupo.presupuesto == 1.0

    def test_quitar_la_ventana_devuelve_la_base(self, monkeypatch):
        """La ventana acortada tampoco queda pegada."""
        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_MAX", raising=False)
        cupo = validator.api.LimitadorCPU(presupuesto_segundos=10.0, ventana_segundos=60.0)
        monkeypatch.setattr(validator.api, "_LIMITADOR_CPU_VALIDACION", cupo)

        monkeypatch.setenv("VISTOBUENO_RATE_LIMIT_VENTANA_SEG", "10")
        assert subir_plantilla().status_code == 200
        assert cupo.ventana == 10.0

        monkeypatch.delenv("VISTOBUENO_RATE_LIMIT_VENTANA_SEG")
        assert subir_plantilla().status_code == 200
        assert cupo.ventana == 60.0


# ---------------------------------------------------------------------------
# Tests: paridad API = CLI
# ---------------------------------------------------------------------------


class TestParidadAPICLI:
    """Verifica que la respuesta de la API tenga la misma información que el CLI."""

    def test_mismos_campos_que_motor(self):
        """Los campos del motor (RuleResult.to_dict) deben aparecer en la respuesta API."""
        # El motor se compara contra el MISMO YAML que carga la API (F5: DSL)
        # y el MISMO DOCX de prueba (plantilla oficial o factory).
        rules_data = load_rules(REGLAS_YAML_PATH)
        docx = str(ruta_docx_prueba())
        resultados_motor = validate_docx(docx, rules_data)
        reporte = build_report(resultados_motor)

        respuesta = subir_plantilla()
        datos_api = respuesta.json()

        # Mismos counts (los dos nuevos campos)
        assert datos_api["resumen"]["total"] == reporte["resumen"]["total"]
        assert datos_api["resumen"]["total_evaluadas"] == reporte["resumen"]["total_evaluadas"]
        assert (
            datos_api["resumen"]["reglas_no_aplicables"]
            == reporte["resumen"]["reglas_no_aplicables"]
        )
        assert datos_api["resumen"]["fallidos_error"] == reporte["resumen"]["fallidos_error"]
        assert datos_api["resumen"]["fallidos_warning"] == reporte["resumen"]["fallidos_warning"]

        # Mismos semáforo
        assert datos_api["semaforo"] == reporte["semaforo"]

        # Mismos rule_ids
        ids_motor = {r.rule_id for r in resultados_motor}
        ids_api = {r["rule_id"] for r in datos_api["resultados"]}
        assert ids_api == ids_motor

        # Mismos passed values (strict: un desfase de longitud debe fallar,
        # no truncarse silenciosamente)
        for r_motor, r_api in zip(resultados_motor, datos_api["resultados"], strict=True):
            assert r_motor.passed == r_api["paso"], f"Discrepancia en {r_motor.rule_id}"

        # Los nuevos campos de resultado
        for r_motor, r_api in zip(resultados_motor, datos_api["resultados"], strict=True):
            assert r_motor.aplicable == r_api["aplicable"], (
                f"Discrepancia de aplicable en {r_motor.rule_id}"
            )

        # Metadatos de tipo de documento (opcionales)
        metadatos_api = datos_api["metadatos"]
        assert metadatos_api["tipo_documento_declarado"] is None  # plantilla no declara
        assert (
            metadatos_api["tipo_documento_inferido"] == "tinv_cuantitativo"
        )  # infiere cuantitativo
        assert metadatos_api["tipo_documento_estado"] == "vigente"


# ---------------------------------------------------------------------------
# Tests: ficha de depósito (v1.7.0)
# ---------------------------------------------------------------------------


class TestFichaDeposito:
    """v1.7.0: la ficha de depósito SOLO materializa con semáforo verde.

    Invariante del contrato (PLAN_FICHA §3, decisión 14): un documento
    con errores bloqueantes no se deposita, y no hay nada que pre-llenar.
    Los documentos de prueba salen del factory determinista: el doc bueno
    (verde) y el doc bueno con la mutación de `papel_tamano` (regla de
    severidad error → rojo garantizado).
    """

    @staticmethod
    def _subir_cfg(cfg: dict):
        """Compila un DOCX del factory y lo sube a POST /validar."""
        ruta = Path(compilar_docx(cfg))
        with open(ruta, "rb") as f:
            return CLIENTE.post(
                "/validar",
                files={"archivo": ("tesis.docx", f, MIME_DOCX)},
            )

    @staticmethod
    def _subir_doc_bueno():
        return TestFichaDeposito._subir_cfg(configuracion_base())

    @staticmethod
    def _subir_doc_rojo():
        # papel_tamano es severidad error: mutarla garantiza semáforo rojo.
        cfg = aplicar_mutacion("papel_tamano", configuracion_base())
        return TestFichaDeposito._subir_cfg(cfg)

    def test_doc_bueno_es_verde(self):
        """Precondición del invariante: el doc bueno del factory da verde."""
        datos = self._subir_doc_bueno().json()
        assert datos["semaforo"] == "verde"

    def test_doc_mutado_es_rojo(self):
        """Precondición del invariante: la mutación de papel_tamano da rojo."""
        datos = self._subir_doc_rojo().json()
        assert datos["semaforo"] == "rojo"

    def test_ficha_presente_con_todos_los_campos_en_verde(self):
        """VERDE → ficha con los campos extraídos y manuales acordados."""
        ficha = self._subir_doc_bueno().json()["ficha_deposito"]
        assert ficha is not None

        extraidos = ficha["extraidos"]
        assert tuple(c["campo"] for c in extraidos) == CAMPOS_EXTRAIDOS_FICHA
        for c in extraidos:
            assert set(c.keys()) == {"campo", "valor", "pagina", "detectado"}
            assert isinstance(c["detectado"], bool)

        manuales = ficha["manuales"]
        assert tuple(c["campo"] for c in manuales) == CAMPOS_MANUALES_FICHA
        for c in manuales:
            assert set(c.keys()) == {"campo", "valor"}

    def test_ficha_poblada_por_el_motor(self):
        """El motor (diseño 17) entrega los valores reales: detectado=true.

        El doc bueno del factory tiene contenido conocido, así que los
        extraídos llegan completos — salvo `renati.juror`, cuya captura
        quedó como no confiable (el operador lo teclea; ver handover).
        """
        ficha = self._subir_doc_bueno().json()["ficha_deposito"]
        por_campo = {c["campo"]: c for c in ficha["extraidos"]}

        self._assert_extraido(por_campo["dc.title"], True, str)
        assert "Estrategias lúdicas" in por_campo["dc.title"]["valor"]
        self._assert_extraido(por_campo["dc.contributor.author"], True, list)
        assert por_campo["dc.contributor.author"]["valor"] == ["Ana María Pérez García"]
        self._assert_extraido(por_campo["dc.contributor.advisor"], True, str)
        self._assert_extraido(por_campo["dc.description.abstract"], True, str)
        self._assert_extraido(por_campo["dc.subject"], True, list)
        assert por_campo["dc.subject"]["valor"] == ["clave0", "clave1", "clave2"]
        self._assert_extraido(por_campo["dc.date.issued"], True, str)
        assert por_campo["dc.date.issued"]["valor"] == "2026"
        self._assert_extraido(por_campo["escuela"], True, str)
        # Resumen e índice de contenidos en inglés/índice (v1.16.0).
        self._assert_extraido(por_campo["dc.description.abstract.en"], True, str)
        assert por_campo["dc.description.abstract.en"]["valor"].startswith("abstract0")
        self._assert_extraido(por_campo["dc.subject.en"], True, list)
        assert por_campo["dc.subject.en"]["valor"] == ["keyword0", "keyword1", "keyword2"]
        self._assert_extraido(por_campo["dc.description.tableofcontents"], True, str)
        assert "\n" in por_campo["dc.description.tableofcontents"]["valor"]
        # Jurado: captura no confiable según el handover → sin dato.
        self._assert_extraido(por_campo["renati.juror"], False, type(None))

        assert por_campo["renati.advisor.orcid"]["valor"] == "0000-0002-1694-233X"

    @pytest.mark.parametrize(
        "captura, esperado",
        [
            ("https://orcid.org/000000021694233x", "0000-0002-1694-233X"),
            ("0000-0002-1694-2330", None),
            (["0000-0002-1694-233X"], None),
            (None, None),
        ],
    )
    def test_orcid_extraido_es_escalar_y_tiene_checksum(self, captura, esperado):
        ficha = validator.api._ficha_desde_reporte(
            {"ficha": {"renati.advisor.orcid": {"valor": captura, "pagina": 1, "detectado": True}}}
        )
        campo = next(c for c in ficha.extraidos if c.campo == "renati.advisor.orcid")
        assert campo.valor == esperado
        assert campo.detectado is (esperado is not None)
        assert campo.pagina == (1 if esperado else None)
        assert all(c.campo != campo.campo for c in ficha.manuales)

    @staticmethod
    def _assert_extraido(campo, detectado, tipo_valor):
        assert campo["detectado"] is detectado, campo["campo"]
        assert isinstance(campo["valor"], tipo_valor), campo["campo"]
        if detectado:
            assert campo["pagina"] is None or isinstance(campo["pagina"], int)
        if not detectado:
            assert campo["valor"] is None, campo["campo"]

    def test_ficha_vacia_cuando_el_motor_no_publica(self):
        """Despliegue sin ruleset de ficha: todos los campos en detectado=false.

        La forma del contrato es estable aunque falte la captura (un
        despliegue sin reglas_ficha.yaml sigue respondiendo la ficha
        completa, solo que sin datos).
        """
        from validator.api import CAMPOS_EXTRAIDOS_FICHA, _ficha_desde_reporte

        ficha = _ficha_desde_reporte({"ficha": {}})
        assert all(c.detectado is False for c in ficha.extraidos)
        assert tuple(c.campo for c in ficha.extraidos) == CAMPOS_EXTRAIDOS_FICHA

    def test_ficha_manuales_vacios_desde_el_servidor(self):
        """Los manuales viajan null: los llena el operador en pantalla."""
        ficha = self._subir_doc_bueno().json()["ficha_deposito"]
        assert all(c["valor"] is None for c in ficha["manuales"])

    def test_ficha_nula_en_rojo(self):
        """ROJO → ficha_deposito es null: no hay nada que pre-llenar."""
        datos = self._subir_doc_rojo().json()
        assert datos["ficha_deposito"] is None


class TestContratoFichaUtilizable:
    """Un campo con `detectado=true` debe traer un valor UTILIZABLE.

    Auditoría 2026-10-26 (AUD-25, AUD-26): el motor puede publicar
    capturas vacías o con la forma equivocada (el asesor vacío, la línea
    de ciudad en vez del año). Ese dato viaja al formulario oficial de
    DSpace, a la constancia y al registro: si no sirve, no debe viajar
    como detectado. La API lo degrada a `detectado=false, valor=null` y
    el operador lo teclea en la pantalla de ficha.
    """

    @staticmethod
    def _ficha(datos_motor: dict):
        from validator.api import _ficha_desde_reporte

        return {c.campo: c for c in _ficha_desde_reporte({"ficha": datos_motor}).extraidos}

    def test_asesor_vacio_no_viaja_como_detectado(self):
        """El caso real de AUD-25: asesor '' con detectado=true."""
        ficha = self._ficha(
            {"dc.contributor.advisor": {"valor": "", "pagina": 1, "detectado": True}}
        )
        asesor = ficha["dc.contributor.advisor"]
        assert asesor.detectado is False
        assert asesor.valor is None

    def test_autor_lista_vacia_no_viaja_como_detectado(self):
        """Una lista sin elementos no es un autor."""
        ficha = self._ficha(
            {"dc.contributor.author": {"valor": [], "pagina": 1, "detectado": True}}
        )
        assert ficha["dc.contributor.author"].detectado is False

    def test_autor_con_texto_sigue_detectado(self):
        """Un autor con texto se publica tal cual."""
        ficha = self._ficha(
            {
                "dc.contributor.author": {
                    "valor": ["Br. Apellido, Nombre"],
                    "pagina": 1,
                    "detectado": True,
                }
            }
        )
        autor = ficha["dc.contributor.author"]
        assert autor.detectado is True
        assert autor.valor == ["Br. Apellido, Nombre"]

    def test_anio_con_forma_invalida_no_viaja_como_detectado(self):
        """AUD-26: 'Trujillo - Perú' no es un año → no se publica."""
        ficha = self._ficha(
            {"dc.date.issued": {"valor": "Trujillo - Perú", "pagina": 1, "detectado": True}}
        )
        fecha = ficha["dc.date.issued"]
        assert fecha.detectado is False
        assert fecha.valor is None

    def test_anio_rojo_dentro_del_titulo_no_viaja_como_detectado(self):
        """AUD-26 real: el párrafo del título termina en ', Trujillo 2024'.

        Un chequeo de "contiene un año" dejaría pasar este texto y el
        ítem se publicaría con la fecha del título. Solo sobrevive un
        año desnudo.
        """
        ficha = self._ficha(
            {
                "dc.date.issued": {
                    "valor": "Estrategias lúdicas en primaria, Trujillo 2024",
                    "pagina": 1,
                    "detectado": True,
                }
            }
        )
        fecha = ficha["dc.date.issued"]
        assert fecha.detectado is False
        assert fecha.valor is None
        assert fecha.pagina is None

    def test_anio_valido_sigue_detectado(self):
        """Un año con forma correcta se publica (el acierto es del motor)."""
        ficha = self._ficha({"dc.date.issued": {"valor": "2026", "pagina": 1, "detectado": True}})
        assert ficha["dc.date.issued"].detectado is True
        assert ficha["dc.date.issued"].valor == "2026"

    def test_valor_con_espacios_solo_no_viaja_como_detectado(self):
        """Un texto de solo espacios no es un dato."""
        ficha = self._ficha(
            {"dc.contributor.advisor": {"valor": "   ", "pagina": 1, "detectado": True}}
        )
        assert ficha["dc.contributor.advisor"].detectado is False

    def test_invariante_en_la_respuesta_real(self):
        """En la respuesta de la API no hay detectado=true sin valor."""
        respuesta = CLIENTE.post(
            "/validar",
            files={"archivo": ("tesis.docx", open(ruta_docx_prueba(), "rb").read(), MIME_DOCX)},
        )
        assert respuesta.status_code == 200
        ficha = respuesta.json()["ficha_deposito"]
        if ficha is None:
            return  # semáforo rojo: no hay ficha
        for extraido in ficha["extraidos"]:
            if extraido["detectado"]:
                assert extraido["valor"] not in (None, "", []), extraido["campo"]
