"""La regla de permisos, escrita UNA sola vez.

Regla: solo puedes ver o tocar algo de un espacio si eres miembro de ese espacio.

Si no eres miembro, se responde exactamente igual que si no existiera (404).
Así nadie puede "tantear" ids para descubrir qué espacios u objetivos existen.

TODAS las rutas que leen o modifican espacios, objetivos o movimientos deben
pasar por estas funciones. Ninguna ruta consulta esas tablas por su cuenta
usando solo el id que llegó en la URL.
"""

import sqlite3

from backend.excepciones import NoEncontrado, Prohibido
from backend.modelos import Objetivo, movimiento_desde_fila, objetivo_desde_fila


def cargar_espacio(conexion: sqlite3.Connection, usuario_id: int, espacio_id: int) -> sqlite3.Row:
    """El espacio, solo si el usuario es miembro. Si no, NoEncontrado."""
    # El JOIN con miembros ES la regla: si no hay fila en miembros para
    # (este espacio, este usuario), la consulta no devuelve nada.
    fila = conexion.execute(
        "SELECT e.*, m.rol FROM espacios e "
        "JOIN miembros m ON m.espacio_id = e.id "
        "WHERE e.id = ? AND m.usuario_id = ?",
        (espacio_id, usuario_id),
    ).fetchone()
    if fila is None:
        raise NoEncontrado("Espacio no encontrado")
    return fila


def cargar_objetivo(conexion: sqlite3.Connection, usuario_id: int, objetivo_id: int) -> Objetivo:
    """El objetivo con todos sus movimientos, solo si el usuario es miembro de su espacio."""
    fila = conexion.execute(
        "SELECT o.* FROM objetivos o "
        "JOIN miembros m ON m.espacio_id = o.espacio_id "
        "WHERE o.id = ? AND m.usuario_id = ?",
        (objetivo_id, usuario_id),
    ).fetchone()
    if fila is None:
        raise NoEncontrado("Objetivo no encontrado")

    objetivo = objetivo_desde_fila(fila)
    filas_movimientos = conexion.execute(
        "SELECT * FROM movimientos WHERE objetivo_id = ? ORDER BY fecha, id",
        (objetivo_id,),
    ).fetchall()
    # Se agregan directo a la lista (sin .agregar()): ya fueron validados al guardarse
    objetivo.movimientos = [movimiento_desde_fila(f) for f in filas_movimientos]
    return objetivo


def cargar_objetivos_activos(conexion: sqlite3.Connection, usuario_id: int,
                             espacio_id: int) -> list[Objetivo]:
    """Los propósitos ACTIVOS de un espacio, con sus movimientos, solo si eres miembro."""
    cargar_espacio(conexion, usuario_id, espacio_id)  # 404 si no es tuyo
    filas = conexion.execute(
        "SELECT * FROM objetivos WHERE espacio_id = ? AND estado = 'activo' ORDER BY prioridad, id",
        (espacio_id,),
    ).fetchall()
    movimientos = conexion.execute(
        "SELECT mv.* FROM movimientos mv JOIN objetivos o ON o.id = mv.objetivo_id "
        "WHERE o.espacio_id = ? AND o.estado = 'activo' ORDER BY mv.fecha, mv.id",
        (espacio_id,),
    ).fetchall()

    por_objetivo: dict[int, list] = {}
    for fila in movimientos:
        por_objetivo.setdefault(fila["objetivo_id"], []).append(movimiento_desde_fila(fila))

    objetivos = []
    for fila in filas:
        objetivo = objetivo_desde_fila(fila)
        objetivo.movimientos = por_objetivo.get(objetivo.id, [])
        objetivos.append(objetivo)
    return objetivos


def exigir_dueno(espacio: sqlite3.Row) -> None:
    """Para acciones que solo puede hacer el dueño (la fila viene de cargar_espacio)."""
    if espacio["rol"] != "dueno":
        raise Prohibido("Solo el dueño del espacio puede hacer esto")
