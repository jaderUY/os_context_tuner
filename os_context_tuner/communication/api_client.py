import logging
from typing import Any, Callable, Dict, Optional
import requests


registrador = logging.getLogger(__name__)


class BackendAPIClient:
    """Cliente HTTP para comunicarse con la API FastAPI del OS Context Tuner."""

    def __init__(
        self,
        url_base: str = "http://127.0.0.1:8000",
        token_acceso: Optional[str] = None,
        tiempo_espera: int = 10,
    ):
        self.url_base = url_base.rstrip("/")
        self.token_acceso = token_acceso
        self.tiempo_espera = tiempo_espera

    @staticmethod
    def _solicitar_json(
        metodo: str,
        url: str,
        solicitud: Callable[[], requests.Response],
    ) -> Dict[str, Any]:
        try:
            respuestaHttp = solicitud()
            respuestaHttp.raise_for_status()
            datosRespuesta = respuestaHttp.json()
            if not isinstance(datosRespuesta, dict):
                raise ValueError("La respuesta de la API debe ser un objeto JSON.")
            return datosRespuesta
        except (requests.RequestException, ValueError):
            registrador.exception("Falló la respuesta HTTP de %s %s.", metodo, url)
            raise

    def register(
        self,
        id_usuario_registro: str,
        nombre: str,
        correo: str,
        contrasena: str,
        rol: str = "standard",
    ) -> Dict[str, Any]:
        carga = {
            "id_usuario_registro": id_usuario_registro,
            "nombre": nombre,
            "email": correo,
            "contraseña": contrasena,
            "rol": rol,
        }
        url = f"{self.url_base}/api/auth/register"
        return self._solicitar_json(
            "POST",
            url,
            lambda: requests.post(
                url,
                json=carga,
                headers={"Content-Type": "application/json"},
                timeout=self.tiempo_espera,
            ),
        )

    def _headers(self) -> Dict[str, str]:
        encabezados = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.token_acceso:
            encabezados["Authorization"] = f"Bearer {self.token_acceso}"
        return encabezados

    def health_check(self) -> Dict[str, Any]:
        url = f"{self.url_base}/"
        return self._solicitar_json(
            "GET",
            url,
            lambda: requests.get(url, headers=self._headers(), timeout=self.tiempo_espera),
        )

    def login(self, correo: str, contrasena: str) -> Dict[str, Any]:
        carga = {"email": correo, "contraseña": contrasena}
        url = f"{self.url_base}/api/auth/login"
        datosRespuesta = self._solicitar_json(
            "POST",
            url,
            lambda: requests.post(
                url,
                json=carga,
                headers={"Content-Type": "application/json"},
                timeout=self.tiempo_espera,
            ),
        )
        token = datosRespuesta.get("access_token")
        if token:
            self.token_acceso = token
        return datosRespuesta

    def get_user(self, id_usuario: str) -> Dict[str, Any]:
        url = f"{self.url_base}/api/users/{id_usuario}"
        return self._solicitar_json(
            "GET",
            url,
            lambda: requests.get(url, headers=self._headers(), timeout=self.tiempo_espera),
        )

    def register_device(self, carga_dispositivo: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.url_base}/api/devices"
        return self._solicitar_json(
            "POST",
            url,
            lambda: requests.post(
                url,
                json=carga_dispositivo,
                headers=self._headers(),
                timeout=self.tiempo_espera,
            ),
        )

    def get_profile(self, id_controlador: str) -> Dict[str, Any]:
        url = f"{self.url_base}/api/profiles/{id_controlador}"
        return self._solicitar_json(
            "GET",
            url,
            lambda: requests.get(url, headers=self._headers(), timeout=self.tiempo_espera),
        )

    def update_profile(self, carga_perfil: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.url_base}/api/profiles/update"
        return self._solicitar_json(
            "POST",
            url,
            lambda: requests.post(
                url,
                json=carga_perfil,
                headers=self._headers(),
                timeout=self.tiempo_espera,
            ),
        )

    def list_recipes(
        self,
        id_usuario: Optional[str] = None,
        id_controlador: Optional[str] = None,
    ) -> Dict[str, Any]:
        parametros: Dict[str, Any] = {}
        if id_usuario:
            parametros["id_usuario"] = id_usuario
        if id_controlador:
            parametros["id_controlador"] = id_controlador
        url = f"{self.url_base}/api/recipes"
        return self._solicitar_json(
            "GET",
            url,
            lambda: requests.get(
                url,
                params=parametros,
                headers=self._headers(),
                timeout=self.tiempo_espera,
            ),
        )

    def create_recipe(self, carga_receta: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.url_base}/api/recipes"
        return self._solicitar_json(
            "POST",
            url,
            lambda: requests.post(
                url,
                json=carga_receta,
                headers=self._headers(),
                timeout=self.tiempo_espera,
            ),
        )

    def update_recipe(self, id_receta: str, carga_receta: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.url_base}/api/recipes/{id_receta}"
        return self._solicitar_json(
            "PUT",
            url,
            lambda: requests.put(
                url,
                json=carga_receta,
                headers=self._headers(),
                timeout=self.tiempo_espera,
            ),
        )

    def delete_recipe(self, id_receta: str) -> Dict[str, Any]:
        url = f"{self.url_base}/api/recipes/{id_receta}"
        return self._solicitar_json(
            "DELETE",
            url,
            lambda: requests.delete(url, headers=self._headers(), timeout=self.tiempo_espera),
        )

