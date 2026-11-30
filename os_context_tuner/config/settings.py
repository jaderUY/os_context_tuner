import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional


DIRECTORIO_BASE = Path(__file__).resolve().parent.parent
RUTA_CONFIG_ANTERIOR = DIRECTORIO_BASE / "config" / "config.json"
registrador = logging.getLogger(__name__)


def get_config_path() -> Path:
    datos_app_local = os.getenv("LOCALAPPDATA")
    if datos_app_local:
        return Path(datos_app_local) / "OS Context Tuner" / "config.json"
    return Path.home() / "AppData" / "Local" / "OS Context Tuner" / "config.json"


def _default_config() -> Dict[str, Any]:
    return {
        "api_base_url": "https://oct-backend-api.onrender.com",
        "ws_url": "wss://oct-backend-api.onrender.com/ws/agent",
        "device_id": "win11-local-dev",
        "access_token": None,
        "recipes_dir": "config/recipes",
        "context_poll_interval_sec": 15,
    }


def load_config(ruta: Optional[Path] = None) -> Dict[str, Any]:
    ruta_configuracion = ruta or get_config_path()
    if ruta is None and not ruta_configuracion.exists() and RUTA_CONFIG_ANTERIOR.exists():
        ruta_configuracion = RUTA_CONFIG_ANTERIOR

    configuracion = _default_config()
    if not ruta_configuracion.exists():
        return configuracion

    try:
        with ruta_configuracion.open("r", encoding="utf-8") as archivo:
            configuracion_cargada = json.load(archivo)
    except (OSError, UnicodeError, json.JSONDecodeError):
        registrador.exception("No se pudo cargar la configuración desde %s.", ruta_configuracion)
        raise
    if not isinstance(configuracion_cargada, dict):
        registrador.error("La configuración de %s no contiene un objeto JSON.", ruta_configuracion)
        raise ValueError(f"La configuración debe ser un objeto JSON: {ruta_configuracion}")
    configuracion.update(configuracion_cargada)
    return configuracion


def save_config(configuracion: Dict[str, Any], ruta: Optional[Path] = None) -> None:
    ruta_configuracion = ruta or get_config_path()
    ruta_configuracion.parent.mkdir(parents=True, exist_ok=True)
    ruta_temporal = ruta_configuracion.with_suffix(f"{ruta_configuracion.suffix}.tmp")
    try:
        with ruta_temporal.open("w", encoding="utf-8") as archivo:
            json.dump(configuracion, archivo, indent=2, ensure_ascii=False)
        # El reemplazo evita dejar un config.json parcialmente escrito si el proceso se interrumpe.
        ruta_temporal.replace(ruta_configuracion)
    except (OSError, TypeError, ValueError):
        registrador.exception("No se pudo guardar la configuración en %s.", ruta_configuracion)
        raise
