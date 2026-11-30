from abc import ABC, abstractmethod
import ctypes
import logging
import subprocess
from typing import Dict, Any


registrador = logging.getLogger(__name__)


class BaseOSDriver(ABC):
    """Interfaz abstracta para aislar la lógica específica de cada sistema operativo."""

    @abstractmethod
    def get_system_context(self) -> Dict[str, Any]:
        """Obtiene métricas/estado actual del sistema relevante para el contexto."""

    @abstractmethod
    def set_power_plan(self, identificador_plan: str) -> bool:
        """Activa un plan de energía específico en el sistema."""

    @abstractmethod
    def apply_recipe(self, receta: Dict[str, Any]) -> Dict[str, Any]:
        """Aplica un diccionario de configuración proveniente de una receta YAML."""


class Windows11Driver(BaseOSDriver):
    """Implementación concreta del driver para Windows 11."""

    # GUIDs estándar de planes de energía en Windows
    PLANES_ENERGIA = {
        "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
        "high_performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
        "power_saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
    }

    def get_system_context(self) -> Dict[str, Any]:
        """Consulta estado básico de energía (AC/batería y porcentaje) vía Win32 API."""
        class SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_ubyte),
                ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]

        estado = SYSTEM_POWER_STATUS()
        alimentacion_red = None
        porcentaje_bateria = None

        try:
            pudo_consultar = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(estado))
        except Exception:
            registrador.exception("Falló la llamada Win32 GetSystemPowerStatus.")
            raise

        if pudo_consultar:
            alimentacion_red = estado.ACLineStatus == 1
            # Windows usa 255 cuando no puede determinar el nivel de batería.
            if estado.BatteryLifePercent != 255:
                porcentaje_bateria = int(estado.BatteryLifePercent)
        else:
            registrador.warning("GetSystemPowerStatus no pudo consultar el estado de energía.")

        return {
            "os": "windows_11",
            "ac_online": alimentacion_red,
            "battery_percent": porcentaje_bateria,
        }

    def set_power_plan(self, identificador_o_alias_plan: str) -> bool:
        """Cambia el plan de energía activo usando powercfg."""
        identificador_plan = self.PLANES_ENERGIA.get(identificador_o_alias_plan.lower(), identificador_o_alias_plan)
        try:
            resultado = subprocess.run(
                ["powercfg", "/setactive", identificador_plan],
                capture_output=True,
                text=True,
                check=False,
            )
            if resultado.returncode != 0:
                registrador.warning(
                    "powercfg no pudo activar el plan %r (código %s): %s",
                    identificador_plan,
                    resultado.returncode,
                    (resultado.stderr or resultado.stdout or "").strip(),
                )
            return resultado.returncode == 0
        except Exception:
            registrador.exception("No se pudo activar el plan de energía %r.", identificador_plan)
            return False

    def apply_recipe(self, receta: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecuta los ajustes definidos dentro de una receta."""
        if not isinstance(receta, dict):
            registrador.error("No se puede aplicar una receta que no sea un objeto.")
            raise ValueError("La receta debe ser un objeto.")
        resultados: Dict[str, Any] = {}
        ajustes = receta.get("settings", {})
        if not isinstance(ajustes, dict):
            registrador.error("No se puede aplicar la receta: 'settings' debe ser un objeto.")
            raise ValueError("La sección 'settings' de la receta debe ser un objeto.")

        if "power_plan" in ajustes:
            plan_energia = ajustes["power_plan"]
            if not isinstance(plan_energia, str):
                registrador.error("No se puede aplicar la receta: 'power_plan' debe ser texto.")
                raise ValueError("El plan de energía debe ser texto.")
            resultados["power_plan"] = {
                "target": plan_energia,
                "applied": self.set_power_plan(plan_energia),
            }

        return resultados

