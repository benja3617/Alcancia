"""Presupuestos: en qué se piensa gastar el dinero de un propósito, y cuánto se gastó.

Ejemplo, para el propósito "Viaje al sur" ($600.000):
    transporte   planificado 200.000   gastado 185.000   → sobran 15.000
    alojamiento  planificado 250.000   gastado 270.000   → se pasó por 20.000

Permisos: un ítem pertenece a un objetivo, y el objetivo a un espacio. Se llega
siempre por esa cadena con JOIN a miembros (misma regla de siempre: si no eres
miembro, 404).
"""

from flask import Blueprint, g, jsonify

from backend.db import transaccion
from backend.excepciones import Conflicto, NoEncontrado, OperacionInvalida
from backend.fechas import hoy
from backend.permisos import cargar_objetivo
from backend.seguridad import requiere_login
from backend.validaciones import leer_entero, leer_fecha, leer_json, leer_texto

bp = Blueprint("presupuestos", __name__)

MAXIMO_MONTO = 1_000_000_000_000


def _cargar_item(conexion, item_id: int):
    """El ítem, solo si soy miembro del espacio de su objetivo."""
    fila = conexion.execute(
        "SELECT pi.* FROM presupuesto_items pi "
        "JOIN objetivos o ON o.id = pi.objetivo_id "
        "JOIN miembros m ON m.espacio_id = o.espacio_id "
        "WHERE pi.id = ? AND m.usuario_id = ?",
        (item_id, g.usuario_id),
    ).fetchone()
    if fila is None:
        raise NoEncontrado("Ítem de presupuesto no encontrado")
    return fila


def presupuesto_de(conexion, objetivo) -> dict:
    """Los ítems del objetivo con lo gastado y la diferencia, más los totales."""
    items = conexion.execute(
        "SELECT pi.id, pi.categoria, pi.monto_planificado, "
        "       COALESCE(SUM(gs.monto), 0) AS gastado, COUNT(gs.id) AS cantidad_gastos "
        "FROM presupuesto_items pi LEFT JOIN gastos gs ON gs.item_id = pi.id "
        "WHERE pi.objetivo_id = ? GROUP BY pi.id ORDER BY pi.id",
        (objetivo.id,),
    ).fetchall()
    gastos = conexion.execute(
        "SELECT gs.id, gs.item_id, gs.monto, gs.fecha, gs.descripcion, u.nombre AS usuario "
        "FROM gastos gs JOIN presupuesto_items pi ON pi.id = gs.item_id "
        "JOIN usuarios u ON u.id = gs.usuario_id "
        "WHERE pi.objetivo_id = ? ORDER BY gs.fecha, gs.id",
        (objetivo.id,),
    ).fetchall()

    lista = [{**dict(i), "diferencia": i["monto_planificado"] - i["gastado"]} for i in items]
    planificado = sum(i["monto_planificado"] for i in lista)
    gastado = sum(i["gastado"] for i in lista)
    return {
        "objetivo_id": objetivo.id,
        "objetivo": objetivo.nombre,
        "monto_meta": objetivo.monto_meta,
        "saldo": objetivo.saldo,
        "items": lista,
        "gastos": [dict(gs) for gs in gastos],
        "total_planificado": planificado,
        "total_gastado": gastado,
        "sin_asignar": objetivo.monto_meta - planificado,  # meta que no está en ningún ítem
        "excedidos": [i["categoria"] for i in lista if i["diferencia"] < 0],
    }


@bp.get("/api/objetivos/<int:objetivo_id>/presupuesto")
@requiere_login
def ver_presupuesto(objetivo_id: int):
    with transaccion() as conexion:
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)
        return jsonify(presupuesto_de(conexion, objetivo)), 200


@bp.post("/api/objetivos/<int:objetivo_id>/presupuesto")
@requiere_login
def crear_item(objetivo_id: int):
    """Agrega un ítem: {"categoria": "transporte", "monto_planificado": 200000}"""
    datos = leer_json()
    categoria = leer_texto(datos, "categoria", maximo=60).strip()
    monto = leer_entero(datos, "monto_planificado", minimo=0, maximo=MAXIMO_MONTO)
    with transaccion() as conexion:
        objetivo = cargar_objetivo(conexion, g.usuario_id, objetivo_id)
        _no_repetida(conexion, objetivo.id, categoria)
        conexion.execute(
            "INSERT INTO presupuesto_items (objetivo_id, categoria, monto_planificado) VALUES (?, ?, ?)",
            (objetivo.id, categoria, monto),
        )
        return jsonify(presupuesto_de(conexion, objetivo)), 201


@bp.patch("/api/presupuesto/<int:item_id>")
@requiere_login
def editar_item(item_id: int):
    """Cambia el nombre o el monto planificado de un ítem."""
    datos = leer_json()
    if not datos or set(datos) - {"categoria", "monto_planificado"}:
        raise OperacionInvalida("Solo se puede cambiar: categoria, monto_planificado")
    with transaccion() as conexion:
        item = _cargar_item(conexion, item_id)
        categoria = item["categoria"]
        monto = item["monto_planificado"]
        if "categoria" in datos:
            categoria = leer_texto(datos, "categoria", maximo=60).strip()
            if categoria != item["categoria"]:
                _no_repetida(conexion, item["objetivo_id"], categoria)
        if "monto_planificado" in datos:
            monto = leer_entero(datos, "monto_planificado", minimo=0, maximo=MAXIMO_MONTO)
        conexion.execute(
            "UPDATE presupuesto_items SET categoria = ?, monto_planificado = ? WHERE id = ?",
            (categoria, monto, item_id),
        )
        objetivo = cargar_objetivo(conexion, g.usuario_id, item["objetivo_id"])
        return jsonify(presupuesto_de(conexion, objetivo)), 200


@bp.delete("/api/presupuesto/<int:item_id>")
@requiere_login
def borrar_item(item_id: int):
    """Solo se puede borrar un ítem sin gastos (para no perder lo registrado)."""
    with transaccion() as conexion:
        item = _cargar_item(conexion, item_id)
        tiene = conexion.execute("SELECT 1 FROM gastos WHERE item_id = ? LIMIT 1", (item_id,)).fetchone()
        if tiene:
            raise Conflicto("Este ítem tiene gastos registrados: bórralos primero")
        conexion.execute("DELETE FROM presupuesto_items WHERE id = ?", (item_id,))
        objetivo = cargar_objetivo(conexion, g.usuario_id, item["objetivo_id"])
        return jsonify(presupuesto_de(conexion, objetivo)), 200


@bp.post("/api/presupuesto/<int:item_id>/gastos")
@requiere_login
def registrar_gasto(item_id: int):
    """Registra un gasto real: {"monto": 45000, "fecha": "2027-02-10", "descripcion": "bus"}"""
    datos = leer_json()
    monto = leer_entero(datos, "monto", minimo=1, maximo=MAXIMO_MONTO)
    fecha = leer_fecha(datos, "fecha", obligatorio=False) or hoy()
    if fecha > hoy():
        raise OperacionInvalida("Un gasto no puede tener fecha futura")
    descripcion = leer_texto(datos, "descripcion", obligatorio=False)
    with transaccion() as conexion:
        item = _cargar_item(conexion, item_id)
        conexion.execute(
            "INSERT INTO gastos (item_id, usuario_id, monto, fecha, descripcion) VALUES (?, ?, ?, ?, ?)",
            (item_id, g.usuario_id, monto, fecha.isoformat(), descripcion),
        )
        objetivo = cargar_objetivo(conexion, g.usuario_id, item["objetivo_id"])
        return jsonify(presupuesto_de(conexion, objetivo)), 201


@bp.delete("/api/gastos/<int:gasto_id>")
@requiere_login
def borrar_gasto(gasto_id: int):
    """Borra un gasto mal ingresado. Solo quien lo registró puede borrarlo."""
    with transaccion() as conexion:
        fila = conexion.execute(
            "SELECT gs.*, pi.objetivo_id FROM gastos gs "
            "JOIN presupuesto_items pi ON pi.id = gs.item_id "
            "JOIN objetivos o ON o.id = pi.objetivo_id "
            "JOIN miembros m ON m.espacio_id = o.espacio_id "
            "WHERE gs.id = ? AND m.usuario_id = ?",
            (gasto_id, g.usuario_id),
        ).fetchone()
        if fila is None:
            raise NoEncontrado("Gasto no encontrado")
        if fila["usuario_id"] != g.usuario_id:
            raise OperacionInvalida("Solo quien registró el gasto puede borrarlo")
        conexion.execute("DELETE FROM gastos WHERE id = ?", (gasto_id,))
        objetivo = cargar_objetivo(conexion, g.usuario_id, fila["objetivo_id"])
        return jsonify(presupuesto_de(conexion, objetivo)), 200


def _no_repetida(conexion, objetivo_id: int, categoria: str) -> None:
    repetida = conexion.execute(
        "SELECT 1 FROM presupuesto_items WHERE objetivo_id = ? AND lower(categoria) = lower(?)",
        (objetivo_id, categoria),
    ).fetchone()
    if repetida:
        raise Conflicto(f"Ya existe un ítem '{categoria}' en este presupuesto")
