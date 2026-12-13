"""Pruebas del botón "🎁 Me llegó plata extra".

Ejecutar desde mi_proyecto con:  python -m tests.probar_extra
"""

from tests.utilidades import Estado, comprobar, con_token, datos, resumen, seccion

import sqlite3  # noqa: E402
from datetime import timedelta  # noqa: E402

from backend import db  # noqa: E402
from backend.fechas import hoy  # noqa: E402
from backend.servidor import app  # noqa: E402

cliente = app.test_client()
estado = Estado()


def h(nombre: str = "Ana") -> dict:
    return con_token(estado[nombre])


def extra(cuerpo: dict, nombre: str = "Ana"):
    return cliente.post(f"/api/espacios/{estado['esp']}/extra", headers=h(nombre), json=cuerpo)


def plan() -> dict:
    return cliente.get(f"/api/espacios/{estado['esp']}/plan", headers=h()).get_json()


def asignacion(id_: int) -> dict:
    return next(a for a in plan()["periodos"][0]["asignaciones"] if a["id"] == id_)


@seccion
def preparar():
    """Preparación: Ana con un viaje con fecha, un gusto con monto fijo y un curso en cuotas"""
    for nombre in ("Ana", "Bruno"):
        email = f"{nombre.lower()}@extra.cl"
        cliente.post("/api/registro", json={"email": email, "nombre": nombre, "password": "secreto123"})
        estado[nombre] = datos(cliente.post("/api/login", json={"email": email, "password": "secreto123"}),
                               200, f"login {nombre}")["token"]
    estado["esp"] = cliente.get("/api/espacios", headers=h()).get_json()[0]["id"]
    cliente.patch("/api/yo", headers=h(), json={"sueldo": 300000, "porcentaje_ahorro": 100, "frecuencia": "mensual"})
    url = f"/api/espacios/{estado['esp']}/objetivos"
    estado["viaje"] = datos(cliente.post(url, headers=h(), json={
        "tipo": "ahorro", "nombre": "Viaje", "monto_meta": 600000,
        "fecha_limite": (hoy() + timedelta(days=180)).isoformat()}), 201, "crear viaje")["id"]
    estado["gusto"] = datos(cliente.post(url, headers=h(), json={
        "tipo": "ahorro", "nombre": "Gusto", "monto_meta": 120000, "aporte_periodo": 20000}), 201, "crear gusto")["id"]
    vence = hoy() + timedelta(days=5)
    estado["curso"] = datos(cliente.post(url, headers=h(), json={
        "tipo": "pago", "nombre": "Curso", "monto_cuota": 30000, "cantidad_cuotas": 4,
        "fecha_primera_cuota": vence.isoformat(), "frecuencia_cuota": "mensual"}), 201, "crear curso")["id"]
    comprobar("tres propósitos listos", len(plan()["resumen"]), 3)


@seccion
def validaciones():
    """Lo que no se acepta"""
    viaje = str(estado["viaje"])
    comprobar("sin origen → 400", extra({"montos": {viaje: 1000}}).status_code, 400)
    comprobar("origen inventado → 400", extra({"origen": "lotería", "montos": {viaje: 1000}}).status_code, 400)
    comprobar("sin montos ni al_mes → 400", extra({"origen": "bono"}).status_code, 400)
    comprobar("todo en 0 → 400", extra({"origen": "bono", "montos": {viaje: 0}}).status_code, 400)
    comprobar("monto negativo → 400", extra({"origen": "bono", "montos": {viaje: -5}}).status_code, 400)
    comprobar("más de lo que le falta → 400",
              extra({"origen": "bono", "montos": {viaje: 600001}}).status_code, 400)
    comprobar("un propósito que no existe → 400",
              extra({"origen": "bono", "montos": {"999999": 1000}}).status_code, 400)
    comprobar("nota muy larga → 400",
              extra({"origen": "bono", "montos": {viaje: 1000}, "nota": "x" * 121}).status_code, 400)
    comprobar("Bruno no puede usar el espacio de Ana → 404",
              extra({"origen": "bono", "montos": {viaje: 1000}}, "Bruno").status_code, 404)


@seccion
def vista_previa():
    """La vista previa calcula el efecto y no guarda nada"""
    gusto = estado["gusto"]
    r = datos(extra({"origen": "regalo", "montos": {str(gusto): 60000}, "vista_previa": True}), 200, "vista previa")
    efecto = r["efectos"][0]
    comprobar("muestra el propósito y el monto", (efecto["nombre"], efecto["monto"]), ("Gusto", 60000))
    comprobar("con 60.000 más, el gusto (120.000 a 20.000/mes) termina antes",
              efecto["despues"]["fecha_estimada"] < efecto["antes"]["fecha_estimada"], True)
    comprobar("no se guardó nada", cliente.get(f"/api/objetivos/{gusto}", headers=h()).get_json()["saldo"], 0)
    comprobar("vista_previa debe ser true/false",
              extra({"origen": "regalo", "montos": {str(gusto): 1}, "vista_previa": "sí"}).status_code, 400)


@seccion
def guardar():
    """Guardar: suma al propósito pero NO cuenta como lo apartado del mes"""
    viaje, curso = estado["viaje"], estado["curso"]
    antes = asignacion(viaje)
    r = datos(extra({"origen": "bono", "montos": {str(viaje): 100000}, "al_mes": 5000,
                     "nota": " bono de invierno "}), 201, "guardar extra")
    comprobar("responde lo registrado", [(x["nombre"], x["monto"]) for x in r["registrados"]], [("Viaje", 100000)])
    comprobar("el total incluye lo que va al mes", r["total"], 105000)
    ingresos = cliente.get("/api/ingresos", headers=h()).get_json()
    comprobar("lo que va al mes queda como ingreso, con su origen",
              [(x["monto"], x["origen"]) for x in ingresos], [(5000, "bono")])

    objetivo = cliente.get(f"/api/objetivos/{viaje}", headers=h()).get_json()
    comprobar("el saldo del viaje sube 100.000", objetivo["saldo"], 100000)
    despues = asignacion(viaje)
    comprobar("no cuenta como «aportado este mes»", despues["aportado"], 0)
    comprobar("el viaje pide menos cada mes (le falta menos)", despues["asignado"] < antes["asignado"], True)

    movimientos = cliente.get(f"/api/espacios/{estado['esp']}/movimientos", headers=h()).get_json()
    m = next(m for m in movimientos if m["objetivo_id"] == viaje)
    comprobar("el movimiento guarda el origen", m["origen"], "bono")
    comprobar("y una descripción con la nota", m["descripcion"], "Plata extra: Bono · bono de invierno")

    # A un pago: adelanta cuotas. La de este mes queda cubierta y el plan pide menos.
    antes_curso = asignacion(curso)["asignado"]
    datos(extra({"origen": "aguinaldo", "montos": {str(curso): 60000}}), 201, "extra al curso")
    curso_ahora = cliente.get(f"/api/objetivos/{curso}", headers=h()).get_json()
    comprobar("el curso tiene 2 cuotas pagadas", curso_ahora["cuotas_pagadas"], 2)
    comprobar("este mes pedía la cuota completa (30.000)", antes_curso, 30000)
    comprobar("ahora pide menos: solo va juntando para la 3.ª cuota",
              asignacion(curso)["asignado"] < antes_curso, True)

    r = datos(extra({"origen": "venta", "al_mes": 4000}), 201, "todo al mes")
    ingresos = cliente.get("/api/ingresos", headers=h()).get_json()
    comprobar("se puede mandar todo al mes", (r["registrados"], sum(x["monto"] for x in ingresos)), ([], 9000))

    normal = cliente.post(f"/api/objetivos/{viaje}/movimientos", headers=h(), json={"tipo": "aporte", "monto": 7000})
    datos(normal, 201, "aporte normal")
    comprobar("un aporte normal sí cuenta como aportado este mes", asignacion(viaje)["aportado"], 7000)


@seccion
def migracion():
    """Una base antigua recibe la columna 'origen' vacía"""
    vieja = db.RUTA_DB.with_name("vieja_extra.db")
    conexion = sqlite3.connect(vieja)
    conexion.executescript(
        "CREATE TABLE movimientos (id INTEGER PRIMARY KEY, objetivo_id INTEGER NOT NULL, "
        "usuario_id INTEGER NOT NULL, tipo TEXT NOT NULL, monto INTEGER NOT NULL, fecha TEXT NOT NULL, "
        "descripcion TEXT, corrige_a INTEGER, creado_en TEXT); "
        "INSERT INTO movimientos (objetivo_id, usuario_id, tipo, monto, fecha) VALUES (1, 1, 'aporte', 500, '2026-01-01');")
    conexion.commit()
    conexion.close()
    original = db.RUTA_DB
    db.RUTA_DB = vieja
    try:
        db.crear_tablas()
        with db.transaccion() as c:
            fila = c.execute("SELECT monto, origen FROM movimientos").fetchone()
    finally:
        db.RUTA_DB = original
    comprobar("el movimiento antiguo queda sin origen (ahorro normal)", tuple(fila), (500, None))


if __name__ == "__main__":
    preparar()
    validaciones()
    vista_previa()
    guardar()
    migracion()
    resumen()
