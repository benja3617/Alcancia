"""Rutas de cuenta: registro, login, sesión actual y preferencias."""

import re
import sqlite3

from flask import Blueprint, g, jsonify, request

from backend.db import transaccion
from backend.excepciones import OperacionInvalida
from backend.seguridad import (
    HASH_FALSO,
    crear_sesion,
    hashear_password,
    requiere_login,
    verificar_password,
)
from backend.validaciones import leer_entero, leer_json, leer_opcion

# Un Blueprint es un "grupo de rutas" que después se registra en la app.
# Así cada tema vive en su propio archivo (Semana 2: modularización).
bp = Blueprint("auth", __name__)

# Semana 15: regex. Algo@algo.algo, sin espacios. No valida que el correo exista,
# solo que tenga forma de correo.
PATRON_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")


# ---------- Autenticación ----------

def leer_textos(datos, campos: tuple[str, ...]) -> tuple[dict, str | None]:
    """Saca los campos de texto del JSON, sin espacios a los lados.

    Retorna (valores, None) si está todo bien, o ({}, mensaje_de_error) si no.
    """
    if not isinstance(datos, dict):
        return {}, "Debes enviar un objeto JSON"
    valores = {}
    for campo in campos:
        valor = datos.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            return {}, f"El campo '{campo}' es obligatorio y debe ser texto"
        valores[campo] = valor.strip()
    return valores, None


@bp.post("/api/registro")
def registro():
    valores, error = leer_textos(request.get_json(silent=True), ("email", "nombre", "password"))
    if error:
        return jsonify({"error": error}), 400

    email = valores["email"].lower()  # Ana@Mail.cl y ana@mail.cl son la misma persona
    nombre = valores["nombre"]
    password = request.get_json()["password"]  # la contraseña va tal cual, sin .strip()

    if not PATRON_EMAIL.match(email):
        return jsonify({"error": "El email no tiene un formato válido"}), 400
    if not 8 <= len(password) <= 128:
        return jsonify({"error": "La contraseña debe tener entre 8 y 128 caracteres"}), 400

    try:
        # Todo en UNA transacción: si algo falla, no queda un usuario sin espacio
        with transaccion() as conexion:
            cursor = conexion.execute(
                "INSERT INTO usuarios (email, nombre, password_hash) VALUES (?, ?, ?)",
                (email, nombre, hashear_password(password)),
            )
            usuario_id = cursor.lastrowid  # el id que SQLite le asignó

            # Cada usuario parte con su espacio personal
            cursor = conexion.execute(
                "INSERT INTO espacios (nombre, tipo, creado_por) VALUES (?, 'individual', ?)",
                ("Mi espacio", usuario_id),
            )
            conexion.execute(
                "INSERT INTO miembros (espacio_id, usuario_id, rol) VALUES (?, ?, 'dueno')",
                (cursor.lastrowid, usuario_id),
            )
    except sqlite3.IntegrityError:
        # La restricción UNIQUE de la tabla usuarios rechazó el email
        return jsonify({"error": "Ya existe una cuenta con ese email"}), 409

    return jsonify({"id": usuario_id, "email": email, "nombre": nombre}), 201


@bp.post("/api/login")
def login():
    valores, error = leer_textos(request.get_json(silent=True), ("email", "password"))
    if error:
        return jsonify({"error": error}), 400

    email = valores["email"].lower()
    password = request.get_json()["password"]

    with transaccion() as conexion:
        usuario = conexion.execute(
            "SELECT id, nombre, password_hash FROM usuarios WHERE email = ?", (email,)
        ).fetchone()

    # Si el email no existe, igual se verifica contra un hash falso: así la respuesta
    # tarda lo mismo y nadie puede descubrir qué emails están registrados.
    hash_guardado = usuario["password_hash"] if usuario else HASH_FALSO
    password_ok = verificar_password(password, hash_guardado)

    if usuario is None or not password_ok:
        # Mismo mensaje en ambos casos, por la misma razón
        return jsonify({"error": "Email o contraseña incorrectos"}), 401

    token = crear_sesion(usuario["id"])
    return jsonify({"token": token, "usuario": {"id": usuario["id"], "nombre": usuario["nombre"]}}), 200


# ---------- Sesión actual ----------

@bp.get("/api/yo")
@requiere_login  # TODO 1: debajo de @bp.get, así se registra la ruta ya protegida
def yo():
    """Retorna los datos del usuario que hizo la solicitud."""
    with transaccion() as conexion:  # TODO 2
        # TODO 3: password_hash NO se pide, así es imposible devolverlo por error
        fila = conexion.execute(
            "SELECT id, email, nombre, frecuencia, sueldo, porcentaje_ahorro FROM usuarios WHERE id = ?",
            (g.usuario_id,),  # tupla de un elemento: la coma es obligatoria
        ).fetchone()
    return jsonify(dict(fila)), 200  # TODO 4: sqlite3.Row → dict → JSON


@bp.post("/api/logout")
@requiere_login  # TODO 5
def logout():
    """Cierra la sesión actual: el token deja de servir."""
    with transaccion() as conexion:  # TODO 6
        conexion.execute("DELETE FROM sesiones WHERE token = ?", (g.token,))
    return jsonify({"mensaje": "Sesión cerrada"}), 200  # TODO 7


@bp.patch("/api/yo")
@requiere_login
def editar_preferencias():
    """Cambia cómo planifica la persona. Solo los campos que vengan:
        frecuencia         "mensual" o "semanal"
        sueldo             sueldo fijo mensual, o null si no tiene
        porcentaje_ahorro  0–100: de lo que queda tras los gastos fijos, cuánto va a metas y cuotas
    La capacidad ya no se escribe: se calcula con esto (ver backend/cuadre.py).
    """
    datos = leer_json()
    permitidos = {"frecuencia", "sueldo", "porcentaje_ahorro"}
    no_permitidos = set(datos) - permitidos
    if no_permitidos:
        raise OperacionInvalida(f"No se pueden editar: {', '.join(sorted(no_permitidos))}")
    if not datos:
        raise OperacionInvalida("Envía 'frecuencia', 'sueldo' y/o 'porcentaje_ahorro'")

    cambios = {}
    if "frecuencia" in datos:
        cambios["frecuencia"] = leer_opcion(datos, "frecuencia", ("semanal", "mensual"))
    if "sueldo" in datos:  # null = no tiene sueldo fijo
        cambios["sueldo"] = leer_entero(datos, "sueldo", minimo=1, maximo=10**10, obligatorio=False)
    if "porcentaje_ahorro" in datos:
        cambios["porcentaje_ahorro"] = leer_entero(datos, "porcentaje_ahorro", minimo=0, maximo=100)

    with transaccion() as conexion:
        asignaciones = ", ".join(f"{columna} = ?" for columna in cambios)
        conexion.execute(
            f"UPDATE usuarios SET {asignaciones} WHERE id = ?",
            (*cambios.values(), g.usuario_id),
        )
        fila = conexion.execute(
            "SELECT id, email, nombre, frecuencia, sueldo, porcentaje_ahorro FROM usuarios WHERE id = ?",
            (g.usuario_id,),
        ).fetchone()
    return jsonify(dict(fila)), 200
