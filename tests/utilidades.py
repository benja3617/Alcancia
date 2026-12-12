"""Herramientas compartidas por todas las pruebas.

IMPORTANTE: cada archivo de pruebas debe importar este módulo ANTES que el
servidor, porque aquí se cambia la base de datos por una temporal.
"""

import sys
import tempfile
import traceback
from functools import wraps
from pathlib import Path

from backend import db

# Base de datos temporal: las pruebas nunca tocan backend/ahorros.db
db.RUTA_DB = Path(tempfile.mkdtemp()) / "prueba.db"

_conteo = {"ok": 0, "fallas": 0}


class Pendiente(Exception):
    """Una prueba no puede seguir porque algo anterior todavía no funciona."""


class Estado(dict):
    """Diccionario que, si falta una clave, explica qué sección hay que arreglar primero."""

    def __missing__(self, clave):
        raise Pendiente(f"esta sección necesita '{clave}', que se crea en una sección anterior "
                        "que todavía no funciona. Arregla esa primero.")


def datos(respuesta, codigo: int, que: str):
    """El JSON de la respuesta, exigiendo el código esperado. Si no, explica qué pasó."""
    if respuesta.status_code != codigo:
        cuerpo = respuesta.get_json(silent=True)
        detalle = cuerpo.get("error") if isinstance(cuerpo, dict) else respuesta.get_data(as_text=True)[:80]
        raise Pendiente(f"{que}: se esperaba {codigo} y el servidor respondió "
                        f"{respuesta.status_code} → {detalle}")
    return respuesta.get_json()


def comprobar(descripcion: str, obtenido, esperado) -> bool:
    """Compara y anota el resultado. No detiene las pruebas si falla."""
    if obtenido == esperado:
        _conteo["ok"] += 1
        print(f"  ✅ {descripcion}")
        return True
    _conteo["fallas"] += 1
    print(f"  ❌ {descripcion}: obtenido={obtenido!r}, esperado={esperado!r}")
    return False


def seccion(funcion):
    """Decorador (Semana 4): ejecuta una sección de pruebas y, si revienta con una
    excepción, lo informa y sigue con la siguiente sección."""
    @wraps(funcion)
    def envoltura(*args, **kwargs):
        titulo = (funcion.__doc__ or funcion.__name__).strip().splitlines()[0]
        print(f"\n▶ {titulo}")
        try:
            return funcion(*args, **kwargs)
        except NotImplementedError as error:
            _conteo["fallas"] += 1
            print(f"  🧩 Falta completar un TODO: {error}")
        except Pendiente as error:
            _conteo["fallas"] += 1
            print(f"  🧩 {error}")
        except Exception as error:  # noqa: BLE001 - queremos ver cualquier error
            _conteo["fallas"] += 1
            print(f"  ⛔ La sección se detuvo por un error: {type(error).__name__}: {error}")
            traceback.print_exc(limit=-2)
    return envoltura


def resumen() -> None:
    ok, fallas = _conteo["ok"], _conteo["fallas"]
    print(f"\n{'=' * 50}\n✅ {ok} correctas   ❌ {fallas} con problemas")
    if fallas:
        print("Revisa los ❌, 🧩 y ⛔ de arriba.")
        sys.exit(1)
    print("Todas las pruebas pasaron 🎉")


def con_token(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
