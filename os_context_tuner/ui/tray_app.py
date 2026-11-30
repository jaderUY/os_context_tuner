import logging
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable, Optional

from PIL import Image, ImageDraw
import pystray

from ui.ipc_client import NamedPipeIPCClient


registrador = logging.getLogger(__name__)


def abrir_ventana_login(al_enviar: Callable[[str, str], Any]) -> None:
    """Compatibility wrapper for callers that only need the login flow."""
    abrir_ventana_auth(al_enviar)


def abrir_ventana_auth(
    al_iniciar_sesion: Callable[[str, str], Any],
    al_registrar: Optional[Callable[[str, str, str, str, str], Any]] = None,
) -> None:
    """Abre una ventana con pestañas de Iniciar sesión y Registrarse."""

    def _ejecutar_interfaz() -> None:
        ventana = tk.Tk()
        ventana.title("OS Context Tuner - Cuenta")
        ventana.geometry("390x300")
        ventana.resizable(False, False)

        pestanas = ttk.Notebook(ventana)
        pestanas.pack(fill="both", expand=True, padx=12, pady=12)

        pestana_inicio_sesion = ttk.Frame(pestanas)
        pestanas.add(pestana_inicio_sesion, text="Iniciar sesión")

        tk.Label(pestana_inicio_sesion, text="Correo electrónico:").pack(anchor="w", padx=12, pady=(12, 2))
        entrada_correo_inicio = tk.Entry(pestana_inicio_sesion, width=42)
        entrada_correo_inicio.pack(padx=12)

        tk.Label(pestana_inicio_sesion, text="Contraseña:").pack(anchor="w", padx=12, pady=(10, 2))
        entrada_contrasena_inicio = tk.Entry(pestana_inicio_sesion, width=42, show="*")
        entrada_contrasena_inicio.pack(padx=12)

        def _iniciar_sesion() -> None:
            correo = entrada_correo_inicio.get().strip()
            contrasena = entrada_contrasena_inicio.get()
            if not correo or not contrasena:
                messagebox.showwarning("Campos requeridos", "Ingresa correo y contraseña.")
                return
            try:
                al_iniciar_sesion(correo, contrasena)
                messagebox.showinfo("Sesión", "Inicio de sesión completado.")
                ventana.destroy()
            except Exception as excepcion:
                messagebox.showerror("Error de login", str(excepcion))

        entrada_contrasena_inicio.bind("<Return>", lambda _evento: _iniciar_sesion())
        tk.Button(pestana_inicio_sesion, text="Iniciar sesión", command=_iniciar_sesion).pack(pady=16)

        pestana_registro = ttk.Frame(pestanas)
        pestanas.add(pestana_registro, text="Registrarse")

        tk.Label(pestana_registro, text="ID de usuario:").pack(anchor="w", padx=12, pady=(8, 2))
        entrada_id_registro = tk.Entry(pestana_registro, width=42)
        entrada_id_registro.pack(padx=12)

        tk.Label(pestana_registro, text="Nombre:").pack(anchor="w", padx=12, pady=(6, 2))
        entrada_nombre_registro = tk.Entry(pestana_registro, width=42)
        entrada_nombre_registro.pack(padx=12)

        tk.Label(pestana_registro, text="Correo electrónico:").pack(anchor="w", padx=12, pady=(6, 2))
        entrada_correo_registro = tk.Entry(pestana_registro, width=42)
        entrada_correo_registro.pack(padx=12)

        tk.Label(pestana_registro, text="Contraseña:").pack(anchor="w", padx=12, pady=(6, 2))
        entrada_contrasena_registro = tk.Entry(pestana_registro, width=42, show="*")
        entrada_contrasena_registro.pack(padx=12)

        def _registrar_usuario() -> None:
            if not al_registrar:
                messagebox.showinfo("Registro", "Flujo de registro no configurado.")
                return
            id_usuario = entrada_id_registro.get().strip()
            nombre = entrada_nombre_registro.get().strip()
            correo = entrada_correo_registro.get().strip()
            contrasena = entrada_contrasena_registro.get()
            if not id_usuario or not nombre or not correo or not contrasena:
                messagebox.showwarning("Campos requeridos", "Completa todos los campos.")
                return
            try:
                al_registrar(id_usuario, nombre, correo, contrasena, "standard")
                messagebox.showinfo("Registro", "Usuario registrado y sesión iniciada.")
                ventana.destroy()
            except Exception as excepcion:
                messagebox.showerror("Error de registro", str(excepcion))

        entrada_contrasena_registro.bind("<Return>", lambda _evento: _registrar_usuario())
        tk.Button(pestana_registro, text="Crear cuenta", command=_registrar_usuario).pack(pady=12)

        ventana.mainloop()

    threading.Thread(target=_ejecutar_interfaz, daemon=True).start()


class OSContextTunerTray:
    """Interfaz minimalista en la bandeja del sistema (System Tray) para Windows 11."""

    def __init__(
        self,
        cliente_ipc: Optional[NamedPipeIPCClient] = None,
        al_solicitar_sincronizacion: Optional[Callable[[], None]] = None,
        al_solicitar_inicio_sesion: Optional[Callable[[str, str], Any]] = None,
        al_solicitar_registro: Optional[
            Callable[[str, str, str, str, str], Any]
        ] = None,
        autenticado_inicial: bool = False,
        al_solicitar_gestion_recetas: Optional[Callable[[], None]] = None,
    ):
        self.cliente_ipc = cliente_ipc or NamedPipeIPCClient()
        self.al_solicitar_sincronizacion = al_solicitar_sincronizacion
        self.al_solicitar_inicio_sesion = al_solicitar_inicio_sesion
        self.al_solicitar_registro = al_solicitar_registro
        self.perfil_activo = "balanced"
        self.estado_servicio = "Desconocido"
        self.autenticado = autenticado_inicial
        self.icono: Optional[pystray.Icon] = None
        self.al_solicitar_gestion_recetas = al_solicitar_gestion_recetas

    @staticmethod
    def _create_icon_image(conectado: bool = True) -> Image.Image:
        """Genera un ícono vectorial liviano en memoria sin depender de archivos externos."""
        tamano = 64
        imagen = Image.new("RGBA", (tamano, tamano), (0, 0, 0, 0))
        dibujo = ImageDraw.Draw(imagen)

        color_anillo = (0, 120, 215, 255) if conectado else (130, 130, 130, 255)
        dibujo.ellipse((4, 4, 60, 60), fill=(24, 24, 28, 255), outline=color_anillo, width=5)
        dibujo.ellipse((22, 22, 42, 42), fill=color_anillo)
        return imagen

    def _run_async(self, objetivo: Callable[[], None]) -> None:
        threading.Thread(target=objetivo, daemon=True).start()

    def _update_visual_state(self, conectado: bool) -> None:
        if self.icono:
            self.icono.icon = self._create_icon_image(conectado=conectado)
            self.icono.title = (
                f"OS Context Tuner | Perfil: {self.perfil_activo} ({self.estado_servicio})"
            )
            self.icono.update_menu()

    def _open_recipes_dialog(self, icono, elemento) -> None:
        if self.al_solicitar_gestion_recetas:
            self.al_solicitar_gestion_recetas()

    def set_authenticated(self, autenticado: bool) -> None:
        self.autenticado = autenticado
        if self.icono:
            self.icono.update_menu()

    def check_service_health(self) -> None:
        def _task() -> None:
            respuesta = self.cliente_ipc.send_command({"action": "ping"})
            correcto = respuesta.get("status") == "ok"
            self.estado_servicio = "Conectado" if correcto else "Sin conexión"
            registrador.info("Estado del servicio: %s", respuesta)
            self._update_visual_state(conectado=correcto)

        self._run_async(_task)

    def select_profile(self, nombre_perfil: str):
        def _handler(icono, elemento):
            def _task() -> None:
                respuesta = self.cliente_ipc.send_command(
                    {"action": "apply_profile", "profile": nombre_perfil}
                )
                if respuesta.get("status") == "ok":
                    self.perfil_activo = nombre_perfil
                    self.estado_servicio = "Conectado"
                    self._update_visual_state(conectado=True)
                else:
                    self.estado_servicio = "Error IPC"
                    self._update_visual_state(conectado=False)
                registrador.info("Cambio de perfil %r: %s", nombre_perfil, respuesta)

            self._run_async(_task)

        return _handler

    def _open_login_dialog(self, icono, elemento) -> None:
        if not self.al_solicitar_inicio_sesion:
            return
        abrir_ventana_auth(
            self.al_solicitar_inicio_sesion,
            self.al_solicitar_registro,
        )

    def _trigger_sync(self, icono, elemento) -> None:
        if self.al_solicitar_sincronizacion:
            self._run_async(self.al_solicitar_sincronizacion)

    def _exit_app(self, icono, elemento) -> None:
        icono.stop()

    def _build_menu(self) -> pystray.Menu:
        submenu_perfiles = pystray.Menu(
            pystray.MenuItem(
                "Equilibrado (Balanced)",
                self.select_profile("balanced"),
                checked=lambda elemento: self.perfil_activo == "balanced",
                radio=True,
            ),
            pystray.MenuItem(
                "Alto Rendimiento (High Performance)",
                self.select_profile("high_performance"),
                checked=lambda elemento: self.perfil_activo == "high_performance",
                radio=True,
            ),
            pystray.MenuItem(
                "Ahorro de Energía (Power Saver)",
                self.select_profile("power_saver"),
                checked=lambda elemento: self.perfil_activo == "power_saver",
                radio=True,
            ),
        )

        elementos_menu = [
            pystray.MenuItem(
                lambda texto: f"Servicio: {self.estado_servicio}",
                lambda icono, elemento: self.check_service_health(),
            ),
            pystray.MenuItem(
                lambda texto: f"Perfil activo: {self.perfil_activo}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda texto: "Sesión: Iniciada (Cambiar cuenta...)"
                if self.autenticado
                else "Iniciar sesión...",
                self._open_login_dialog,
            ),
            pystray.MenuItem("Cambiar perfil manualmente", submenu_perfiles),
            pystray.MenuItem("Sincronizar con la nube", self._trigger_sync),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Verificar conexión IPC",
                lambda icono, elemento: self.check_service_health(),
            ),
        ]
        if self.al_solicitar_gestion_recetas:
            elementos_menu.append(
                pystray.MenuItem(
                    "Administrar recetas...",
                    self._open_recipes_dialog,
                )
            )
        elementos_menu.append(pystray.MenuItem("Salir", self._exit_app))
        return pystray.Menu(*elementos_menu)

    def run(self) -> None:
        self.icono = pystray.Icon(
            name="OSContextTuner",
            icon=self._create_icon_image(conectado=False),
            title="OS Context Tuner (Iniciando...)",
            menu=self._build_menu(),
        )
        self.check_service_health()
        self.icono.run()

