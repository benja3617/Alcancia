"""Rutas de espacios y categorías."""

from flask import Blueprint, g, jsonify

from backend.categorias import cargar_categorias
from backend.db import transaccion
from backend.seguridad import requiere_login

bp = Blueprint("espacios", __name__)


@bp.get("/api/categorias")
def listar_categorias():
    """Las categorías disponibles. Es pública: no tiene datos de nadie."""
    return jsonify(cargar_categorias()), 200


@bp.get("/api/espacios")
@requiere_login
def listar_espacios():
    """Los espacios de los que soy miembro, con cuántos propósitos activos tiene cada uno."""
    with transaccion() as conexion:
        filas = conexion.execute(
            "SELECT e.id, e.nombre, e.tipo, m.rol, "
            "       (SELECT COUNT(*) FROM objetivos o "
            "        WHERE o.espacio_id = e.id AND o.estado = 'activo') AS objetivos_activos "
            "FROM espacios e "
            "JOIN miembros m ON m.espacio_id = e.id "
            "WHERE m.usuario_id = ? "
            "ORDER BY e.id",
            (g.usuario_id,),
        ).fetchall()
    return jsonify([dict(f) for f in filas]), 200
