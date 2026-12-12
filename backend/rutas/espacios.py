"""Rutas de espacios (individuales y compartidos), integrantes y categorías.

Quién puede hacer qué en un espacio:
  - Cualquier MIEMBRO: ver, crear propósitos, registrar movimientos, ordenar prioridades.
  - Solo el DUEÑO: renombrarlo, cambiar la capacidad del grupo, agregar o sacar integrantes.
  - Un integrante puede SALIRSE por su cuenta. El dueño no (el espacio quedaría sin dueño).
"""

from flask import Blueprint, g, jsonify

from backend.categorias import cargar_categorias
from backend.db import transaccion
from backend.excepciones import Conflicto, NoEncontrado, OperacionInvalida
from backend.modelos import movimiento_desde_fila
from backend.permisos import cargar_espacio, exigir_dueno
from backend.seguridad import requiere_login
from backend.validaciones import leer_entero, leer_json, leer_opcion, leer_texto

bp = Blueprint("espacios", __name__)

MAXIMO_INTEGRANTES = 20


@bp.get("/api/categorias")
def listar_categorias():
    """Las categorías disponibles. Es pública: no tiene datos de nadie."""
    return jsonify(cargar_categorias()), 200


@bp.get("/api/espacios")
@requiere_login
def listar_espacios():
    """Los espacios de los que soy miembro, con cuántos propósitos activos e integrantes tiene."""
    with transaccion() as conexion:
        filas = conexion.execute(
            "SELECT e.id, e.nombre, e.tipo, m.rol, e.capacidad, e.frecuencia, "
            "       (SELECT COUNT(*) FROM objetivos o "
            "        WHERE o.espacio_id = e.id AND o.estado = 'activo') AS objetivos_activos, "
            "       (SELECT COUNT(*) FROM miembros m2 WHERE m2.espacio_id = e.id) AS integrantes "
            "FROM espacios e "
            "JOIN miembros m ON m.espacio_id = e.id "
            "WHERE m.usuario_id = ? "
            "ORDER BY e.tipo = 'compartido', e.id",  # el individual primero
            (g.usuario_id,),
        ).fetchall()
    return jsonify([dict(f) for f in filas]), 200


@bp.post("/api/espacios")
@requiere_login
def crear_espacio():
    """Crea un espacio COMPARTIDO (el individual se crea solo al registrarse)."""
    datos = leer_json()
    nombre = leer_texto(datos, "nombre", maximo=60)
    capacidad = leer_entero(datos, "capacidad", minimo=0, obligatorio=False)
    frecuencia = leer_opcion(datos, "frecuencia", ("semanal", "mensual"),
                             obligatorio=False, defecto="mensual")
    with transaccion() as conexion:
        cursor = conexion.execute(
            "INSERT INTO espacios (nombre, tipo, creado_por, capacidad, frecuencia) "
            "VALUES (?, 'compartido', ?, ?, ?)",
            (nombre, g.usuario_id, capacidad, frecuencia),
        )
        espacio_id = cursor.lastrowid
        conexion.execute(
            "INSERT INTO miembros (espacio_id, usuario_id, rol) VALUES (?, ?, 'dueno')",
            (espacio_id, g.usuario_id),
        )
        return jsonify(_detalle(conexion, espacio_id)), 201


@bp.get("/api/espacios/<int:espacio_id>")
@requiere_login
def ver_espacio(espacio_id: int):
    """El espacio con su lista de integrantes."""
    with transaccion() as conexion:
        cargar_espacio(conexion, g.usuario_id, espacio_id)
        return jsonify(_detalle(conexion, espacio_id)), 200


@bp.patch("/api/espacios/<int:espacio_id>")
@requiere_login
def editar_espacio(espacio_id: int):
    """El dueño cambia el nombre, la capacidad o la frecuencia (las dos últimas: solo compartidos)."""
    datos = leer_json()
    permitidos = {"nombre", "capacidad", "frecuencia"}
    if not datos:
        raise OperacionInvalida("No enviaste nada que cambiar")
    if set(datos) - permitidos:
        raise OperacionInvalida(f"Solo se puede cambiar: {', '.join(sorted(permitidos))}")

    with transaccion() as conexion:
        espacio = cargar_espacio(conexion, g.usuario_id, espacio_id)
        exigir_dueno(espacio)
        cambios = {}
        if "nombre" in datos:
            cambios["nombre"] = leer_texto(datos, "nombre", maximo=60)
        if {"capacidad", "frecuencia"} & set(datos):
            if espacio["tipo"] != "compartido":
                raise OperacionInvalida("La capacidad de tu espacio personal se cambia en tus preferencias")
            if "capacidad" in datos:
                cambios["capacidad"] = leer_entero(datos, "capacidad", minimo=0, obligatorio=False)
            if "frecuencia" in datos:
                cambios["frecuencia"] = leer_opcion(datos, "frecuencia", ("semanal", "mensual"))
        # Los nombres de columna salen de `permitidos`, nunca del usuario directamente
        asignaciones = ", ".join(f"{columna} = ?" for columna in cambios)
        conexion.execute(f"UPDATE espacios SET {asignaciones} WHERE id = ?",
                         (*cambios.values(), espacio_id))
        return jsonify(_detalle(conexion, espacio_id)), 200


@bp.post("/api/espacios/<int:espacio_id>/miembros")
@requiere_login
def agregar_integrante(espacio_id: int):
    """El dueño agrega a alguien que YA tiene cuenta, usando su email."""
    datos = leer_json()
    email = leer_texto(datos, "email", maximo=200).strip().lower()
    with transaccion(inmediata=True) as conexion:
        espacio = cargar_espacio(conexion, g.usuario_id, espacio_id)
        exigir_dueno(espacio)
        if espacio["tipo"] != "compartido":
            raise OperacionInvalida("Tu espacio personal no se comparte: crea un espacio compartido")
        usuario = conexion.execute("SELECT id FROM usuarios WHERE email = ?", (email,)).fetchone()
        if usuario is None:
            raise NoEncontrado("No hay ninguna cuenta con ese email. Pídele que se registre primero")
        ya_esta = conexion.execute(
            "SELECT 1 FROM miembros WHERE espacio_id = ? AND usuario_id = ?",
            (espacio_id, usuario["id"]),
        ).fetchone()
        if ya_esta:
            raise Conflicto("Esa persona ya es integrante de este espacio")
        cantidad = conexion.execute(
            "SELECT COUNT(*) FROM miembros WHERE espacio_id = ?", (espacio_id,)
        ).fetchone()[0]
        if cantidad >= MAXIMO_INTEGRANTES:
            raise OperacionInvalida(f"Un espacio puede tener hasta {MAXIMO_INTEGRANTES} integrantes")
        conexion.execute(
            "INSERT INTO miembros (espacio_id, usuario_id, rol) VALUES (?, ?, 'integrante')",
            (espacio_id, usuario["id"]),
        )
        return jsonify(_detalle(conexion, espacio_id)), 201


@bp.delete("/api/espacios/<int:espacio_id>/miembros/<int:usuario_id>")
@requiere_login
def quitar_integrante(espacio_id: int, usuario_id: int):
    """El dueño saca a un integrante, o un integrante se sale (usuario_id = el suyo).

    Sus aportes pasados NO se borran: siguen contando en el saldo del grupo.
    """
    with transaccion(inmediata=True) as conexion:
        espacio = cargar_espacio(conexion, g.usuario_id, espacio_id)
        if usuario_id != g.usuario_id:
            exigir_dueno(espacio)
        miembro = conexion.execute(
            "SELECT rol FROM miembros WHERE espacio_id = ? AND usuario_id = ?",
            (espacio_id, usuario_id),
        ).fetchone()
        if miembro is None:
            raise NoEncontrado("Esa persona no es integrante de este espacio")
        if miembro["rol"] == "dueno":
            raise OperacionInvalida("El dueño no puede salir de su propio espacio")
        conexion.execute("DELETE FROM miembros WHERE espacio_id = ? AND usuario_id = ?",
                         (espacio_id, usuario_id))
    return "", 204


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


def _detalle(conexion, espacio_id: int) -> dict:
    """El espacio + sus integrantes (sin emails ajenos: solo nombre y rol)."""
    espacio = conexion.execute(
        "SELECT id, nombre, tipo, capacidad, frecuencia, creado_en FROM espacios WHERE id = ?",
        (espacio_id,),
    ).fetchone()
    integrantes = conexion.execute(
        "SELECT u.id, u.nombre, m.rol, m.unido_en FROM miembros m "
        "JOIN usuarios u ON u.id = m.usuario_id "
        "WHERE m.espacio_id = ? ORDER BY m.rol = 'integrante', m.unido_en",
        (espacio_id,),
    ).fetchall()
    rol = next((i["rol"] for i in integrantes if i["id"] == g.usuario_id), None)
    return {**dict(espacio), "rol": rol, "integrantes": [dict(i) for i in integrantes]}
