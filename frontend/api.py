"""Cliente del backend: la ÚNICA parte del frontend que habla con Flask.

Las páginas nunca usan `requests` directamente: llaman a get/post/patch/put/delete
de aquí. Así, el token, la URL del servidor y los errores se manejan en un solo
lugar (Semana 10: requests + JSON).
"""

import os

import requests
import streamlit as st


def _url_base() -> str:
    """Dónde está el backend: variable de entorno, luego secrets de Streamlit, luego local."""
    if os.environ.get("API_URL"):
        return os.environ["API_URL"].rstrip("/")
    try:
        return st.secrets["API_URL"].rstrip("/")
    except (FileNotFoundError, KeyError, st.errors.StreamlitSecretNotFoundError):
        # 127.0.0.1 y no "localhost": en Windows, localhost prueba primero IPv6 y
        # cada solicitud tardaría ~2 segundos más
        return "http://127.0.0.1:5000"


URL = _url_base()


class ErrorAPI(Exception):
    """El backend respondió con un error (o no respondió)."""

    def __init__(self, codigo: int, mensaje: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


def _pedir(metodo: str, ruta: str, json: dict | None = None, params: dict | None = None):
    headers = {}
    token = st.session_state.get("token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        respuesta = requests.request(metodo, URL + ruta, json=json, params=params,
                                     headers=headers, timeout=20)
    except requests.RequestException:
        raise ErrorAPI(0, "No se pudo conectar con el servidor. "
                          "¿Está corriendo?  python -m backend.servidor") from None

    if respuesta.status_code == 204:  # "listo, no hay nada que devolver"
        return None
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = None

    if respuesta.status_code >= 400:
        mensaje = cuerpo.get("error") if isinstance(cuerpo, dict) else None
        if respuesta.status_code == 401 and token:
            # El token venció o se cerró la sesión en otro lado: volver al login
            st.session_state.clear()
            mensaje = "Tu sesión expiró. Vuelve a ingresar."
        raise ErrorAPI(respuesta.status_code, mensaje or f"Error {respuesta.status_code} del servidor")
    return cuerpo


def get(ruta: str, **params):
    return _pedir("GET", ruta, params=params or None)


def post(ruta: str, datos: dict | None = None):
    return _pedir("POST", ruta, json=datos if datos is not None else {})


def patch(ruta: str, datos: dict):
    return _pedir("PATCH", ruta, json=datos)


def put(ruta: str, datos: dict):
    return _pedir("PUT", ruta, json=datos)


def delete(ruta: str):
    return _pedir("DELETE", ruta)
