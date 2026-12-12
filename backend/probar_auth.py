"""Pruebas de registro, login y del decorador @requiere_login.

Ejecutar con: python backend/probar_auth.py
Usa una base de datos temporal: no toca backend/ahorros.db.
"""

import tempfile
from pathlib import Path

import db

db.RUTA_DB = Path(tempfile.mkdtemp()) / "prueba.db"  # ANTES de importar el servidor

from flask import g, jsonify  # noqa: E402

from seguridad import hashear_password, requiere_login, verificar_password  # noqa: E402
from servidor import app  # noqa: E402


def comprobar(descripcion: str, obtenido, esperado) -> None:
    estado = "✅" if obtenido == esperado else "❌"
    print(f"{estado} {descripcion}: obtenido={obtenido!r}, esperado={esperado!r}")
    assert obtenido == esperado


# Ruta de prueba protegida, solo existe durante este archivo
@app.get("/api/prueba-protegida")
@requiere_login
def ruta_protegida():
    return jsonify({"usuario_id": g.usuario_id})


cliente = app.test_client()  # como requests, pero sin levantar el servidor

# ---------- Contraseñas ----------
guardado = hashear_password("secreto123")
comprobar("el hash no contiene la contraseña", "secreto123" in guardado, False)
comprobar("contraseña correcta", verificar_password("secreto123", guardado), True)
comprobar("contraseña incorrecta", verificar_password("secreto124", guardado), False)
comprobar("misma contraseña → hash distinto (sal)", hashear_password("secreto123") == guardado, False)

# ---------- Registro ----------
ana = {"email": "  Ana@Mail.cl ", "nombre": "Ana", "password": "secreto123"}
r = cliente.post("/api/registro", json=ana)
comprobar("registro válido → código", r.status_code, 201)
comprobar("registro: email normalizado", r.get_json()["email"], "ana@mail.cl")
comprobar("registro: no devuelve la contraseña", "password" in r.get_json(), False)

r = cliente.post("/api/registro", json={**ana, "email": "ANA@mail.cl"})
comprobar("email repetido (otras mayúsculas) → código", r.status_code, 409)

casos_400 = {
    "email sin @": {**ana, "email": "anamail.cl"},
    "contraseña corta": {**ana, "email": "b@mail.cl", "password": "1234567"},
    "falta nombre": {"email": "c@mail.cl", "password": "secreto123"},
    "nombre no es texto": {**ana, "email": "d@mail.cl", "nombre": 42},
    "no es objeto JSON": ["email", "nombre"],
}
for descripcion, cuerpo in casos_400.items():
    comprobar(f"registro {descripcion} → código", cliente.post("/api/registro", json=cuerpo).status_code, 400)

# El registro creó "Mi espacio" con Ana como dueña
with db.transaccion() as conexion:
    fila = conexion.execute(
        "SELECT e.nombre, e.tipo, m.rol FROM espacios e "
        "JOIN miembros m ON m.espacio_id = e.id WHERE m.usuario_id = 1"
    ).fetchone()
comprobar("espacio personal creado", dict(fila), {"nombre": "Mi espacio", "tipo": "individual", "rol": "dueno"})

# ---------- Login ----------
r = cliente.post("/api/login", json={"email": "ana@mail.cl", "password": "secreto123"})
comprobar("login correcto → código", r.status_code, 200)
token = r.get_json()["token"]

r_mala = cliente.post("/api/login", json={"email": "ana@mail.cl", "password": "otra-cosa"})
r_nadie = cliente.post("/api/login", json={"email": "nadie@mail.cl", "password": "secreto123"})
comprobar("contraseña incorrecta → código", r_mala.status_code, 401)
comprobar("email inexistente → código", r_nadie.status_code, 401)
comprobar("ambos errores dan el mismo mensaje", r_mala.get_json() == r_nadie.get_json(), True)

# ---------- @requiere_login ----------
comprobar("sin token → código", cliente.get("/api/prueba-protegida").status_code, 401)
r = cliente.get("/api/prueba-protegida", headers={"Authorization": "Bearer token-inventado"})
comprobar("token inventado → código", r.status_code, 401)
r = cliente.get("/api/prueba-protegida", headers={"Authorization": f"Bearer {token}"})
comprobar("token válido → código", r.status_code, 200)
comprobar("token válido → usuario", r.get_json()["usuario_id"], 1)

# ---------- /api/yo ----------
con_token = {"Authorization": f"Bearer {token}"}

r = cliente.get("/api/yo", headers=con_token)                             # TODO A
comprobar("/api/yo con token → código", r.status_code, 200)
comprobar("/api/yo → email", r.get_json()["email"], "ana@mail.cl")      # TODO B
comprobar("/api/yo no devuelve password_hash", "password_hash" in r.get_json(), False)  # TODO C
comprobar("/api/yo → frecuencia por defecto", r.get_json()["frecuencia"], "mensual")    # TODO D
comprobar("/api/yo sin token → código", cliente.get("/api/yo").status_code, 401)        # TODO E

# ---------- /api/logout ----------
# Login NUEVO: el token original de Ana se sigue usando más abajo
r = cliente.post("/api/login", json={"email": "ana@mail.cl", "password": "secreto123"})  # TODO F
token_2 = r.get_json()["token"]
con_token_2 = {"Authorization": f"Bearer {token_2}"}

r = cliente.post("/api/logout", headers=con_token_2)                      # TODO G
comprobar("logout → código", r.status_code, 200)
comprobar("después del logout, token_2 ya no sirve",                     # TODO H
          cliente.get("/api/yo", headers=con_token_2).status_code, 401)

# TODO I: cerrar una sesión NO cierra las demás. Cada login (celular, computador…)
# tiene su propio token; salir en uno no te saca del otro.
comprobar("el token original de Ana sigue funcionando",
          cliente.get("/api/yo", headers=con_token).status_code, 200)

# Un token vencido ya no sirve
with db.transaccion() as conexion:
    conexion.execute("UPDATE sesiones SET expira_en = datetime('now', '-1 minute') WHERE token = ?", (token,))
r = cliente.get("/api/prueba-protegida", headers={"Authorization": f"Bearer {token}"})
comprobar("token vencido → código", r.status_code, 401)

print("\nTodas las pruebas pasaron 🎉")
