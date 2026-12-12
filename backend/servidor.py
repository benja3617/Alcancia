import math
import re
import sqlite3

from flask import Flask, g, jsonify, request

from db import crear_tablas, transaccion
from seguridad import (
    HASH_FALSO,
    crear_sesion,
    hashear_password,
    requiere_login,
    verificar_password,
)

app = Flask(__name__)
crear_tablas()  # asegura que la base de datos exista antes de atender solicitudes

# Semana 15: regex. Algo@algo.algo, sin espacios. No valida que el correo exista,
# solo que tenga forma de correo.
PATRON_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")


@app.get("/api/salud")
def salud():
    return jsonify({"estado": "ok"})


# ---------- A. Función pura: solo calcula ----------
def calcular_plan(meta: int, ahorrado: int, semanas: int) -> dict:
    falta = max(meta - ahorrado, 0)
    por_semana = math.ceil(falta / semanas)
    return {"falta": falta, "por_semana": por_semana}


# ---------- B. Ruta: lee, valida, llama y responde ----------
@app.post("/api/planificar")
def planificar() -> tuple:
    datos = request.get_json(silent=True)

    # C. No llegó JSON, o llegó pero no es un objeto {...} (por ejemplo, una lista)
    if not isinstance(datos, dict):
        return jsonify({"error": "Debes enviar un objeto JSON"}), 400

    # C. Falta algún campo
    for campo in ("meta", "ahorrado", "semanas"):
        if campo not in datos:
            return jsonify({"error": f"Falta el campo '{campo}'"}), 400

    meta = datos["meta"]
    ahorrado = datos["ahorrado"]
    semanas = datos["semanas"]

    # C. Alguno no es entero (10.5, "abc" y True se rechazan)
    for valor in (meta, ahorrado, semanas):
        if isinstance(valor, bool) or not isinstance(valor, int):
            return jsonify({"error": "meta, ahorrado y semanas deben ser enteros"}), 400

    # C. Rangos
    if meta <= 0:
        return jsonify({"error": "meta debe ser mayor que 0"}), 400
    if ahorrado < 0:
        return jsonify({"error": "ahorrado no puede ser negativo"}), 400
    if semanas <= 0:
        return jsonify({"error": "semanas debe ser mayor que 0"}), 400

    return jsonify(calcular_plan(meta, ahorrado, semanas)), 200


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


@app.post("/api/registro")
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


@app.post("/api/login")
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

@app.get("/api/yo")
@requiere_login  # TODO 1: debajo de @app.get, así se registra la ruta ya protegida
def yo():
    """Retorna los datos del usuario que hizo la solicitud."""
    with transaccion() as conexion:  # TODO 2
        # TODO 3: password_hash NO se pide, así es imposible devolverlo por error
        fila = conexion.execute(
            "SELECT id, email, nombre, frecuencia, capacidad FROM usuarios WHERE id = ?",
            (g.usuario_id,),  # tupla de un elemento: la coma es obligatoria
        ).fetchone()
    return jsonify(dict(fila)), 200  # TODO 4: sqlite3.Row → dict → JSON


@app.post("/api/logout")
@requiere_login  # TODO 5
def logout():
    """Cierra la sesión actual: el token deja de servir."""
    with transaccion() as conexion:  # TODO 6
        conexion.execute("DELETE FROM sesiones WHERE token = ?", (g.token,))
    return jsonify({"mensaje": "Sesión cerrada"}), 200  # TODO 7


# Siempre al final: app.run() bloquea, así que todo lo que esté
# debajo de esta línea nunca se ejecutaría.
if __name__ == "__main__":
    app.run(debug=True, port=5000)
