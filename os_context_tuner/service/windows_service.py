import logging
import sys
from pathlib import Path
import win32event
import win32service
import win32serviceutil
import servicemanager

# Garantiza que la raíz del proyecto (os_context_tuner) esté en sys.path bajo SYSTEM / pythonservice.exe
DIRECTORIO_PROYECTO = Path(__file__).resolve().parent.parent
if str(DIRECTORIO_PROYECTO) not in sys.path:
    sys.path.insert(0, str(DIRECTORIO_PROYECTO))

from core.os_driver import Windows11Driver
from core.context_engine import ContextEngine
from service.ipc_server import NamedPipeIPCServer

registrador = logging.getLogger(__name__)


class OSContextTunerService(win32serviceutil.ServiceFramework):
    _svc_name_ = "OSContextTunerService"
    _svc_display_name_ = "OS Context Tuner Background Service"
    _svc_description_ = (
        "Servicio en segundo plano con privilegios elevados para aplicar perfiles "
        "y ajustes del sistema operativo mediante IPC seguro."
    )

    def __init__(self, argumentos):
        super().__init__(argumentos)
        self.evento_detencion = win32event.CreateEvent(None, True, False, None)
        self.controlador_sistema = Windows11Driver()
        self.motor_contexto = ContextEngine(directorio_recetas=DIRECTORIO_PROYECTO / "config" / "recipes")
        self.servidor_ipc = NamedPipeIPCServer(manejador=self.procesar_comando_ipc)

    def _buscar_receta(self, nombre_perfil: str):
        """Busca una receta YAML por nombre (insensible a mayúsculas/minúsculas)."""
        objetivo = nombre_perfil.strip().lower()
        for receta in self.motor_contexto.load_recipes():
            nombre = str(receta.get("name", "")).strip().lower()
            if nombre == objetivo:
                return receta
        return None

    def procesar_comando_ipc(self, carga: dict) -> dict:
        """
        Punto central donde el servicio recibe órdenes desde la UI o el motor de contexto.
        """
        accion = carga.get("action")

        if accion == "ping":
            return {"status": "ok", "service": self._svc_name_, "message": "Servicio operativo"}

        if accion == "get_context":
            try:
                contexto = self.controlador_sistema.get_system_context()
                coincidencia = self.motor_contexto.evaluate(contexto)
                return {
                    "status": "ok",
                    "context": contexto,
                    "matched_recipe": coincidencia.get("name") if coincidencia else None,
                }
            except Exception as excepcion:
                registrador.exception("No se pudo obtener el contexto del sistema.")
                return {"status": "error", "message": str(excepcion)}

        if accion == "apply_profile":
            nombre_perfil = carga.get("profile") or carga.get("recipe")
            if not nombre_perfil:
                return {"status": "error", "message": "Falta el parámetro 'profile'"}

            try:
                receta = self._buscar_receta(str(nombre_perfil))
                if receta:
                    resultado_controlador = self.controlador_sistema.apply_recipe(receta)
                    aplicado = all(
                        elemento.get("applied", False)
                        for elemento in resultado_controlador.values()
                        if isinstance(elemento, dict)
                    ) if resultado_controlador else False
                else:
                    # Si no hay receta YAML con ese nombre, se interpreta como alias/GUID de plan de energía
                    texto_plan = str(nombre_perfil)
                    correcto = self.controlador_sistema.set_power_plan(texto_plan)
                    resultado_controlador = {"power_plan": {"target": texto_plan, "applied": correcto}}
                    aplicado = correcto

                return {
                    "status": "ok" if aplicado else "error",
                    "profile": nombre_perfil,
                    "recipe_matched": receta is not None,
                    "applied": aplicado,
                    "result": resultado_controlador,
                }
            except Exception as excepcion:
                registrador.exception("No se pudo aplicar el perfil %r.", nombre_perfil)
                return {
                    "status": "error",
                    "profile": nombre_perfil,
                    "applied": False,
                    "message": str(excepcion),
                }

        return {"status": "error", "message": f"Acción no soportada: {accion}"}

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        servicemanager.LogInfoMsg(f"{self._svc_name_}: Deteniendo servicio...")
        self.servidor_ipc.stop()
        win32event.SetEvent(self.evento_detencion)

    def SvcDoRun(self):
        servicemanager.LogMsg(
            servicemanager.EVENTLOG_INFORMATION_TYPE,
            servicemanager.PYS_SERVICE_STARTED,
            (self._svc_name_, "")
        )
        self.servidor_ipc.start()

        # Espera hasta que se invoque SvcStop
        win32event.WaitForSingleObject(self.evento_detencion, win32event.INFINITE)

        servicemanager.LogInfoMsg(f"{self._svc_name_}: Servicio detenido limpiamente.")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(OSContextTunerService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(OSContextTunerService)