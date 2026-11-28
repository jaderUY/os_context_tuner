import sys
from pathlib import Path
import win32event
import win32service
import win32serviceutil
import servicemanager

# Garantiza que la raíz del proyecto (os_context_tuner) esté en sys.path bajo SYSTEM / pythonservice.exe
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.os_driver import Windows11Driver
from core.context_engine import ContextEngine
from service.ipc_server import NamedPipeIPCServer

class OSContextTunerService(win32serviceutil.ServiceFramework):
    _svc_name_ = "OSContextTunerService"
    _svc_display_name_ = "OS Context Tuner Background Service"
    _svc_description_ = (
        "Servicio en segundo plano con privilegios elevados para aplicar perfiles "
        "y ajustes del sistema operativo mediante IPC seguro."
    )

    def __init__(self, args):
        super().__init__(args)
        self.stop_event = win32event.CreateEvent(None, True, False, None)
        self.os_driver = Windows11Driver()
        self.context_engine = ContextEngine(recipes_dir=PROJECT_ROOT / "config" / "recipes")
        self.ipc_server = NamedPipeIPCServer(handler=self.procesar_comando_ipc)

    def _buscar_receta(self, profile_name: str):
        """Busca una receta YAML por nombre (insensible a mayúsculas/minúsculas)."""
        objetivo = profile_name.strip().lower()
        for recipe in self.context_engine.load_recipes():
            nombre = str(recipe.get("name", "")).strip().lower()
            if nombre == objetivo:
                return recipe
        return None

    def procesar_comando_ipc(self, payload: dict) -> dict:
        """
        Punto central donde el servicio recibe órdenes desde la UI o el motor de contexto.
        """
        action = payload.get("action")

        if action == "ping":
            return {"status": "ok", "service": self._svc_name_, "message": "Servicio operativo"}

        if action == "get_context":
            try:
                ctx = self.os_driver.get_system_context()
                matched = self.context_engine.evaluate(ctx)
                return {
                    "status": "ok",
                    "context": ctx,
                    "matched_recipe": matched.get("name") if matched else None,
                }
            except Exception as exc:
                return {"status": "error", "message": str(exc)}

        if action == "apply_profile":
            profile_name = payload.get("profile") or payload.get("recipe")
            if not profile_name:
                return {"status": "error", "message": "Falta el parámetro 'profile'"}

            try:
                recipe = self._buscar_receta(str(profile_name))
                if recipe:
                    driver_result = self.os_driver.apply_recipe(recipe)
                    applied = all(
                        item.get("applied", False)
                        for item in driver_result.values()
                        if isinstance(item, dict)
                    ) if driver_result else False
                else:
                    # Si no hay receta YAML con ese nombre, se interpreta como alias/GUID de plan de energía
                    plan_str = str(profile_name)
                    ok = self.os_driver.set_power_plan(plan_str)
                    driver_result = {"power_plan": {"target": plan_str, "applied": ok}}
                    applied = ok

                return {
                    "status": "ok" if applied else "error",
                    "profile": profile_name,
                    "recipe_matched": recipe is not None,
                    "applied": applied,
                    "result": driver_result,
                }
            except Exception as exc:
                return {
                    "status": "error",
                    "profile": profile_name,
                    "applied": False,
                    "message": str(exc),
                }

        return {"status": "error", "message": f"Acción no soportada: {action}"}

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        servicemanager.LogInfoMsg(f"{self._svc_name_}: Deteniendo servicio...")
        self.ipc_server.stop()
        win32event.SetEvent(self.stop_event)

    def SvcDoRun(self):
        servicemanager.LogMsg(
            servicemanager.EVENTLOG_INFORMATION_TYPE,
            servicemanager.PYS_SERVICE_STARTED,
            (self._svc_name_, ""),
        )
        self.ipc_server.start()

        # Espera hasta que se invoque SvcStop
        win32event.WaitForSingleObject(self.stop_event, win32event.INFINITE)

        servicemanager.LogInfoMsg(f"{self._svc_name_}: Servicio detenido limpiamente.")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(OSContextTunerService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(OSContextTunerService)