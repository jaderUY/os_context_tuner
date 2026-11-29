from abc import ABC, abstractmethod
import ctypes
import subprocess
from typing import Dict, Any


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
                ("ACLineStatus", ctypes.c_byte),
                ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte),
                ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]

        estado = SYSTEM_POWER_STATUS()
        alimentacion_red = None
        porcentaje_bateria = None

        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(estado)):
            alimentacion_red = estado.ACLineStatus == 1
            if estado.BatteryLifePercent != 255:
                porcentaje_bateria = int(estado.BatteryLifePercent)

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
            return resultado.returncode == 0
        except Exception:
            return False

    def apply_recipe(self, receta: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecuta los ajustes definidos dentro de una receta."""
        resultados: Dict[str, Any] = {}
        ajustes = receta.get("settings", {})

        if "power_plan" in ajustes:
            plan_energia = ajustes["power_plan"]
            resultados["power_plan"] = {
                "target": plan_energia,
                "applied": self.set_power_plan(plan_energia),
            }

        return resultados

