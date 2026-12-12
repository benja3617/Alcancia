"""Pruebas del total disponible y de lo que sobra del mes.

Ejecutar desde mi_proyecto con:  python -m tests.probar_disponible
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion

import sqlite3  # noqa: E402
from datetime import timedelta  # noqa: E402

from backend import db  # noqa: E402
from backend.fechas import hoy  # noqa: E402
from backend.servidor import app  # noqa: E402

cliente = app.test_client()
estado = Estado()


def h(nombre: str) -> dict:
    return con_token(estado[nombre])


def nueva_persona(nombre: str, capacidad: int | None) -> int:
    """Registra, inicia sesión, fija la capacidad y retorna el id de su espacio personal."""
    email = f"{nombre.lower()}@ahorro.cl"
    cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
    estado[nombre] = datos(cliente.post("/api/login", json={"email": email, "password": "secreto123"}),
                           200, f"login {nombre}")["token"]
    cliente.patch("/api/yo", headers=h(nombre), json={"capacidad": capacidad, "frecuencia": "mensual"})
    return cliente.get("/api/espacios", headers=h(nombre)).get_json()[0]["id"]


def crear(nombre: str, esp: int, cuerpo: dict) -> int:
    return datos(cliente.post(f"/api/espacios/{esp}/objetivos", headers=h(nombre), json=cuerpo),
                 201, f"crear {cuerpo['nombre']}")["id"]


def cuota(nombre: str, esp: int) -> int:
    """Un pago de 3 cuotas de 20.000; la primera vence este mes (en 5 días, o el día 1 si no alcanza)."""
    vence = hoy() + timedelta(days=5)
    if vence.month != hoy().month:
        vence = hoy()
    return crear(nombre, esp, {"tipo": "pago", "nombre": "Curso", "monto_cuota": 20000, "cantidad_cuotas": 3,
                               "fecha_primera_cuota": vence.isoformat(), "frecuencia_cuota": "mensual"})


def sobrante(nombre: str, esp: int, destino):
    return cliente.post(f"/api/espacios/{esp}/plan/sobrante", headers=h(nombre), json={"destino": destino})


@seccion
def disponible():
    """El disponible: lo escribe la persona"""
    nueva_persona("Lucia", 100000)
    comprobar("parte en 0", cliente.get("/api/yo", headers=h("Lucia")).get_json()["disponible"], 0)
    yo = datos(cliente.patch("/api/yo", headers=h("Lucia"), json={"disponible": 250000}), 200, "fijar disponible")
    comprobar("se puede fijar", yo["disponible"], 250000)
    comprobar("y se lee igual en /api/yo", cliente.get("/api/yo", headers=h("Lucia")).get_json()["disponible"], 250000)
    comprobar("negativo → 400",
              cliente.patch("/api/yo", headers=h("Lucia"), json={"disponible": -1}).status_code, 400)
    comprobar("texto → 400",
              cliente.patch("/api/yo", headers=h("Lucia"), json={"disponible": "mucho"}).status_code, 400)
    comprobar("null → 400 (siempre es un número)",
              cliente.patch("/api/yo", headers=h("Lucia"), json={"disponible": None}).status_code, 400)


@seccion
def sobrante_al_disponible():
    """Lo que sobra del mes se suma al disponible"""
    esp = cliente.get("/api/espacios", headers=h("Lucia")).get_json()[0]["id"]
    estado["esp_lucia"] = esp
    cuota("Lucia", esp)
    crear("Lucia", esp, {"tipo": "ahorro", "nombre": "Gusto", "monto_meta": 300000, "aporte_periodo": 30000})
    plan = cliente.get(f"/api/espacios/{esp}/plan", headers=h("Lucia")).get_json()
    comprobar("el plan reparte 20.000 + 30.000 y sobran 50.000", plan["periodos"][0]["sobrante"], 50000)
    comprobar("todavía no se usó", plan["sobrante_usado"], None)

    comprobar("antes de apartar lo del plan → 400", sobrante("Lucia", esp, "disponible").status_code, 400)
    datos(cliente.post(f"/api/espacios/{esp}/plan/registrar", headers=h("Lucia"), json={"modo": "completo"}),
          201, "Ahorrado completo")

    r = datos(sobrante("Lucia", esp, "disponible"), 201, "sobrante al disponible")
    comprobar("los 50.000 van al disponible", (r["al_disponible"], r["al_objetivo"]), (50000, 0))
    comprobar("disponible: 250.000 + 50.000", r["disponible"], 300000)
    comprobar("una segunda vez → 409", sobrante("Lucia", esp, "disponible").status_code, 409)
    plan = cliente.get(f"/api/espacios/{esp}/plan", headers=h("Lucia")).get_json()
    comprobar("el plan dice a dónde se fue", plan["sobrante_usado"],
              {"monto": 50000, "objetivo_id": None, "destino": "disponible"})


@seccion
def sobrante_a_porque_si():
    """Lo que sobra puede ir a un ahorro sin fecha ("porque sí")"""
    esp = nueva_persona("Tomas", 100000)
    pago = cuota("Tomas", esp)
    porque_si = crear("Tomas", esp, {"tipo": "ahorro", "nombre": "Porque sí", "monto_meta": 1000000,
                                     "aporte_periodo": 10000})
    viaje = crear("Tomas", esp, {"tipo": "ahorro", "nombre": "Viaje", "monto_meta": 3000000,
                                 "fecha_limite": (hoy() + timedelta(days=3000)).isoformat()})
    datos(cliente.post(f"/api/espacios/{esp}/plan/registrar", headers=h("Tomas"), json={"modo": "completo"}),
          201, "Ahorrado completo")
    plan = cliente.get(f"/api/espacios/{esp}/plan", headers=h("Tomas")).get_json()
    queda = plan["periodos"][0]["sobrante"]
    comprobar("sobra algo este mes", queda > 0, True)

    comprobar("a un pago → 400", sobrante("Tomas", esp, pago).status_code, 400)
    comprobar("a un ahorro con fecha → 400", sobrante("Tomas", esp, viaje).status_code, 400)
    comprobar("a un texto cualquiera → 400", sobrante("Tomas", esp, "banco").status_code, 400)
    comprobar("a un propósito de otra persona → 400",
              sobrante("Tomas", esp, estado["esp_lucia"] * 1000).status_code, 400)

    antes = cliente.get(f"/api/objetivos/{porque_si}", headers=h("Tomas")).get_json()["saldo"]
    r = datos(sobrante("Tomas", esp, porque_si), 201, "sobrante a porque sí")
    comprobar("todo va al ahorro", (r["al_objetivo"], r["al_disponible"]), (queda, 0))
    despues = cliente.get(f"/api/objetivos/{porque_si}", headers=h("Tomas")).get_json()["saldo"]
    comprobar("el saldo de «Porque sí» sube", despues - antes, queda)
    comprobar("el disponible no cambia", r["disponible"], 0)
    plan = cliente.get(f"/api/espacios/{esp}/plan", headers=h("Tomas")).get_json()
    comprobar("el plan del mes sigue cumplido", plan["periodos"][0]["total_pendiente"], 0)
    comprobar("y dice a dónde fue", plan["sobrante_usado"]["destino"], "Porque sí")


@seccion
def sobrante_partido():
    """Si al ahorro le falta menos que el sobrante, el resto va al disponible"""
    esp = nueva_persona("Pia", 50000)
    casi = crear("Pia", esp, {"tipo": "ahorro", "nombre": "Casi listo", "monto_meta": 15000,
                              "aporte_periodo": 10000})
    datos(cliente.post(f"/api/espacios/{esp}/plan/registrar", headers=h("Pia"), json={"modo": "completo"}),
          201, "Ahorrado completo")
    r = datos(sobrante("Pia", esp, casi), 201, "sobrante partido")
    comprobar("al ahorro solo lo que le falta (5.000)", r["al_objetivo"], 5000)
    comprobar("el resto (35.000) al disponible", r["al_disponible"], 35000)


@seccion
def casos_sin_sobrante():
    """Cuando no hay nada que usar"""
    esp = nueva_persona("Raul", None)
    cuota("Raul", esp)
    comprobar("sin capacidad definida → 400", sobrante("Raul", esp, "disponible").status_code, 400)

    # Un ahorro sin fecha y SIN monto ya se lleva todo lo que sobra en el plan
    esp = nueva_persona("Sara", 80000)
    crear("Sara", esp, {"tipo": "ahorro", "nombre": "Porque sí", "monto_meta": 5000000})
    plan = cliente.get(f"/api/espacios/{esp}/plan", headers=h("Sara")).get_json()
    comprobar("el ahorro sin monto absorbe el sobrante en el plan", plan["periodos"][0]["sobrante"], 0)
    datos(cliente.post(f"/api/espacios/{esp}/plan/registrar", headers=h("Sara"), json={"modo": "completo"}),
          201, "Ahorrado completo")
    comprobar("entonces no sobra nada → 400", sobrante("Sara", esp, "disponible").status_code, 400)

    grupo = datos(cliente.post("/api/espacios", headers=h("Sara"), json={"nombre": "Casa", "capacidad": 10000}),
                  201, "crear espacio compartido")["id"]
    comprobar("en un espacio compartido → 400", sobrante("Sara", grupo, "disponible").status_code, 400)
    comprobar("en el espacio de otra persona → 404",
              sobrante("Lucia", esp, "disponible").status_code, 404)


@seccion
def migracion():
    """Una base antigua recibe la columna 'disponible' en 0"""
    vieja = db.RUTA_DB.with_name("vieja_disponible.db")
    conexion = sqlite3.connect(vieja)
    conexion.executescript(
        "CREATE TABLE usuarios (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, nombre TEXT NOT NULL, "
        "password_hash TEXT NOT NULL, frecuencia TEXT NOT NULL DEFAULT 'mensual', capacidad INTEGER, "
        "creado_en TEXT); "
        "INSERT INTO usuarios (email, nombre, password_hash) VALUES ('vieja@ahorro.cl', 'Vieja', 'x');")
    conexion.commit()
    conexion.close()
    original = db.RUTA_DB
    db.RUTA_DB = vieja
    try:
        db.crear_tablas()
        db.crear_tablas()  # dos veces: no debe fallar
        with db.transaccion() as c:
            fila = c.execute("SELECT nombre, disponible FROM usuarios").fetchone()
    finally:
        db.RUTA_DB = original
    comprobar("el usuario antiguo queda con disponible 0", tuple(fila), ("Vieja", 0))


if __name__ == "__main__":
    disponible()
    sobrante_al_disponible()
    sobrante_a_porque_si()
    sobrante_partido()
    casos_sin_sobrante()
    migracion()
    resumen()
