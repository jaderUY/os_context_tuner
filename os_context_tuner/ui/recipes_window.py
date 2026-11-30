import logging
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Callable, Dict, List, Optional
import yaml

from communication.api_client import BackendAPIClient
from ui.ipc_client import NamedPipeIPCClient


registrador = logging.getLogger(__name__)


def _slug_archivo(nombre: str) -> str:
    nombre_limpio = re.sub(r"[^a-zA-Z0-9_-]+", "_", nombre.strip().lower()).strip("_")
    return nombre_limpio or "receta_personalizada"


def guardar_receta_yaml(directorio_recetas: Path, receta: Dict[str, Any]) -> Path:
    """Convierte el documento de receta al formato YAML esperado por ContextEngine."""
    if not isinstance(receta, dict):
        registrador.error("No se puede guardar una receta que no sea un objeto.")
        raise ValueError("La receta debe ser un objeto.")
    try:
        directorio_recetas.mkdir(parents=True, exist_ok=True)
        nombre = receta.get("nombre_receta") or receta.get("name") or "receta"
        archivoSlug = _slug_archivo(nombre)
        ruta = directorio_recetas / f"{archivoSlug}.yaml"
        contenido = {
            "name": nombre,
            "id_receta": receta.get("id_receta"),
            "priority": int(receta.get("prioridad", receta.get("priority", 0))),
            "enabled": bool(receta.get("enabled", True)),
            "conditions": receta.get("condiciones", receta.get("conditions", {})) or {},
            "settings": receta.get("configuracion", receta.get("settings", {})) or {},
        }
        if not isinstance(contenido["conditions"], dict):
            raise ValueError("La sección 'conditions' de la receta debe ser un objeto.")
        if not isinstance(contenido["settings"], dict):
            raise ValueError("La sección 'settings' de la receta debe ser un objeto.")
        with ruta.open("w", encoding="utf-8") as archivo:
            yaml.safe_dump(contenido, archivo, allow_unicode=True, sort_keys=False)
    except (OSError, UnicodeError, yaml.YAMLError, TypeError, ValueError):
        registrador.exception("No se pudo guardar la receta YAML en %s.", directorio_recetas)
        raise
    return ruta


def eliminar_receta_yaml(directorio_recetas: Path, nombre: str, id_receta: Optional[str] = None) -> None:
    try:
        if not directorio_recetas.exists():
            return
        archivoSlug = _slug_archivo(nombre)
        candidato = directorio_recetas / f"{archivoSlug}.yaml"
        if candidato.exists():
            candidato.unlink()
            return
        for archivo in directorio_recetas.glob("*.y*ml"):
            try:
                datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
                if (id_receta and datos.get("id_receta") == id_receta) or (
                    str(datos.get("name", "")).strip().lower() == nombre.strip().lower()
                ):
                    archivo.unlink()
                    break
            except (OSError, UnicodeError, yaml.YAMLError, AttributeError, TypeError):
                registrador.exception("No se pudo revisar el archivo de receta %s.", archivo)
    except OSError:
        registrador.exception("No se pudo eliminar la receta %r en %s.", nombre, directorio_recetas)
        raise


def abrir_ventana_recetas(
    cliente_api: BackendAPIClient,
    cliente_ipc: NamedPipeIPCClient,
    directorio_recetas: Path,
    obtener_id_usuario: Callable[[], Optional[str]],
    obtener_id_dispositivo: Callable[[], str],
    al_aplicar_perfil: Optional[Callable[[str], None]] = None,
) -> None:
    """Abre el administrador CRUD y ejecutor de recetas en tkinter."""

    def _ejecutar_interfaz() -> None:
        ventana = tk.Tk()
        ventana.title("OS Context Tuner - Gestor de Recetas")
        ventana.geometry("760x470")
        ventana.minsize(700, 430)

        cache_recetas: List[Dict[str, Any]] = []
        indice_receta_seleccionada: Dict[str, Optional[int]] = {"idx": None}

        marco_principal = ttk.Frame(ventana, padding=12)
        marco_principal.pack(fill="both", expand=True)

        marco_izquierdo = ttk.LabelFrame(marco_principal, text="Recetas guardadas", padding=8)
        marco_izquierdo.pack(side="left", fill="both", expand=False)

        marco_derecho = ttk.LabelFrame(marco_principal, text="Detalle / Edición de receta", padding=10)
        marco_derecho.pack(side="right", fill="both", expand=True, padx=(10, 0))

        lista_recetas = tk.Listbox(marco_izquierdo, width=32, height=18, exportselection=False)
        lista_recetas.pack(fill="both", expand=True)

        marco_botones_lista = ttk.Frame(marco_izquierdo)
        marco_botones_lista.pack(fill="x", pady=(8, 0))

        variable_nombre = tk.StringVar()
        variable_prioridad = tk.StringVar(value="10")
        variable_habilitada = tk.BooleanVar(value=True)
        variable_plan_energia = tk.StringVar(value="balanced")
        variable_modo_alimentacion = tk.StringVar(value="cualquiera")  # cualquiera | ac | bateria
        variable_bateria_minima = tk.StringVar(value="")
        variable_bateria_maxima = tk.StringVar(value="")

        rejilla = ttk.Frame(marco_derecho)
        rejilla.pack(fill="x")

        ttk.Label(rejilla, text="Nombre de la receta:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(rejilla, textvariable=variable_nombre, width=36).grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(rejilla, text="Plan de energía:").grid(row=1, column=0, sticky="w", pady=4)
        selector_plan = ttk.Combobox(
            rejilla,
            textvariable=variable_plan_energia,
            values=["balanced", "high_performance", "power_saver"],
            state="readonly",
            width=33,
        )
        selector_plan.grid(row=1, column=1, sticky="ew", pady=4)

        ttk.Label(rejilla, text="Prioridad (mayor = primero):").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(rejilla, textvariable=variable_prioridad, width=14).grid(row=2, column=1, sticky="w", pady=4)

        ttk.Checkbutton(rejilla, text="Receta habilitada para automatización", variable=variable_habilitada).grid(
            row=3, column=1, sticky="w", pady=4
        )

        marco_condiciones = ttk.LabelFrame(marco_derecho, text="Condiciones de activación automática", padding=8)
        marco_condiciones.pack(fill="x", pady=(10, 6))

        ttk.Label(marco_condiciones, text="Fuente de energía:").grid(row=0, column=0, sticky="w", pady=3)
        selector_alimentacion = ttk.Combobox(
            marco_condiciones,
            textvariable=variable_modo_alimentacion,
            values=["cualquiera", "ac", "bateria"],
            state="readonly",
            width=20,
        )
        selector_alimentacion.grid(row=0, column=1, sticky="w", padx=6, pady=3)

        ttk.Label(marco_condiciones, text="Batería mínima (%):").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(marco_condiciones, textvariable=variable_bateria_minima, width=10).grid(
            row=1, column=1, sticky="w", padx=6, pady=3
        )

        ttk.Label(marco_condiciones, text="Batería máxima (%):").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(marco_condiciones, textvariable=variable_bateria_maxima, width=10).grid(
            row=2, column=1, sticky="w", padx=6, pady=3
        )

        etiqueta_estado = ttk.Label(marco_derecho, text="", foreground="#005a9e")
        etiqueta_estado.pack(anchor="w", pady=(4, 6))

        def _limpiar_formulario() -> None:
            indice_receta_seleccionada["idx"] = None
            lista_recetas.selection_clear(0, tk.END)
            variable_nombre.set("")
            variable_prioridad.set("10")
            variable_habilitada.set(True)
            variable_plan_energia.set("balanced")
            variable_modo_alimentacion.set("cualquiera")
            variable_bateria_minima.set("")
            variable_bateria_maxima.set("")
            etiqueta_estado.config(text="Modo: Nueva receta")

        def _construir_payload() -> Dict[str, Any]:
            nombre = variable_nombre.get().strip()
            if not nombre:
                raise ValueError("El nombre de la receta es obligatorio.")

            try:
                prioridad = int(variable_prioridad.get().strip() or "0")
            except ValueError as excepcion:
                raise ValueError("La prioridad debe ser un número entero.") from excepcion

            condiciones: Dict[str, Any] = {}
            modo_alimentacion = variable_modo_alimentacion.get()
            if modo_alimentacion == "ac":
                condiciones["ac_online"] = True
            elif modo_alimentacion == "bateria":
                condiciones["ac_online"] = False

            try:
                bateria_minima = variable_bateria_minima.get().strip()
                bateria_maxima = variable_bateria_maxima.get().strip()
                if bateria_minima:
                    condiciones["min_battery_percent"] = int(bateria_minima)
                if bateria_maxima:
                    condiciones["max_battery_percent"] = int(bateria_maxima)
            except ValueError as excepcion:
                raise ValueError("Los límites de batería deben ser números enteros.") from excepcion

            for campo, valor in condiciones.items():
                if campo in ("min_battery_percent", "max_battery_percent") and not 0 <= valor <= 100:
                    raise ValueError("Los límites de batería deben estar entre 0 y 100.")
            if (
                "min_battery_percent" in condiciones
                and "max_battery_percent" in condiciones
                and condiciones["min_battery_percent"] > condiciones["max_battery_percent"]
            ):
                raise ValueError("La batería mínima no puede superar la máxima.")

            return {
                "nombre_receta": nombre,
                "prioridad": prioridad,
                "enabled": bool(variable_habilitada.get()),
                "condiciones": condiciones,
                "configuracion": {"power_plan": variable_plan_energia.get() or "balanced"},
            }

        def _cargar_en_formulario(receta: Dict[str, Any]) -> None:
            variable_nombre.set(receta.get("nombre_receta") or receta.get("name") or "")
            variable_prioridad.set(str(receta.get("prioridad", receta.get("priority", 0))))
            variable_habilitada.set(bool(receta.get("enabled", True)))

            ajustes = receta.get("configuracion") or receta.get("settings") or {}
            variable_plan_energia.set(ajustes.get("power_plan", "balanced"))

            condiciones = receta.get("condiciones") or receta.get("conditions") or {}
            if "ac_online" not in condiciones:
                variable_modo_alimentacion.set("cualquiera")
            elif condiciones["ac_online"] is True:
                variable_modo_alimentacion.set("ac")
            else:
                variable_modo_alimentacion.set("bateria")

            variable_bateria_minima.set(str(condiciones["min_battery_percent"]) if "min_battery_percent" in condiciones else "")
            variable_bateria_maxima.set(str(condiciones["max_battery_percent"]) if "max_battery_percent" in condiciones else "")

            id_receta_actual = receta.get("id_receta")
            etiqueta_estado.config(
                text=f"Editando: {variable_nombre.get()} ({'Nube + Local' if id_receta_actual else 'Solo Local'})"
            )

        def _refrescar_lista() -> None:
            cache_recetas.clear()
            lista_recetas.delete(0, tk.END)

            id_usuario = obtener_id_usuario()
            recetas_remotas_cargadas = False
            if id_usuario and cliente_api.token_acceso:
                try:
                    respuesta = cliente_api.list_recipes(id_usuario=id_usuario)
                    for receta in respuesta.get("recipes", []):
                        cache_recetas.append(receta)
                        guardar_receta_yaml(directorio_recetas, receta)
                    recetas_remotas_cargadas = True
                except Exception as excepcion:
                    etiqueta_estado.config(text=f"Aviso API: {excepcion} (mostrando locales)")

            if not recetas_remotas_cargadas and directorio_recetas.exists():
                for archivo in sorted(directorio_recetas.glob("*.y*ml")):
                    try:
                        datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
                        if isinstance(datos, dict):
                            datos.setdefault("nombre_receta", datos.get("name", archivo.stem))
                            cache_recetas.append(datos)
                        else:
                            registrador.warning("Se omite la receta local %s: se esperaba un objeto YAML.", archivo)
                    except (OSError, UnicodeError, yaml.YAMLError):
                        registrador.exception("No se pudo cargar la receta local %s.", archivo)

            for receta in cache_recetas:
                nombre = receta.get("nombre_receta") or receta.get("name") or "sin_nombre"
                plan_energia = (receta.get("configuracion") or receta.get("settings") or {}).get("power_plan", "-")
                lista_recetas.insert(tk.END, f"{nombre}  [{plan_energia}]")

        def _on_select(_evento) -> None:
            seleccion = lista_recetas.curselection()
            if not seleccion:
                return
            indice = seleccion[0]
            indice_receta_seleccionada["idx"] = indice
            _cargar_en_formulario(cache_recetas[indice])

        def _guardar_nueva() -> None:
            try:
                datos = _construir_payload()
                id_usuario = obtener_id_usuario()
                id_dispositivo = obtener_id_dispositivo()

                if id_usuario and cliente_api.token_acceso:
                    carga_api = {
                        "id_usuario": id_usuario,
                        "id_controlador": id_dispositivo,
                        **datos,
                    }
                    respuesta = cliente_api.create_recipe(carga_api)
                    receta_guardada = respuesta.get("data", carga_api)
                else:
                    receta_guardada = datos

                guardar_receta_yaml(directorio_recetas, receta_guardada)
                _refrescar_lista()
                _limpiar_formulario()
                messagebox.showinfo("Recetas", "Receta creada y guardada correctamente.")
            except Exception as excepcion:
                messagebox.showerror("Error al crear", str(excepcion))

        def _actualizar_existente() -> None:
            indice = indice_receta_seleccionada["idx"]
            if indice is None or indice >= len(cache_recetas):
                messagebox.showwarning("Selección", "Selecciona una receta de la lista para actualizar.")
                return
            try:
                receta_actual = cache_recetas[indice]
                datos = _construir_payload()
                id_receta = receta_actual.get("id_receta")

                nombre_anterior = receta_actual.get("nombre_receta") or receta_actual.get("name") or ""
                if nombre_anterior and nombre_anterior != datos["nombre_receta"]:
                    eliminar_receta_yaml(directorio_recetas, nombre_anterior, id_receta)

                if id_receta and cliente_api.token_acceso:
                    respuesta = cliente_api.update_recipe(id_receta, datos)
                    receta_actualizada = respuesta.get("data", {**receta_actual, **datos})
                else:
                    receta_actualizada = {**receta_actual, **datos}

                guardar_receta_yaml(directorio_recetas, receta_actualizada)
                _refrescar_lista()
                messagebox.showinfo("Recetas", "Receta actualizada correctamente.")
            except Exception as excepcion:
                messagebox.showerror("Error al actualizar", str(excepcion))

        def _eliminar_existente() -> None:
            indice = indice_receta_seleccionada["idx"]
            if indice is None or indice >= len(cache_recetas):
                messagebox.showwarning("Selección", "Selecciona una receta de la lista para eliminar.")
                return
            receta_actual = cache_recetas[indice]
            nombre = receta_actual.get("nombre_receta") or receta_actual.get("name") or ""
            if not messagebox.askyesno("Confirmar", f"¿Eliminar la receta '{nombre}'?"):
                return
            try:
                id_receta = receta_actual.get("id_receta")
                if id_receta and cliente_api.token_acceso:
                    cliente_api.delete_recipe(id_receta)
                eliminar_receta_yaml(directorio_recetas, nombre, id_receta)
                _refrescar_lista()
                _limpiar_formulario()
                messagebox.showinfo("Recetas", "Receta eliminada.")
            except Exception as excepcion:
                messagebox.showerror("Error al eliminar", str(excepcion))

        def _ejecutar_ahora() -> None:
            nombre = variable_nombre.get().strip()
            if not nombre:
                messagebox.showwarning("Ejecutar", "Selecciona o escribe una receta primero.")
                return
            try:
                datos = _construir_payload()
                guardar_receta_yaml(directorio_recetas, datos)
                respuesta = cliente_ipc.send_command({"action": "apply_profile", "profile": nombre})
                if respuesta.get("status") == "ok":
                    if al_aplicar_perfil:
                        al_aplicar_perfil(nombre)
                    messagebox.showinfo("Ejecución", f"Receta '{nombre}' aplicada en Windows.")
                else:
                    messagebox.showerror("Error IPC", respuesta.get("message", "No se pudo aplicar."))
            except Exception as excepcion:
                messagebox.showerror("Error al ejecutar", str(excepcion))

        lista_recetas.bind("<<ListboxSelect>>", _on_select)

        ttk.Button(marco_botones_lista, text="Nueva", command=_limpiar_formulario).pack(side="left", fill="x", expand=True)
        ttk.Button(marco_botones_lista, text="Recargar", command=_refrescar_lista).pack(side="left", fill="x", expand=True, padx=(4, 0))

        marco_acciones = ttk.Frame(marco_derecho)
        marco_acciones.pack(fill="x", pady=(10, 0))

        ttk.Button(marco_acciones, text="Guardar nueva", command=_guardar_nueva).pack(side="left", padx=(0, 5))
        ttk.Button(marco_acciones, text="Actualizar", command=_actualizar_existente).pack(side="left", padx=5)
        ttk.Button(marco_acciones, text="Eliminar", command=_eliminar_existente).pack(side="left", padx=5)
        ttk.Button(marco_acciones, text="Ejecutar ahora", command=_ejecutar_ahora).pack(side="right")

        _refrescar_lista()
        _limpiar_formulario()
        ventana.mainloop()

    threading.Thread(target=_ejecutar_interfaz, daemon=True).start()