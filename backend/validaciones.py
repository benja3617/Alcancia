"""Leer y validar datos que llegan en el JSON de una solicitud.

Cada función lanza OperacionInvalida con un mensaje claro si algo no cumple.
Así las rutas quedan cortas: leen todo con estas funciones y, si algo falla,
el manejador de servidor.py responde 400 automáticamente.
"""

from datetime import date

from flask import request

from backend.excepciones import OperacionInvalida


def leer_json() -> dict:
    """El cuerpo de la solicitud, que debe ser un objeto JSON {...}."""
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        raise OperacionInvalida("Debes enviar un objeto JSON")
    return datos


def leer_entero(datos: dict, campo: str, *, minimo: int | None = None,
                maximo: int | None = None, obligatorio: bool = True,
                defecto: int | None = None) -> int | None:
    valor = datos.get(campo)
    if valor is None:
        if obligatorio:
            raise OperacionInvalida(f"Falta el campo '{campo}'")
        return defecto
    # bool hereda de int: True pasaría como 1 si no se revisa primero (Semana 4)
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise OperacionInvalida(f"'{campo}' debe ser un número entero")
    if minimo is not None and valor < minimo:
        raise OperacionInvalida(f"'{campo}' debe ser al menos {minimo}")
    if maximo is not None and valor > maximo:
        raise OperacionInvalida(f"'{campo}' debe ser como máximo {maximo}")
    return valor


def leer_texto(datos: dict, campo: str, *, obligatorio: bool = True,
               maximo: int = 200) -> str | None:
    valor = datos.get(campo)
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if obligatorio:
            raise OperacionInvalida(f"Falta el campo '{campo}'")
        return None
    if not isinstance(valor, str):
        raise OperacionInvalida(f"'{campo}' debe ser texto")
    valor = valor.strip()
    if len(valor) > maximo:
        raise OperacionInvalida(f"'{campo}' puede tener como máximo {maximo} caracteres")
    return valor


def leer_fecha(datos: dict, campo: str, *, obligatorio: bool = True) -> date | None:
    """Una fecha en formato AAAA-MM-DD, por ejemplo "2027-01-31"."""
    valor = datos.get(campo)
    if valor is None:
        if obligatorio:
            raise OperacionInvalida(f"Falta el campo '{campo}'")
        return None
    if not isinstance(valor, str):
        raise OperacionInvalida(f"'{campo}' debe ser una fecha en formato AAAA-MM-DD")
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise OperacionInvalida(f"'{campo}' debe ser una fecha válida en formato AAAA-MM-DD")


def leer_opcion(datos: dict, campo: str, opciones: tuple[str, ...] | set[str], *,
                obligatorio: bool = True, defecto: str | None = None) -> str | None:
    """Un texto que debe ser una de las opciones permitidas."""
    valor = datos.get(campo)
    if valor is None:
        if obligatorio:
            raise OperacionInvalida(f"Falta el campo '{campo}'")
        return defecto
    if not isinstance(valor, str) or valor not in opciones:
        permitidas = ", ".join(sorted(opciones))
        raise OperacionInvalida(f"'{campo}' debe ser una de: {permitidas}")
    return valor
