from typing import Any, Dict, Optional
import requests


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
        respuesta = requests.post(
            f"{self.url_base}/api/auth/register",
            json=carga,
            headers={"Content-Type": "application/json"},
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def _headers(self) -> Dict[str, str]:
        encabezados = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.token_acceso:
            encabezados["Authorization"] = f"Bearer {self.token_acceso}"
        return encabezados

    def health_check(self) -> Dict[str, Any]:
        respuesta = requests.get(f"{self.url_base}/", headers=self._headers(), timeout=self.tiempo_espera)
        respuesta.raise_for_status()
        return respuesta.json()

    def login(self, correo: str, contrasena: str) -> Dict[str, Any]:
        carga = {"email": correo, "contraseña": contrasena}
        respuesta = requests.post(
            f"{self.url_base}/api/auth/login",
            json=carga,
            headers={"Content-Type": "application/json"},
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        datos = respuesta.json()
        token = datos.get("access_token")
        if token:
            self.token_acceso = token
        return datos

    def get_user(self, id_usuario: str) -> Dict[str, Any]:
        respuesta = requests.get(
            f"{self.url_base}/api/users/{id_usuario}",
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def register_device(self, carga_dispositivo: Dict[str, Any]) -> Dict[str, Any]:
        respuesta = requests.post(
            f"{self.url_base}/api/devices",
            json=carga_dispositivo,
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def get_profile(self, id_controlador: str) -> Dict[str, Any]:
        respuesta = requests.get(
            f"{self.url_base}/api/profiles/{id_controlador}",
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def update_profile(self, carga_perfil: Dict[str, Any]) -> Dict[str, Any]:
        respuesta = requests.post(
            f"{self.url_base}/api/profiles/update",
            json=carga_perfil,
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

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
        respuesta = requests.get(
            f"{self.url_base}/api/recipes",
            params=parametros,
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def create_recipe(self, carga_receta: Dict[str, Any]) -> Dict[str, Any]:
        respuesta = requests.post(
            f"{self.url_base}/api/recipes",
            json=carga_receta,
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def update_recipe(self, id_receta: str, carga_receta: Dict[str, Any]) -> Dict[str, Any]:
        respuesta = requests.put(
            f"{self.url_base}/api/recipes/{id_receta}",
            json=carga_receta,
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

    def delete_recipe(self, id_receta: str) -> Dict[str, Any]:
        respuesta = requests.delete(
            f"{self.url_base}/api/recipes/{id_receta}",
            headers=self._headers(),
            timeout=self.tiempo_espera,
        )
        respuesta.raise_for_status()
        return respuesta.json()

