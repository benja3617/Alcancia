"""Contraseñas, tokens de sesión y protección de rutas.

Todo con la biblioteca estándar: hashlib y secrets (Semana 11: bytes y encoding).
"""

import hashlib
import hmac
import secrets
from functools import wraps

from flask import g, jsonify, request

from backend.db import transaccion

# Cuántas veces se repite el hash. Más vueltas = más lento para un atacante
# que intente adivinar contraseñas. 600.000 es lo recomendado hoy para SHA-256.
ITERACIONES = 600_000
DURACION_SESION = "+7 days"  # formato de SQLite para sumar tiempo a una fecha


# ---------- Contraseñas ----------

def hashear_password(password: str) -> str:
    """Convierte una contraseña en un texto seguro de guardar.

    Formato del resultado:  pbkdf2_sha256$600000$<sal en hex>$<hash en hex>
    """
    sal = secrets.token_bytes(16)  # 16 bytes al azar, distintos para cada usuario
    hash_bytes = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),  # str → bytes: hashlib solo trabaja con bytes
        sal,
        ITERACIONES,
    )
    return f"pbkdf2_sha256${ITERACIONES}${sal.hex()}${hash_bytes.hex()}"


def verificar_password(password: str, guardado: str) -> bool:
    """True si la contraseña coincide con el hash guardado."""
    algoritmo, iteraciones, sal_hex, hash_hex = guardado.split("$")
    if algoritmo != "pbkdf2_sha256":
        return False
    hash_nuevo = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(sal_hex),  # hex → bytes (lo contrario de .hex())
        int(iteraciones),
    )
    # compare_digest tarda lo mismo aunque los bytes difieran al principio o al
    # final, así nadie puede adivinar el hash midiendo cuánto tarda la respuesta.
    return hmac.compare_digest(hash_nuevo, bytes.fromhex(hash_hex))


# Hash de una contraseña que nadie tiene. Se usa en el login cuando el email no
# existe, para que la respuesta tarde lo mismo y no revele qué emails están registrados.
HASH_FALSO = hashear_password(secrets.token_urlsafe(16))


# ---------- Sesiones ----------

def crear_sesion(usuario_id: int) -> str:
    """Crea un token nuevo para el usuario y lo guarda en la tabla sesiones."""
    token = secrets.token_urlsafe(32)  # 32 bytes al azar → imposible de adivinar
    with transaccion() as conexion:
        conexion.execute(
            "INSERT INTO sesiones (token, usuario_id, expira_en) "
            "VALUES (?, ?, datetime('now', ?))",
            (token, usuario_id, DURACION_SESION),
        )
    return token


def usuario_del_token(token: str) -> int | None:
    """Retorna el id del usuario dueño del token, o None si no existe o ya expiró."""
    with transaccion() as conexion:
        fila = conexion.execute(
            "SELECT usuario_id FROM sesiones "
            "WHERE token = ? AND expira_en > datetime('now')",
            (token,),
        ).fetchone()
    return fila["usuario_id"] if fila else None


def token_de_la_solicitud() -> str | None:
    """Lee el token del header  Authorization: Bearer <token>."""
    encabezado = request.headers.get("Authorization", "")
    if not encabezado.startswith("Bearer "):
        return None
    return encabezado.removeprefix("Bearer ").strip() or None


# ---------- Decorador (Semana 4) ----------

def requiere_login(funcion):
    """Protege una ruta: solo entra quien envía un token válido.

    Dentro de la ruta, el id del usuario queda disponible en  g.usuario_id
    """
    @wraps(funcion)  # conserva el nombre de la función: Flask lo necesita
    def envoltura(*args, **kwargs):
        token = token_de_la_solicitud()
        usuario_id = usuario_del_token(token) if token else None
        if usuario_id is None:
            return jsonify({"error": "Debes iniciar sesión"}), 401
        g.usuario_id = usuario_id  # g = "global" de Flask, vive solo durante esta solicitud
        g.token = token
        return funcion(*args, **kwargs)

    return envoltura
