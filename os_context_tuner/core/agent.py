import base64
import binascii
import json
import logging
import platform
import socket
import threading
import uuid
from typing import Any, Dict, Optional

import winreg

from communication.api_client import BackendAPIClient
from communication.ws_client import AgentWebSocketClient
from config.settings import DIRECTORIO_BASE, load_config, save_config
from core.context_engine import ContextEngine
from core.os_driver import Windows11Driver
from ui.ipc_client import NamedPipeIPCClient
from ui.recipes_window import abrir_ventana_recetas
from ui.tray_app import OSContextTunerTray


registrador = logging.getLogger(__name__)


def extract_user_id(token_acceso: Optional[str]) -> Optional[str]:
    if not token_acceso:
        return None

    partes = token_acceso.split(".")
    if len(partes) != 3:
        return None

    carga = partes[1]
    carga += "=" * (-len(carga) % 4)
    try:
        contenido = base64.urlsafe_b64decode(carga).decode("utf-8")
        id_usuario = json.loads(contenido).get("sub")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    return id_usuario if isinstance(id_usuario, str) and id_usuario else None


def obtener_datos_dispositivo(
    configuracion: Optional[Dict[str, Any]] = None,
    estado: str = "activo",
) -> Dict[str, Any]:
    id_guardado = (
        configuracion.get("id_dispositivo") or configuracion.get("device_id")
        if isinstance(configuracion, dict)
        else None
    )
    if id_guardado and id_guardado != "win11-local-dev":
        id_dispositivo = str(id_guardado)
    else:
        try:
            # MachineGuid identifica esta instalación de Windows sin depender de la MAC.
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
                0,
                winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
            ) as clave:
                valor, _ = winreg.QueryValueEx(clave, "MachineGuid")
            identificadorEquipo = str(valor).strip() if valor else str(uuid.getnode())
        except OSError:
            registrador.warning("No se pudo leer MachineGuid; se usará el identificador de red del equipo.", exc_info=True)
            identificadorEquipo = str(uuid.getnode())
        id_dispositivo = f"win11-{identificadorEquipo}"

    return {
        "id_dispositivo": id_dispositivo,
        "nombre_dispositivo": socket.gethostname(),
        "sistema_operativo": f"{platform.system()} {platform.release()}".strip(),
        "estado": estado,
    }


class OSContextTunerAgent:
    def __init__(self) -> None:
        self.configuracion = load_config()
        self.bloqueo_configuracion = threading.Lock()
        self.evento_detencion = threading.Event()
        self.directorio_recetas = DIRECTORIO_BASE / self.configuracion.get("recipes_dir", "config/recipes")

        self.controlador_sistema = Windows11Driver()
        self.motor_contexto = ContextEngine(directorio_recetas=self.directorio_recetas)
        self.cliente_ipc = NamedPipeIPCClient()
        self.cliente_api = BackendAPIClient(
            url_base=self.configuracion["api_base_url"],
            token_acceso=self.configuracion.get("access_token"),
        )
        self.bandeja: Optional[OSContextTunerTray] = None
        self.cliente_websocket = AgentWebSocketClient(
            url_websocket=self.configuracion["ws_url"],
            al_recibir_mensaje=self._handle_websocket_message,
        )

    def _apply_profile(self, nombre_perfil: str) -> None:
        respuesta = self.cliente_ipc.send_command(
            {"action": "apply_profile", "profile": nombre_perfil}
        )
        registrador.info("Respuesta IPC para perfil %r: %s", nombre_perfil, respuesta)
        if self.bandeja and respuesta.get("status") == "ok":
            self.bandeja.perfil_activo = nombre_perfil
            self.bandeja.estado_servicio = "Conectado"
            self.bandeja._update_visual_state(conectado=True)

    def _handle_login(self, correo: str, contrasena: str) -> Dict[str, Any]:
        respuesta = self.cliente_api.login(correo, contrasena)
        token_acceso = respuesta.get("access_token")
        if not token_acceso:
            raise ValueError("La respuesta del servidor no incluyó un access_token.")

        with self.bloqueo_configuracion:
            self.configuracion["access_token"] = token_acceso
            save_config(self.configuracion)

        if self.bandeja:
            self.bandeja.set_authenticated(True)
        self._sync_device_registration()
        registrador.info("Inicio de sesión completado.")
        return respuesta

    def _handle_register(
        self,
        id_usuario: str,
        nombre: str,
        correo: str,
        contrasena: str,
        rol: str = "standard",
    ) -> Dict[str, Any]:
        self.cliente_api.register(id_usuario, nombre, correo, contrasena, rol)
        return self._handle_login(correo, contrasena)

    def _sync_device_registration(self) -> None:
        with self.bloqueo_configuracion:
            token_acceso = self.configuracion.get("access_token")
            id_usuario = extract_user_id(token_acceso)
            if not token_acceso or not id_usuario:
                return
            datos_dispositivo = obtener_datos_dispositivo(self.configuracion, estado="activo")

        carga = {**datos_dispositivo, "id_usuario": id_usuario}
        try:
            respuesta = self.cliente_api.register_device(carga)
        except Exception:
            registrador.exception("No se pudo registrar el dispositivo en el backend.")
            return

        with self.bloqueo_configuracion:
            self.configuracion["id_dispositivo"] = datos_dispositivo["id_dispositivo"]
            self.configuracion["device_id"] = datos_dispositivo["id_dispositivo"]
            save_config(self.configuracion)
        registrador.info("Dispositivo registrado en el backend: %s", respuesta)

    def _handle_websocket_message(self, mensaje: Dict[str, Any]) -> None:
        registrador.info("Mensaje recibido por WebSocket: %s", mensaje)
        if mensaje.get("event") == "apply_profile" and mensaje.get("profile"):
            self._apply_profile(mensaje["profile"])

    def _handle_sync_requested(self) -> None:
        try:
            estado_backend = self.cliente_api.health_check()
            registrador.info("Backend disponible: %s", estado_backend)
            self._sync_device_registration()
        except Exception:
            registrador.exception("No se pudo sincronizar con el backend.")

    def _handle_open_recipes(self) -> None:
        def on_profile_applied(nombre_perfil: str) -> None:
            if self.bandeja:
                self.bandeja.perfil_activo = nombre_perfil
                self.bandeja.estado_servicio = "Conectado"
                self.bandeja._update_visual_state(conectado=True)

        def get_user_id() -> Optional[str]:
            with self.bloqueo_configuracion:
                return extract_user_id(self.configuracion.get("access_token"))

        def get_device_id() -> str:
            with self.bloqueo_configuracion:
                return str(
                    self.configuracion.get("id_dispositivo")
                    or self.configuracion.get("device_id")
                    or "win11-local-dev"
                )

        abrir_ventana_recetas(
            cliente_api=self.cliente_api,
            cliente_ipc=self.cliente_ipc,
            directorio_recetas=self.directorio_recetas,
            obtener_id_usuario=get_user_id,
            obtener_id_dispositivo=get_device_id,
            al_aplicar_perfil=on_profile_applied,
        )

    def _watch_context(self) -> None:
        ultima_receta_aplicada = None
        with self.bloqueo_configuracion:
            intervalo = max(3, int(self.configuracion.get("context_poll_interval_sec", 15)))

        while not self.evento_detencion.is_set():
            try:
                contexto = self.controlador_sistema.get_system_context()
                receta = self.motor_contexto.evaluate(contexto)
                if receta:
                    nombre = receta.get("name")
                    plan_energia = receta.get("settings", {}).get("power_plan")
                    if plan_energia and nombre != ultima_receta_aplicada:
                        registrador.info("Contexto coincide con receta %r -> %r", nombre, plan_energia)
                        self._apply_profile(plan_energia)
                        ultima_receta_aplicada = nombre
            except Exception:
                registrador.exception("Error evaluando el contexto del sistema.")
            self.evento_detencion.wait(intervalo)

    def run(self) -> None:
        self.directorio_recetas.mkdir(parents=True, exist_ok=True)
        hilo_vigilante = threading.Thread(
            target=self._watch_context,
            name="ContextWatcher",
            daemon=True,
        )
        self.cliente_websocket.start()
        hilo_vigilante.start()
        self.bandeja = OSContextTunerTray(
            cliente_ipc=self.cliente_ipc,
            al_solicitar_sincronizacion=self._handle_sync_requested,
            al_solicitar_inicio_sesion=self._handle_login,
            al_solicitar_registro=self._handle_register,
            al_solicitar_gestion_recetas=self._handle_open_recipes,
            autenticado_inicial=bool(self.configuracion.get("access_token")),
        )

        try:
            self.bandeja.run()
        finally:
            self.evento_detencion.set()
            self.cliente_websocket.stop()
            hilo_vigilante.join(timeout=3.0)
            registrador.info("Agente detenido.")
