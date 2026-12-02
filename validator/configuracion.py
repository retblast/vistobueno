"""Configuración local del operador con precedencia del entorno."""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml import etree

from .buzon import TTL_AUTORRELLENO_POR_DEFECTO, TTL_TRAMITE_POR_DEFECTO
from .constancia import modelo_b_completo

RECURSOS = Path(__file__).resolve().parent.parent / "recursos"
CONFIG_FILE = RECURSOS / "configuracion.local.json"
MODELO_SUBIDO = RECURSOS / "modelo-b-local.docx"
MODELO_OFICIAL = RECURSOS / "TESIS DIGITAL MODELO B-2026.docx"
FIRMA = "VISTOBUENO_FIRMA"
MODELO = "VISTOBUENO_PLANTILLA_CONSTANCIA"
TTL_AUTORRELLENO = "VISTOBUENO_TTL_AUTORRELLENO_SEG"
TTL_TRAMITE = "VISTOBUENO_TTL_TRAMITE_SEG"
_LOCK = RLock()


@dataclass(frozen=True)
class Campo:
    nombre: str
    etiqueta: str
    grupo: str
    tipo: str = "texto"
    modo: str = "local"


CAMPOS = (
    Campo(FIRMA, "Nombre para la columna FIRMA", "Constancia y registro"),
    Campo(MODELO, "Ruta de Modelo B en el equipo", "Constancia y registro"),
    Campo("VISTOBUENO_NOTIFICACIONES", "Enviar observaciones por correo", "Correo", "opcion"),
    Campo("VISTOBUENO_SMTP_HOST", "Servidor de correo", "Correo"),
    Campo("VISTOBUENO_SMTP_PORT", "Puerto SMTP", "Correo", "puerto"),
    Campo("VISTOBUENO_SMTP_USER", "Usuario SMTP", "Correo", "secreto"),
    Campo("VISTOBUENO_SMTP_PASSWORD", "Contraseña SMTP", "Correo", "secreto"),
    Campo("VISTOBUENO_SMTP_STARTTLS", "Usar STARTTLS", "Correo", "opcion"),
    Campo("VISTOBUENO_CORREO_REMITENTE", "Correo remitente", "Correo"),
    Campo("OLLAMA_URL", "Dirección de Ollama", "Asistente de IA", "url"),
    Campo("OLLAMA_MODEL", "Modelo de Ollama", "Asistente de IA"),
    Campo("OLLAMA_TIMEOUT", "Tiempo máximo de respuesta (segundos)", "Asistente de IA", "positivo"),
    Campo(
        "VISTOBUENO_RATE_LIMIT_CPU_SEG",
        "Cupo de CPU para validación (segundos)",
        "Límites",
        "numero",
    ),
    Campo(
        "VISTOBUENO_RATE_LIMIT_PAPELES_CPU_SEG",
        "Cupo de CPU para papeleo (segundos)",
        "Límites",
        "numero",
    ),
    Campo(
        "VISTOBUENO_RATE_LIMIT_VENTANA_SEG", "Ventana del cupo (segundos)", "Límites", "positivo"
    ),
    Campo(
        "VISTOBUENO_RATE_LIMIT_MAX",
        "Máximo de peticiones por IP (modo alternativo)",
        "Límites",
        "entero",
    ),
    Campo(
        "VISTOBUENO_TTL_AUTORRELLENO_SEG",
        "Vigencia del autorrelleno (segundos)",
        "Trámite",
        "positivo",
        "reinicio",
    ),
    Campo(
        "VISTOBUENO_TTL_TRAMITE_SEG",
        "Vigencia del trámite (segundos)",
        "Trámite",
        "positivo",
        "reinicio",
    ),
    Campo("VISTOBUENO_HOST", "Dirección de escucha", "Red y desarrollo", modo="entorno"),
    Campo("VISTOBUENO_HOSTS", "Hosts permitidos", "Red y desarrollo", modo="entorno"),
    Campo(
        "VISTOBUENO_API_TOKEN", "Token para acceso remoto", "Red y desarrollo", "secreto", "entorno"
    ),
    Campo(
        "VITE_API_URL", "Dirección de la API en el frontend", "Red y desarrollo", modo="compilacion"
    ),
    Campo(
        "VITE_API_TOKEN",
        "Token incluido en el frontend",
        "Red y desarrollo",
        "secreto",
        "compilacion",
    ),
    Campo("VISTOBUENO_API_URL", "Destino del proxy de Vite", "Red y desarrollo", modo="entorno"),
    Campo(
        "VISTOBUENO_API_PUERTO", "Puerto de la API para ensayos", "Red y desarrollo", modo="entorno"
    ),
    Campo(
        "VISTOBUENO_FRONTEND_PUERTO",
        "Puerto del frontend para ensayos",
        "Red y desarrollo",
        modo="entorno",
    ),
    Campo(
        "VISTOBUENO_MOCK_PUERTO", "Puerto de DSpace simulado", "Red y desarrollo", modo="entorno"
    ),
    Campo("VITE_DEV_OPEN", "Abrir navegador en desarrollo", "Red y desarrollo", modo="entorno"),
    Campo("VISTOBUENO_DSPACE", "Habilitar depósito REST", "DSpace REST retirado", modo="retirado"),
    Campo(
        "VISTOBUENO_DSPACE_URL",
        "Dirección del repositorio",
        "DSpace REST retirado",
        modo="retirado",
    ),
    Campo(
        "VISTOBUENO_DSPACE_USER",
        "Usuario del repositorio",
        "DSpace REST retirado",
        "secreto",
        "retirado",
    ),
    Campo(
        "VISTOBUENO_DSPACE_PASSWORD",
        "Contraseña del repositorio",
        "DSpace REST retirado",
        "secreto",
        "retirado",
    ),
    Campo("VISTOBUENO_DSPACE_COLECCION", "Colección", "DSpace REST retirado", modo="retirado"),
    Campo("VISTOBUENO_DSPACE_SECCION", "Sección", "DSpace REST retirado", modo="retirado"),
    Campo(
        "VISTOBUENO_DSPACE_TIMEOUT",
        "Tiempo máximo de espera",
        "DSpace REST retirado",
        modo="retirado",
    ),
)
_EDITABLE = {campo.nombre: campo for campo in CAMPOS if campo.modo in {"local", "reinicio"}}


class ConfiguracionInvalida(ValueError):
    """El archivo local no contiene ajustes legibles."""


def _leer() -> dict[str, str]:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError, RecursionError:
        raise ConfiguracionInvalida("El archivo local de configuración está dañado.") from None
    if not isinstance(data, dict) or any(
        name not in _EDITABLE or not isinstance(value, str) for name, value in data.items()
    ):
        raise ConfiguracionInvalida("El archivo local de configuración está dañado.")
    return data


def recuperar() -> None:
    """Respalda el archivo dañado y restaura los ajustes locales."""
    with _LOCK:
        try:
            _leer()
        except ConfiguracionInvalida:
            pass
        else:
            return

        with CONFIG_FILE.open("rb") as original:
            copia = tempfile.NamedTemporaryFile(
                dir=CONFIG_FILE.parent, prefix="configuracion.danada.", suffix=".json", delete=False
            )
            respaldo = Path(copia.name)
            try:
                with copia:
                    shutil.copyfileobj(original, copia)
            except OSError:
                respaldo.unlink(missing_ok=True)
                raise

        ajustes = {}
        if modelo_valido(MODELO_SUBIDO):
            ajustes[MODELO] = str(MODELO_SUBIDO)
        _guardar_archivo(CONFIG_FILE, json.dumps(ajustes).encode("utf-8"))


def _externo(nombre: str) -> bool:
    if nombre == FIRMA:
        return bool(os.environ.get(nombre, "").strip())
    return nombre in os.environ


def _bloqueado(nombre: str) -> bool:
    # Las credenciales del entorno solo pueden salir hacia el transporte
    # que configuró el administrador.
    transporte = {"VISTOBUENO_SMTP_HOST", "VISTOBUENO_SMTP_PORT", "VISTOBUENO_SMTP_STARTTLS"}
    credenciales = ("VISTOBUENO_SMTP_USER", "VISTOBUENO_SMTP_PASSWORD")
    return _externo(nombre) or (
        nombre in transporte and any(os.environ.get(clave) for clave in credenciales)
    )


def valores() -> dict[str, str]:
    """Una lectura coherente para servicios que necesitan varios ajustes."""
    try:
        config = _leer()
    except OSError, ValueError:
        config = {}
    for nombre in _EDITABLE:
        if _externo(nombre):
            config[nombre] = os.environ[nombre]
        elif _bloqueado(nombre):
            config.pop(nombre, None)
    return config


def valor(nombre: str, defecto: str = "") -> str:
    if _externo(nombre):
        return os.environ[nombre]
    try:
        return _leer().get(nombre, defecto)
    except OSError, ValueError:
        return defecto


def firma_heredada() -> str:
    try:
        with (RECURSOS / "firma.txt").open(encoding="utf-8-sig") as file:
            return next((line.strip() for line in file if line.strip()), "")
    except OSError, UnicodeError:
        return ""


def firma() -> str:
    return valor(FIRMA, firma_heredada() if not _externo(FIRMA) else "").strip()


def ruta_modelo() -> Path:
    return Path(valor(MODELO, str(MODELO_OFICIAL)))


def _normalizar(campo: Campo, value: str) -> str:
    value = value if campo.tipo == "secreto" else value.strip()
    if not value.strip() or len(value) > 2048 or any(c in value for c in "\r\n\x00"):
        raise ValueError(f"{campo.etiqueta}. Escriba un valor de una sola línea.")
    if campo.tipo == "opcion" and value not in {"true", "false"}:
        raise ValueError(f"{campo.etiqueta}. Seleccione Sí o No.")
    if campo.tipo in {"puerto", "entero", "numero", "positivo"}:
        try:
            numero = float(value) if campo.tipo in {"numero", "positivo"} else int(value)
        except ValueError:
            numero = -1
        if (
            not math.isfinite(numero)
            or not 0 <= numero <= 1_000_000_000
            or (campo.tipo == "puerto" and not 1 <= numero <= 65535)
            or (campo.tipo == "positivo" and numero <= 0)
        ):
            raise ValueError(f"{campo.etiqueta}. Escriba un número dentro del rango permitido.")
    if campo.tipo == "url":
        try:
            url = urlsplit(value)
            if (
                url.scheme in {"http", "https"}
                and url.hostname
                and not any(c.isspace() for c in url.netloc)
                and not url.netloc.endswith(":")
                and (url.port is None or url.port > 0)
                and url.username is None
                and not (url.query or url.fragment)
            ):
                return value
        except ValueError:
            pass
        raise ValueError(
            f"{campo.etiqueta}. Use una dirección HTTP o HTTPS con un puerto válido y sin credenciales."
        )
    if campo.nombre == MODELO and not modelo_valido(Path(value)):
        raise ValueError("La ruta debe apuntar a la copia oficial del Modelo B.")
    return value


def _guardar_archivo(destino: Path, contenido: bytes) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destino.parent, delete=False) as file:
        temporal = Path(file.name)
        try:
            file.write(contenido)
            file.close()
            temporal.replace(destino)
        finally:
            temporal.unlink(missing_ok=True)


def duracion_positiva(raw: str) -> float | None:
    try:
        numero = float(raw)
    except ValueError:
        return None
    return numero if math.isfinite(numero) and numero > 0 else None


def _vigencias(config: dict[str, str]) -> tuple[float, float]:
    relleno = duracion_positiva(os.environ.get(TTL_AUTORRELLENO, config.get(TTL_AUTORRELLENO, "")))
    tramite = duracion_positiva(os.environ.get(TTL_TRAMITE, config.get(TTL_TRAMITE, "")))
    return relleno or TTL_AUTORRELLENO_POR_DEFECTO, tramite or TTL_TRAMITE_POR_DEFECTO


def _validar_vigencias(config: dict[str, str]) -> None:
    relleno, tramite = _vigencias(config)
    if tramite < relleno:
        raise ValueError("La vigencia del trámite debe ser igual o mayor que la del autorrelleno.")


def guardar(cambios: dict[str, str | None]) -> None:
    with _LOCK:
        config = _leer()
        for nombre, value in cambios.items():
            if nombre not in _EDITABLE or _bloqueado(nombre):
                raise ValueError("Incluyó una opción que no se puede cambiar desde esta pantalla.")
            if value is None:
                config.pop(nombre, None)
            else:
                config[nombre] = _normalizar(_EDITABLE[nombre], value)
        if TTL_AUTORRELLENO in cambios or TTL_TRAMITE in cambios:
            _validar_vigencias(config)
        _guardar_archivo(CONFIG_FILE, json.dumps(config, ensure_ascii=False).encode("utf-8"))


def modelo_valido(path: Path) -> bool:
    """Comprueba campos de Modelo B sin extraer partes a disco."""
    try:
        if not path.is_file():
            return False
        with ZipFile(path) as package:
            partes = package.infolist()
            if len(partes) > 1000 or sum(parte.file_size for parte in partes) > 64 * 1024 * 1024:
                return False
            if any(parte.filename.lower().endswith("vbaproject.bin") for parte in partes):
                return False
        return modelo_b_completo(Document(str(path)))
    except (
        OSError,
        ValueError,
        BadZipFile,
        KeyError,
        RuntimeError,
        PackageNotFoundError,
        etree.XMLSyntaxError,
    ):
        return False


def guardar_modelo(path: Path) -> None:
    with _LOCK:
        if MODELO in os.environ:
            raise ValueError("Modelo B está configurado por el administrador.")
        if not modelo_valido(path):
            raise ValueError(
                "Seleccione el Modelo B oficial con todos sus campos de correspondencia."
            )
        config = _leer()
        _guardar_archivo(MODELO_SUBIDO, path.read_bytes())
        if config.get(MODELO) != str(MODELO_SUBIDO):
            guardar({MODELO: str(MODELO_SUBIDO)})


def estado(autorrelleno_activo: float, tramite_activo: float) -> dict:
    try:
        config = _leer()
        requiere_recuperacion = False
    except ConfiguracionInvalida:
        config = {}
        requiere_recuperacion = True
    campos = []
    for campo in CAMPOS:
        externo = _externo(campo.nombre)
        efectivo = os.environ[campo.nombre] if externo else config.get(campo.nombre, "")
        if campo.nombre == FIRMA and not externo and campo.nombre not in config:
            efectivo = firma_heredada()
        campos.append(
            {
                "nombre": campo.nombre,
                "etiqueta": campo.etiqueta,
                "grupo": campo.grupo,
                "tipo": campo.tipo,
                "modo": campo.modo,
                "externo": _bloqueado(campo.nombre),
                "guardado": campo.nombre in config,
                "configurado": bool(efectivo),
                "valor": efectivo
                if campo.tipo != "secreto"
                and not _bloqueado(campo.nombre)
                and campo.nombre in _EDITABLE
                else "",
            }
        )
    autorrelleno, tramite = _vigencias(config)
    return {
        "campos": campos,
        "reinicio_pendiente": (autorrelleno, max(autorrelleno, tramite))
        != (autorrelleno_activo, tramite_activo),
        "vigencias_activas": {
            "autorrelleno_seg": autorrelleno_activo,
            "tramite_seg": tramite_activo,
        },
        "requiere_recuperacion": requiere_recuperacion,
        "firma_lista": bool(firma()),
        "modelo_listo": modelo_valido(ruta_modelo()),
    }
