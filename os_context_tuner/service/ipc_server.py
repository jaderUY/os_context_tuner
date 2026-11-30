import json
import logging
import threading
from typing import Callable, Dict, Any, Optional

import pywintypes
import winerror
import win32event
import win32con
import win32file
import win32pipe
import win32process
import win32security

NOMBRE_TUBERIA = r"\\.\pipe\OSContextTunerPipe"
TAMANO_BUFFER = 65536
registrador = logging.getLogger(__name__)


def construir_security_attributes_estricto() -> win32security.SECURITY_ATTRIBUTES:
    """
    Crea una SECURITY_ATTRIBUTES con DACL estricta:
    - SYSTEM (SY): Acceso total
    - Built-in Administrators (BA): Acceso total
    - Usuarios interactivos: Lectura/Escritura
    """
    descriptor_seguridad = win32security.SECURITY_DESCRIPTOR()
    lista_control_acceso = win32security.ACL()

    sid_sistema = win32security.ConvertStringSidToSid("S-1-5-18")          # Local System
    sid_administradores = win32security.ConvertStringSidToSid("S-1-5-32-544")      # Administrators
    sid_usuarios_interactivos = win32security.ConvertStringSidToSid("S-1-5-4")

    # Permisos genéricos de lectura y escritura en pipe
    acceso_tuberia_lectura_escritura = win32con.GENERIC_READ | win32con.GENERIC_WRITE

    lista_control_acceso.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_ALL, sid_sistema)
    lista_control_acceso.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_ALL, sid_administradores)
    lista_control_acceso.AddAccessAllowedAce(
        win32security.ACL_REVISION,
        acceso_tuberia_lectura_escritura,
        sid_usuarios_interactivos,
    )

    # También permite pruebas locales cuando el servidor se ejecuta como usuario normal.
    try:
        identificador_token = win32security.OpenProcessToken(
            win32process.GetCurrentProcess(), win32security.TOKEN_QUERY
        )
        sid_usuario, _ = win32security.GetTokenInformation(identificador_token, win32security.TokenUser)
        lista_control_acceso.AddAccessAllowedAce(win32security.ACL_REVISION, acceso_tuberia_lectura_escritura, sid_usuario)
    except pywintypes.error:
        registrador.warning("No se pudo obtener el SID del usuario actual para la ACL del pipe.", exc_info=True)
        pass

    descriptor_seguridad.SetSecurityDescriptorDacl(True, lista_control_acceso, False)

    atributos_seguridad = win32security.SECURITY_ATTRIBUTES()
    atributos_seguridad.SECURITY_DESCRIPTOR = descriptor_seguridad
    atributos_seguridad.bInheritHandle = False
    return atributos_seguridad


class NamedPipeIPCServer:
    def __init__(
        self,
        nombre_tuberia: str = NOMBRE_TUBERIA,
        manejador: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    ):
        self.nombre_tuberia = nombre_tuberia
        self.manejador = manejador or self._default_handler
        self.evento_detencion = threading.Event()
        self.hilo: Optional[threading.Thread] = None

    @staticmethod
    def _default_handler(carga: Dict[str, Any]) -> Dict[str, Any]:
        accion = carga.get("action")
        if accion == "ping":
            return {"status": "ok", "message": "Servicio OS Context Tuner activo"}
        return {"status": "ignored", "message": f"Acción no reconocida: {accion}"}

    def _crear_pipe_instancia(self, atributos_seguridad: win32security.SECURITY_ATTRIBUTES):
        return win32pipe.CreateNamedPipe(
            self.nombre_tuberia,
            win32pipe.PIPE_ACCESS_DUPLEX,
            win32pipe.PIPE_TYPE_MESSAGE | win32pipe.PIPE_READMODE_MESSAGE | win32pipe.PIPE_WAIT,
            win32pipe.PIPE_UNLIMITED_INSTANCES,
            TAMANO_BUFFER,
            TAMANO_BUFFER,
            0,
            atributos_seguridad,
        )

    def _serve_loop(self):
        atributos_seguridad = construir_security_attributes_estricto()

        while not self.evento_detencion.is_set():
            controlador_tuberia = None
            try:
                controlador_tuberia = self._crear_pipe_instancia(atributos_seguridad)

                # Evento overlappeado para poder cancelar ConnectNamedPipe al detener el servicio
                evento_conexion = win32event.CreateEvent(None, True, False, None)
                operacion_superpuesta = pywintypes.OVERLAPPED()
                operacion_superpuesta.hEvent = evento_conexion

                try:
                    win32pipe.ConnectNamedPipe(controlador_tuberia, operacion_superpuesta)
                except pywintypes.error as error_win32:
                    if error_win32.winerror == winerror.ERROR_PIPE_CONNECTED:
                        pass
                    elif error_win32.winerror == winerror.ERROR_IO_PENDING:
                        while not self.evento_detencion.is_set():
                            resultado_espera = win32event.WaitForSingleObject(evento_conexion, 250)
                            if resultado_espera == win32event.WAIT_OBJECT_0:
                                break
                        if self.evento_detencion.is_set():
                            win32file.CancelIo(controlador_tuberia)
                            break
                    else:
                        raise
                finally:
                    win32file.CloseHandle(evento_conexion)

                if self.evento_detencion.is_set():
                    break

                # Leer petición del cliente
                _, datos_crudos = win32file.ReadFile(controlador_tuberia, TAMANO_BUFFER)
                if datos_crudos:
                    try:
                        datos_solicitud = json.loads(datos_crudos.decode("utf-8"))
                        if not isinstance(datos_solicitud, dict):
                            raise ValueError("La solicitud IPC debe ser un objeto JSON.")
                        datos_respuesta = self.manejador(datos_solicitud)
                    except (json.JSONDecodeError, UnicodeError):
                        registrador.warning("Se recibió JSON inválido por Named Pipe.")
                        datos_respuesta = {"status": "error", "message": "JSON inválido"}
                    except Exception as excepcion:
                        registrador.exception("Falló el procesamiento de una solicitud IPC.")
                        datos_respuesta = {"status": "error", "message": str(excepcion)}

                    respuesta_codificada = json.dumps(datos_respuesta).encode("utf-8")
                    win32file.WriteFile(controlador_tuberia, respuesta_codificada)

                win32file.FlushFileBuffers(controlador_tuberia)

            except pywintypes.error as error_win32:
                if not self.evento_detencion.is_set():
                    registrador.exception("Error Win32 en Named Pipe.")
            finally:
                if controlador_tuberia:
                    try:
                        win32pipe.DisconnectNamedPipe(controlador_tuberia)
                    except pywintypes.error:
                        registrador.debug("La instancia de Named Pipe ya estaba desconectada.", exc_info=True)
                    try:
                        win32file.CloseHandle(controlador_tuberia)
                    except pywintypes.error:
                        registrador.exception("No se pudo cerrar el handle de Named Pipe.")

    def start(self):
        if self.hilo and self.hilo.is_alive():
            return
        self.evento_detencion.clear()
        self.hilo = threading.Thread(target=self._serve_loop, name="NamedPipeIPCServer", daemon=True)
        self.hilo.start()

    def stop(self):
        self.evento_detencion.set()
        if self.hilo and self.hilo.is_alive():
            self.hilo.join(timeout=3.0)

