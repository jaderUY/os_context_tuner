import json
import logging
import threading
from typing import Any, Callable, Dict, Optional

import websocket


registrador = logging.getLogger(__name__)


class AgentWebSocketClient:
    """Cliente WebSocket resiliente con reconexión automática para eventos en tiempo real."""

    def __init__(
        self,
        url_websocket: str = "ws://127.0.0.1:8000/ws/agent",
        al_recibir_mensaje: Optional[Callable[[Dict[str, Any]], None]] = None,
        demora_reconexion: float = 5.0,
    ):
        self.url_websocket = url_websocket
        self.al_recibir_mensaje = al_recibir_mensaje
        self.demora_reconexion = demora_reconexion

        self.evento_detencion = threading.Event()
        self.hilo: Optional[threading.Thread] = None
        self.aplicacion_websocket: Optional[websocket.WebSocketApp] = None

    def _handle_message(self, _conexion, mensaje: str):
        if not self.al_recibir_mensaje:
            return
        try:
            mensaje_procesado = json.loads(mensaje)
        except json.JSONDecodeError:
            registrador.warning("El WebSocket recibió un mensaje que no es JSON válido.")
            mensaje_procesado = {"raw": mensaje}
        if not isinstance(mensaje_procesado, dict):
            registrador.warning("El WebSocket recibió un JSON que no es un objeto.")
            mensaje_procesado = {"raw": mensaje}
        try:
            self.al_recibir_mensaje(mensaje_procesado)
        except Exception:
            registrador.exception("Falló el callback al procesar un mensaje WebSocket.")

    def _handle_error(self, _conexion, error):
        if not self.evento_detencion.is_set():
            registrador.warning("Error de conexión WebSocket: %s", error)

    def _handle_close(self, _conexion, codigo_cierre, mensaje_cierre):
        if not self.evento_detencion.is_set():
            registrador.info("Conexión WebSocket cerrada (%s): %s", codigo_cierre, mensaje_cierre)

    def _run_loop(self):
        while not self.evento_detencion.is_set():
            self.aplicacion_websocket = websocket.WebSocketApp(
                self.url_websocket,
                on_message=self._handle_message,
                on_error=self._handle_error,
                on_close=self._handle_close,
            )
            try:
                self.aplicacion_websocket.run_forever(ping_interval=25, ping_timeout=10)
            except Exception:
                registrador.exception("Falló el ciclo de conexión WebSocket.")

            if not self.evento_detencion.is_set():
                self.evento_detencion.wait(self.demora_reconexion)

    def start(self):
        if self.hilo and self.hilo.is_alive():
            return
        self.evento_detencion.clear()
        self.hilo = threading.Thread(target=self._run_loop, name="AgentWebSocketClient", daemon=True)
        self.hilo.start()

    def send_json(self, datos: Dict[str, Any]) -> bool:
        if self.aplicacion_websocket and self.aplicacion_websocket.sock and self.aplicacion_websocket.sock.connected:
            try:
                self.aplicacion_websocket.send(json.dumps(datos))
            except Exception:
                registrador.exception("No se pudo enviar el mensaje por WebSocket.")
                raise
            return True
        return False

    def stop(self):
        self.evento_detencion.set()
        if self.aplicacion_websocket:
            try:
                self.aplicacion_websocket.close()
            except Exception:
                registrador.exception("Error al cerrar la conexión WebSocket.")
        if self.hilo and self.hilo.is_alive():
            self.hilo.join(timeout=3.0)

