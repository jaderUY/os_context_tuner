import json
import logging
import time
from typing import Any, Dict

import pywintypes
import win32con
import win32file
import win32pipe
import winerror

NOMBRE_TUBERIA = r"\\.\pipe\OSContextTunerPipe"
TAMANO_BUFFER = 65536
registrador = logging.getLogger(__name__)


class NamedPipeIPCClient:
    """Cliente IPC ligero que envía comandos JSON al servicio elevado via Named Pipe."""

    def __init__(self, nombre_tuberia: str = NOMBRE_TUBERIA, tiempo_espera_ms: int = 3000):
        self.nombre_tuberia = nombre_tuberia
        self.tiempo_espera_ms = tiempo_espera_ms

    def send_command(self, carga: Dict[str, Any]) -> Dict[str, Any]:
        try:
            limite_tiempo = time.monotonic() + self.tiempo_espera_ms / 1000
            while True:
                tiempo_restante = limite_tiempo - time.monotonic()
                try:
                    win32pipe.WaitNamedPipe(
                        self.nombre_tuberia, max(1, int(tiempo_restante * 1000))
                    )
                    break
                except pywintypes.error as excepcion:
                    tiempo_reintento = limite_tiempo - time.monotonic()
                    if excepcion.winerror != winerror.ERROR_FILE_NOT_FOUND or tiempo_reintento <= 0:
                        raise
                    # El servicio puede tardar un instante en crear la primera instancia del pipe.
                    time.sleep(min(0.05, tiempo_reintento))

            controlador_tuberia = win32file.CreateFile(
                self.nombre_tuberia,
                win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                0,
                None,
                win32file.OPEN_EXISTING,
                0,
                None,
            )
            try:
                win32pipe.SetNamedPipeHandleState(
                    controlador_tuberia, win32pipe.PIPE_READMODE_MESSAGE, None, None
                )
                solicitud_codificada = json.dumps(carga).encode("utf-8")
                win32file.WriteFile(controlador_tuberia, solicitud_codificada)
                _, respuesta_cruda = win32file.ReadFile(controlador_tuberia, TAMANO_BUFFER)
                respuesta = json.loads(respuesta_cruda.decode("utf-8"))
                if not isinstance(respuesta, dict):
                    raise ValueError("La respuesta IPC debe ser un objeto JSON.")
                return respuesta
            finally:
                win32file.CloseHandle(controlador_tuberia)

        except pywintypes.error as excepcion:
            registrador.warning("Error Win32 al comunicarse por IPC (WinError %s).", excepcion.winerror)
            return {
                "status": "error",
                "message": f"No se pudo comunicar con el servicio IPC (WinError {excepcion.winerror})",
            }
        except Exception as excepcion:
            registrador.exception("No se pudo completar el comando IPC.")
            return {"status": "error", "message": str(excepcion)}

