import json
import threading
import time
from typing import Any, Callable, Dict, Optional

import websocket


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
            mensaje_procesado = {"raw": mensaje}
        self.al_recibir_mensaje(mensaje_procesado)

    def _handle_error(self, _conexion, error):
        if not self.evento_detencion.is_set():
            print(f"[WS] Error de conexión: {error}")

    def _handle_close(self, _conexion, codigo_cierre, mensaje_cierre):
        if not self.evento_detencion.is_set():
            print(f"[WS] Conexión cerrada ({codigo_cierre}): {mensaje_cierre}")

    def _run_loop(self):
        while not self.evento_detencion.is_set():
            self.aplicacion_websocket = websocket.WebSocketApp(
                self.url_websocket,
                on_message=self._handle_message,
                on_error=self._handle_error,
                on_close=self._handle_close,
            )
            self.aplicacion_websocket.run_forever(ping_interval=25, ping_timeout=10)

            if not self.evento_detencion.is_set():
                time.sleep(self.demora_reconexion)

    def start(self):
        if self.hilo and self.hilo.is_alive():
            return
        self.evento_detencion.clear()
        self.hilo = threading.Thread(target=self._run_loop, name="AgentWebSocketClient", daemon=True)
        self.hilo.start()

    def send_json(self, datos: Dict[str, Any]) -> bool:
        if self.aplicacion_websocket and self.aplicacion_websocket.sock and self.aplicacion_websocket.sock.connected:
            self.aplicacion_websocket.send(json.dumps(datos))
            return True
        return False

    def stop(self):
        self.evento_detencion.set()
        if self.aplicacion_websocket:
            try:
                self.aplicacion_websocket.close()
            except Exception:
                pass
        if self.hilo and self.hilo.is_alive():
            self.hilo.join(timeout=3.0)

