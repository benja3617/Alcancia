"""Rutas del espacio personal y de las categorías.

Cada persona tiene UN espacio (se crea solo al registrarse) donde viven sus propósitos.
Las tablas espacios y miembros se mantienen: así todas las rutas revisan el permiso
igual que siempre (JOIN con miembros), aunque ya no existan espacios compartidos.
"""

from flask import Blueprint, g, jsonify

from backend.categorias import cargar_categorias
from backend.db import transaccion
from backend.modelos import movimiento_desde_fila
from backend.permisos import cargar_espacio
from backend.seguridad import requiere_login

bp = Blueprint("espacios", __name__)


@bp.get("/api/categorias")
def listar_categorias():
    """Las categorías disponibles. Es pública: no tiene datos de nadie."""
    return jsonify(cargar_categorias()), 200


@bp.get("/api/espacios")
@requiere_login
def listar_espacios():
    """Mi espacio personal (una lista de uno, para no cambiar el formato de la respuesta)."""
    with transaccion() as conexion:
        filas = conexion.execute(
            "SELECT e.id, e.nombre, e.tipo, "
            "       (SELECT COUNT(*) FROM objetivos o "
            "        WHERE o.espacio_id = e.id AND o.estado = 'activo') AS objetivos_activos "
            "FROM espacios e "
            "JOIN miembros m ON m.espacio_id = e.id "
            "WHERE m.usuario_id = ? AND e.tipo = 'individual' "
            "ORDER BY e.id",
            (g.usuario_id,),
        ).fetchall()
    return jsonify([dict(f) for f in filas]), 200


@bp.get("/api/espacios/<int:espacio_id>/movimientos")
@requiere_login
def movimientos_del_espacio(espacio_id: int):
    """Todos los movimientos del espacio, en una tabla plana, para las estadísticas.

    Cada fila trae el nombre del propósito y de quién lo hizo, y su `efecto`
    en el saldo (+ o −), así el frontend lo pasa directo a un DataFrame de pandas.
    """
    with transaccion() as conexion:
        cargar_espacio(conexion, g.usuario_id, espacio_id)
        filas = conexion.execute(
            "SELECT mv.*, o.nombre AS objetivo, o.categoria, u.nombre AS usuario "
            "FROM movimientos mv "
            "JOIN objetivos o ON o.id = mv.objetivo_id "
            "JOIN usuarios u ON u.id = mv.usuario_id "
            "WHERE o.espacio_id = ? ORDER BY mv.fecha, mv.id",
            (espacio_id,),
        ).fetchall()
    resultado = []
    for fila in filas:
        movimiento = movimiento_desde_fila(fila)  # el modelo sabe calcular el efecto
        resultado.append({
            **movimiento.to_dict(),  # incluye "efecto"
            "objetivo": fila["objetivo"],
            "categoria": fila["categoria"],
            "usuario": fila["usuario"],
        })
    return jsonify(resultado), 200
