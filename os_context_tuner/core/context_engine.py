import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
import yaml


registrador = logging.getLogger(__name__)


class ContextEngine:
    """Evalúa el contexto actual y selecciona la receta YAML aplicable."""

    def __init__(self, directorio_recetas: Path):
        self.directorio_recetas = Path(directorio_recetas)

    def load_recipes(self) -> List[Dict[str, Any]]:
        """Carga todas las recetas válidas (.yaml / .yml) desde el directorio."""
        if not self.directorio_recetas.exists():
            return []

        recetas: List[Dict[str, Any]] = []
        for rutaArchivo in sorted(self.directorio_recetas.glob("*.y*ml")):
            try:
                with rutaArchivo.open("r", encoding="utf-8") as archivo:
                    recetaYaml = yaml.safe_load(archivo) or {}
                if not isinstance(recetaYaml, dict):
                    registrador.warning("Se omite la receta %s: el documento debe ser un objeto YAML.", rutaArchivo)
                    continue
                if not isinstance(recetaYaml.get("conditions", {}), dict):
                    registrador.warning("Se omite la receta %s: 'conditions' debe ser un objeto.", rutaArchivo)
                    continue
                if not isinstance(recetaYaml.get("settings", {}), dict):
                    registrador.warning("Se omite la receta %s: 'settings' debe ser un objeto.", rutaArchivo)
                    continue
                prioridad = recetaYaml.get("priority", 0)
                if not isinstance(prioridad, (int, float)):
                    registrador.warning("Se omite la receta %s: 'priority' debe ser numérica.", rutaArchivo)
                    continue
                if recetaYaml.get("enabled", True):
                    recetaYaml.setdefault("name", rutaArchivo.stem)
                    recetas.append(recetaYaml)
            except (OSError, UnicodeError, yaml.YAMLError, ValueError):
                registrador.exception("No se pudo leer la receta %s.", rutaArchivo)

        recetas.sort(key=lambda receta: receta.get("priority", 0), reverse=True)
        return recetas

    def evaluate(self, contexto: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Devuelve la receta de mayor prioridad cuyas condiciones coincidan con el contexto."""
        if not isinstance(contexto, dict):
            registrador.error("No se pueden evaluar recetas: el contexto debe ser un objeto.")
            raise ValueError("El contexto del sistema debe ser un objeto.")
        for receta in self.load_recipes():
            condiciones = receta.get("conditions", {})
            try:
                if self._matches(condiciones, contexto):
                    return receta
            except (TypeError, ValueError):
                registrador.exception("No se pudieron evaluar las condiciones de la receta %r.", receta.get("name"))
        return None

    @staticmethod
    def _matches(condiciones: Dict[str, Any], contexto: Dict[str, Any]) -> bool:
        if not condiciones:
            return True

        if "ac_online" in condiciones and contexto.get("ac_online") != condiciones["ac_online"]:
            return False

        if "max_battery_percent" in condiciones:
            bateria = contexto.get("battery_percent")
            if bateria is None or bateria > condiciones["max_battery_percent"]:
                return False

        if "min_battery_percent" in condiciones:
            bateria = contexto.get("battery_percent")
            if bateria is None or bateria < condiciones["min_battery_percent"]:
                return False

        return True

